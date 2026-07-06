"""
科目映射服务

负责将 AI 识别的科目名称映射到标准科目
"""
from __future__ import annotations

import json
import re
from typing import Optional

from app.db.database import _connect


def normalize_subject(ai_detected_subject: str, confidence: float) -> tuple[Optional[int], str]:
    """
    将 AI 识别的科目名称映射到标准科目

    Args:
        ai_detected_subject: AI 识别的科目名称
        confidence: AI 识别的置信度

    Returns:
        (subject_id, normalized_name)
        - subject_id: 标准科目ID，未匹配时为 None
        - normalized_name: 标准化后的科目名称
    """
    if not ai_detected_subject or not ai_detected_subject.strip():
        return None, "未分类"

    ai_subject = ai_detected_subject.strip()

    # 1. 精确匹配标准名称
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, name FROM subjects WHERE name = ?",
            (ai_subject,)
        ).fetchone()
        if row:
            return row["id"], row["name"]

    # 2. 匹配别名
    with _connect() as conn:
        rows = conn.execute("SELECT id, name, aliases, keywords FROM subjects").fetchall()
        for row in rows:
            # 检查别名
            try:
                aliases = json.loads(row["aliases"] or "[]")
                if ai_subject in aliases:
                    return row["id"], row["name"]

                # 部分匹配别名（容错）
                for alias in aliases:
                    if _fuzzy_match(ai_subject, alias):
                        return row["id"], row["name"]
            except json.JSONDecodeError:
                pass

    # 3. 关键词匹配
    with _connect() as conn:
        rows = conn.execute("SELECT id, name, keywords FROM subjects").fetchall()
        best_match_id = None
        best_match_name = None
        best_score = 0

        for row in rows:
            try:
                keywords = json.loads(row["keywords"] or "[]")
                score = _calculate_keyword_score(ai_subject, keywords)
                if score > best_score and score >= 2:  # 至少匹配2个关键词
                    best_score = score
                    best_match_id = row["id"]
                    best_match_name = row["name"]
            except json.JSONDecodeError:
                pass

        if best_match_id:
            return best_match_id, best_match_name

    # 4. 未匹配到，置信度低时归入"未分类"
    if confidence < 0.6:
        return None, "未分类"

    # 5. 置信度高但未匹配，保留 AI 识别的名称
    return None, ai_subject


def _fuzzy_match(text1: str, text2: str) -> bool:
    """模糊匹配两个字符串"""
    # 去除空格后比较
    t1 = text1.replace(" ", "").lower()
    t2 = text2.replace(" ", "").lower()

    # 包含关系
    if t1 in t2 or t2 in t1:
        return True

    # 相似度匹配（简单的字符重叠率）
    common = len(set(t1) & set(t2))
    total = max(len(set(t1)), len(set(t2)))
    if total > 0 and common / total > 0.7:
        return True

    return False


def _calculate_keyword_score(text: str, keywords: list[str]) -> int:
    """计算文本与关键词的匹配分数"""
    text_lower = text.lower()
    score = 0

    for keyword in keywords:
        keyword_lower = keyword.lower()
        if keyword_lower in text_lower:
            score += 1

    return score


def auto_create_subject_if_needed(ai_detected_subject: str, confidence: float) -> Optional[int]:
    """
    如果 AI 识别的科目不存在，且置信度高，自动创建

    Args:
        ai_detected_subject: AI 识别的科目名称
        confidence: 置信度

    Returns:
        创建的科目ID，如果不创建则返回 None
    """
    if not ai_detected_subject or ai_detected_subject in ["未分类", "其他", "未知"]:
        return None

    # 只有置信度很高时才自动创建
    if confidence < 0.85:
        return None

    with _connect() as conn:
        # 检查是否已存在
        row = conn.execute(
            "SELECT id FROM subjects WHERE name = ?",
            (ai_detected_subject,)
        ).fetchone()
        if row:
            return row["id"]

        # 创建新科目
        cursor = conn.execute(
            "INSERT INTO subjects (name, aliases, keywords) VALUES (?, ?, ?)",
            (ai_detected_subject, "[]", "[]")
        )
        return cursor.lastrowid


def get_all_subjects() -> list[dict]:
    """获取所有科目列表"""
    with _connect() as conn:
        rows = conn.execute("""
            SELECT
                s.*,
                COUNT(q.id) as actual_count
            FROM subjects s
            LEFT JOIN questions q ON q.subject_id = s.id
            GROUP BY s.id
            ORDER BY actual_count DESC, s.name
        """).fetchall()

        subjects = []
        for row in rows:
            item = dict(row)
            # 解析 JSON 字段
            try:
                item["aliases"] = json.loads(item.get("aliases") or "[]")
            except json.JSONDecodeError:
                item["aliases"] = []
            try:
                item["keywords"] = json.loads(item.get("keywords") or "[]")
            except json.JSONDecodeError:
                item["keywords"] = []

            subjects.append(item)

        return subjects


def remap_all_questions() -> int:
    """
    重新映射所有未分类的题目

    Returns:
        重新映射的题目数量
    """
    with _connect() as conn:
        # 获取所有未分类但有 AI 识别科目的题目
        rows = conn.execute("""
            SELECT id, ai_detected_subject, subject_confidence
            FROM questions
            WHERE subject_id IS NULL
                AND ai_detected_subject IS NOT NULL
                AND ai_detected_subject != ''
        """).fetchall()

        remapped_count = 0
        for row in rows:
            subject_id, _ = normalize_subject(
                row["ai_detected_subject"],
                row["subject_confidence"] or 0.5
            )
            if subject_id:
                conn.execute(
                    "UPDATE questions SET subject_id = ? WHERE id = ?",
                    (subject_id, row["id"])
                )
                remapped_count += 1

        # 更新科目题目计数
        conn.execute("""
            UPDATE subjects
            SET question_count = (
                SELECT COUNT(*) FROM questions WHERE subject_id = subjects.id
            )
        """)

        conn.commit()
        return remapped_count
