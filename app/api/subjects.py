"""
科目管理 API

提供科目的 CRUD 操作、统计查询、批量重映射等功能
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.subject_mapper import get_all_subjects, remap_all_questions
from app.db.database import _connect
import json

router = APIRouter()


class SubjectCreate(BaseModel):
    name: str
    aliases: list[str] = []
    keywords: list[str] = []
    color: str = "#3B82F6"
    icon: str = "📚"
    description: str = ""


class SubjectUpdate(BaseModel):
    name: str | None = None
    aliases: list[str] | None = None
    keywords: list[str] | None = None
    color: str | None = None
    icon: str | None = None
    description: str | None = None


@router.get("/subjects")
def list_subjects() -> dict:
    """获取所有科目列表（带题目统计）"""
    subjects = get_all_subjects()
    return {"subjects": subjects}


@router.get("/subjects/{subject_id}")
def get_subject(subject_id: int) -> dict:
    """获取单个科目详情"""
    with _connect() as conn:
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        subject = dict(row)
        try:
            subject["aliases"] = json.loads(subject.get("aliases") or "[]")
            subject["keywords"] = json.loads(subject.get("keywords") or "[]")
        except json.JSONDecodeError:
            subject["aliases"] = []
            subject["keywords"] = []

        return {"subject": subject}


@router.post("/subjects")
def create_subject(data: SubjectCreate) -> dict:
    """创建新科目"""
    with _connect() as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO subjects (name, aliases, keywords, color, icon, description)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    data.name,
                    json.dumps(data.aliases, ensure_ascii=False),
                    json.dumps(data.keywords, ensure_ascii=False),
                    data.color,
                    data.icon,
                    data.description,
                )
            )
            conn.commit()
            return {"id": cursor.lastrowid, "msg": "科目创建成功"}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"创建失败：{str(e)}")


@router.put("/subjects/{subject_id}")
def update_subject(subject_id: int, data: SubjectUpdate) -> dict:
    """更新科目信息"""
    with _connect() as conn:
        # 检查科目是否存在
        row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        # 构建更新语句
        updates = []
        params = []

        if data.name is not None:
            updates.append("name = ?")
            params.append(data.name)
        if data.aliases is not None:
            updates.append("aliases = ?")
            params.append(json.dumps(data.aliases, ensure_ascii=False))
        if data.keywords is not None:
            updates.append("keywords = ?")
            params.append(json.dumps(data.keywords, ensure_ascii=False))
        if data.color is not None:
            updates.append("color = ?")
            params.append(data.color)
        if data.icon is not None:
            updates.append("icon = ?")
            params.append(data.icon)
        if data.description is not None:
            updates.append("description = ?")
            params.append(data.description)

        if updates:
            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.append(subject_id)
            conn.execute(
                f"UPDATE subjects SET {', '.join(updates)} WHERE id = ?",
                params
            )
            conn.commit()

        return {"msg": "科目更新成功"}


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int) -> dict:
    """删除科目（会将该科目的题目归入未分类）"""
    with _connect() as conn:
        # 检查科目是否存在
        row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        # 将该科目的题目 subject_id 设为 NULL
        conn.execute("UPDATE questions SET subject_id = NULL WHERE subject_id = ?", (subject_id,))

        # 删除科目
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        conn.commit()

        return {"msg": "科目已删除"}


@router.post("/subjects/remap")
def remap_questions() -> dict:
    """批量重新映射所有未分类题目的科目"""
    count = remap_all_questions()
    return {"msg": f"重新映射了 {count} 道题目", "count": count}


@router.get("/subjects/unmapped")
def get_unmapped_subjects() -> dict:
    """获取未映射的 AI 识别科目列表"""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT
                ai_detected_subject,
                COUNT(*) as count,
                AVG(subject_confidence) as avg_confidence
            FROM questions
            WHERE subject_id IS NULL
                AND ai_detected_subject IS NOT NULL
                AND ai_detected_subject != ''
                AND ai_detected_subject != '未分类'
            GROUP BY ai_detected_subject
            ORDER BY count DESC
            """
        ).fetchall()

        return {"unmapped": [dict(row) for row in rows]}


@router.get("/stats/subjects")
def subject_stats() -> dict:
    """科目维度统计"""
    with _connect() as conn:
        # 各科目题量分布
        distribution = conn.execute(
            """
            SELECT
                COALESCE(s.name, '未分类') as subject,
                s.icon as icon,
                s.color as color,
                COUNT(q.id) as count,
                AVG(q.confidence) as avg_confidence,
                SUM(q.hit_count) as total_hits
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            GROUP BY subject, icon, color
            HAVING count > 0
            ORDER BY count DESC
            """
        ).fetchall()

        # 科目识别准确率分布
        recognition = conn.execute(
            """
            SELECT
                CASE
                    WHEN subject_confidence >= 0.8 THEN '高'
                    WHEN subject_confidence >= 0.6 THEN '中'
                    ELSE '低'
                END as confidence_level,
                COUNT(*) as count
            FROM questions
            WHERE ai_detected_subject IS NOT NULL AND ai_detected_subject != ''
            GROUP BY confidence_level
            ORDER BY
                CASE confidence_level
                    WHEN '高' THEN 1
                    WHEN '中' THEN 2
                    ELSE 3
                END
            """
        ).fetchall()

        return {
            "distribution": [dict(row) for row in distribution],
            "recognition": [dict(row) for row in recognition],
        }


@router.post("/subjects/{subject_id}/move")
def move_questions_to_subject(subject_id: int, question_ids: list[int]) -> dict:
    """将指定题目移动到指定科目"""
    with _connect() as conn:
        # 检查科目是否存在
        row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        # 批量更新
        placeholders = ",".join("?" * len(question_ids))
        conn.execute(
            f"UPDATE questions SET subject_id = ? WHERE id IN ({placeholders})",
            [subject_id] + question_ids
        )

        # 更新科目题目计数
        conn.execute(
            "UPDATE subjects SET question_count = (SELECT COUNT(*) FROM questions WHERE subject_id = subjects.id)"
        )

        conn.commit()
        return {"msg": f"已移动 {len(question_ids)} 道题目"}
