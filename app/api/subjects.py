"""
科目管理 API

提供科目的 CRUD 操作、统计查询、批量重映射等功能
"""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Body, Header, HTTPException, Query
from pydantic import BaseModel

from app.api.auth import require_admin
from app.db.database import _connect, _sync_subject_counts
from app.services.subject_mapper import get_all_subjects, remap_all_questions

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
def list_subjects(authorization: str | None = Header(default=None)) -> dict:
    """获取所有科目列表（带题目统计）"""
    require_admin(authorization)
    subjects = get_all_subjects()
    return {"subjects": subjects}


@router.get("/subjects/unmapped")
def get_unmapped_subjects(authorization: str | None = Header(default=None)) -> dict:
    """获取未映射的 AI 识别科目列表"""
    require_admin(authorization)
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


@router.post("/subjects/remap")
def remap_questions(
    include_keywords: bool = Query(default=True),
    authorization: str | None = Header(default=None),
) -> dict:
    """批量重新映射所有未分类题目的科目"""
    require_admin(authorization)
    result = remap_all_questions(include_keyword_fallback=include_keywords)
    count = result["total"]
    return {
        "msg": f"重新映射了 {count} 道题目（AI科目 {result['ai_matched']} 道，关键词兜底 {result['keyword_matched']} 道）",
        "count": count,
        "ai_matched": result["ai_matched"],
        "keyword_matched": result["keyword_matched"],
    }


@router.get("/subjects/{subject_id}")
def get_subject(subject_id: int, authorization: str | None = Header(default=None)) -> dict:
    """获取单个科目详情"""
    require_admin(authorization)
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
def create_subject(data: SubjectCreate, authorization: str | None = Header(default=None)) -> dict:
    """创建新科目"""
    require_admin(authorization)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="科目名称不能为空")

    with _connect() as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO subjects (name, aliases, keywords, color, icon, description)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    json.dumps([a.strip() for a in data.aliases if a.strip()], ensure_ascii=False),
                    json.dumps([k.strip() for k in data.keywords if k.strip()], ensure_ascii=False),
                    data.color or "#3B82F6",
                    data.icon or "📚",
                    data.description or "",
                ),
            )
            return {"id": cursor.lastrowid, "msg": "科目创建成功"}
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"科目「{name}」已存在") from exc


@router.put("/subjects/{subject_id}")
def update_subject(
    subject_id: int,
    data: SubjectUpdate,
    authorization: str | None = Header(default=None),
) -> dict:
    """更新科目信息"""
    require_admin(authorization)
    with _connect() as conn:
        row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        updates = []
        params: list = []

        if data.name is not None:
            name = data.name.strip()
            if not name:
                raise HTTPException(status_code=400, detail="科目名称不能为空")
            updates.append("name = ?")
            params.append(name)
        if data.aliases is not None:
            updates.append("aliases = ?")
            params.append(json.dumps([a.strip() for a in data.aliases if a.strip()], ensure_ascii=False))
        if data.keywords is not None:
            updates.append("keywords = ?")
            params.append(json.dumps([k.strip() for k in data.keywords if k.strip()], ensure_ascii=False))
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
            try:
                conn.execute(
                    f"UPDATE subjects SET {', '.join(updates)} WHERE id = ?",
                    params,
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(status_code=409, detail="科目名称已存在") from exc

        return {"msg": "科目更新成功"}


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int, authorization: str | None = Header(default=None)) -> dict:
    """删除科目（会将该科目的题目归入未分类）"""
    require_admin(authorization)
    with _connect() as conn:
        row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="科目不存在")

        conn.execute("UPDATE questions SET subject_id = NULL WHERE subject_id = ?", (subject_id,))
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        return {"msg": "科目已删除"}


@router.get("/stats/subjects")
def subject_stats(authorization: str | None = Header(default=None)) -> dict:
    """科目维度统计"""
    require_admin(authorization)
    with _connect() as conn:
        distribution = conn.execute(
            """
            SELECT
                s.id as subject_id,
                COALESCE(s.name, '未分类') as subject,
                s.icon as icon,
                s.color as color,
                COUNT(q.id) as count,
                AVG(q.confidence) as avg_confidence,
                COALESCE(SUM(q.hit_count), 0) as total_hits
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            GROUP BY s.id, subject, icon, color
            HAVING count > 0
            ORDER BY count DESC
            """
        ).fetchall()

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
def move_questions_to_subject(
    subject_id: int,
    question_ids: list[int] = Body(...),
    authorization: str | None = Header(default=None),
) -> dict:
    """将指定题目移动到指定科目（subject_id=0 表示移至未分类）"""
    require_admin(authorization)
    clean_ids = sorted({int(qid) for qid in question_ids if int(qid) > 0})
    if not clean_ids:
        raise HTTPException(status_code=400, detail="请至少选择一道题目")

    with _connect() as conn:
        target_subject_id: int | None = None
        if subject_id > 0:
            row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="科目不存在")
            target_subject_id = subject_id

        placeholders = ",".join("?" for _ in clean_ids)
        cursor = conn.execute(
            f"UPDATE questions SET subject_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
            [target_subject_id, *clean_ids],
        )
        _sync_subject_counts(conn)
        return {"msg": f"已移动 {cursor.rowcount} 道题目", "count": cursor.rowcount}
