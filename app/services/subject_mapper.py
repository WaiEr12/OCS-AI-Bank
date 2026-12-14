"""
科目映射服务

负责将 AI 识别的科目名称映射到标准科目，并提供题目关键词兜底分类。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

from app.db.database import _connect, _sync_subject_counts


def _load_subjects_for_matching(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id, name, aliases, keywords FROM subjects ORDER BY id ASC").fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            aliases = json.loads(row["aliases"] or "[]")
            if not isinstance(aliases, list):
                aliases = []
        except json.JSONDecodeError:
            aliases = []
        try:
            keywords = json.loads(row["keywords"] or "[]")
            if not isinstance(keywords, list):
                keywords = []
        except json.JSONDecodeError:
            keywords = []
        result.append(
            {
                "id": row["id"],
                "name": str(row["name"]),
                "aliases": [str(a).strip() for a in aliases if str(a).strip()],
                "keywords": [str(k).strip() for k in keywords if str(k).strip()],
            }
        )
    return result


def list_subject_names() -> list[str]:
    """返回所有标准科目名称，用于 Prompt 约束"""
    try:
        with _connect() as conn:
            rows = conn.execute("SELECT name FROM subjects ORDER BY id ASC").fetchall()
            return [str(row["name"]) for row in rows if row["name"]]
    except sqlite3.Error:
        return []


def _match_subject_from_list(
    ai_subject: str,
    confidence: float,
    subjects: list[dict[str, Any]],
) -> tuple[Optional[int], str]:
    ai_lower = ai_subject.lower()

    # 1. 精确匹配标准名称（不区分大小写）
    for subject in subjects:
        if subject["name"].lower() == ai_lower:
            return subject["id"], subject["name"]

    # 2. 精确匹配别名
    for subject in subjects:
        for alias in subject["aliases"]:
            if alias.lower() == ai_lower:
                return subject["id"], subject["name"]

    # 3. 模糊匹配标准名称与别名（避免单字误匹配）
    for subject in subjects:
        if _fuzzy_match(ai_subject, subject["name"]):
            return subject["id"], subject["name"]
        for alias in subject["aliases"]:
            if _fuzzy_match(ai_subject, alias):
                return subject["id"], subject["name"]

    # 4. 关键词匹配
    best_match_id = None
    best_match_name = None
    best_score = 0
    for subject in subjects:
        score = _calculate_keyword_score(ai_subject, subject["keywords"])
        if score > best_score and score >= 2:
            best_score = score
            best_match_id = subject["id"]
            best_match_name = subject["name"]

    if best_match_id is not None and best_match_name is not None:
        return best_match_id, best_match_name

    # 5. 未匹配到，置信度低时归入"未分类"
    if confidence < 0.6:
        return None, "未分类"

    return None, ai_subject


def normalize_subject(ai_detected_subject: str, confidence: float) -> tuple[Optional[int], str]:
    """将 AI 识别的科目名称映射到标准科目"""
    if not ai_detected_subject or not ai_detected_subject.strip():
        return None, "未分类"

    ai_subject = ai_detected_subject.strip()
    with _connect() as conn:
        subjects = _load_subjects_for_matching(conn)
    return _match_subject_from_list(ai_subject, confidence, subjects)


def classify_by_keywords(
    title: str,
    options: list[str] | None = None,
    *,
    subjects_cache: list[dict[str, Any]] | None = None,
) -> tuple[Optional[int], str]:
    """根据题干和选项关键词进行兜底科目分类（要求至少命中 2 个关键词或完整出现科目名）"""
    text_parts = [title or ""]
    if options:
        text_parts.extend(str(opt) for opt in options)
    combined = " ".join(text_parts).strip()
    if len(combined) < 4:
        return None, "未分类"

    if subjects_cache is None:
        with _connect() as conn:
            subjects = _load_subjects_for_matching(conn)
    else:
        subjects = subjects_cache

    combined_lower = combined.lower()
    best_id: Optional[int] = None
    best_name: str = "未分类"
    best_score = 0

    for subject in subjects:
        score = _calculate_keyword_score(combined_lower, subject["keywords"])
        # 如果题干直接包含 3 字以上的标准科目名，额外加权
        name_lower = subject["name"].lower()
        if len(name_lower) >= 3 and name_lower in combined_lower:
            score += 2
        if score > best_score and score >= 2:
            best_score = score
            best_id = subject["id"]
            best_name = subject["name"]

    return best_id, best_name


def _fuzzy_match(text1: str, text2: str) -> bool:
    """模糊匹配两个科目字符串"""
    t1 = text1.replace(" ", "").lower()
    t2 = text2.replace(" ", "").lower()
    if not t1 or not t2:
        return False

    if t1 == t2:
        return True

    # 避免单字符（如 "法"、"数"、"A"）造成大范围误匹配
    if min(len(t1), len(t2)) < 2:
        return False

    if t1 in t2 or t2 in t1:
        return True

    common = len(set(t1) & set(t2))
    total = max(len(set(t1)), len(set(t2)))
    if total >= 3 and common / total > 0.7:
        return True

    return False


def _calculate_keyword_score(text: str, keywords: list[str]) -> int:
    """计算文本与关键词的匹配分数（按去重后的关键词计分）"""
    text_lower = text.lower()
    score = 0
    seen: set[str] = set()

    for keyword in keywords:
        keyword_lower = keyword.strip().lower()
        if not keyword_lower or len(keyword_lower) < 2 or keyword_lower in seen:
            continue
        seen.add(keyword_lower)
        if keyword_lower in text_lower:
            score += 1

    return score


def auto_create_subject_if_needed(ai_detected_subject: str, confidence: float) -> Optional[int]:
    """如果 AI 识别的科目不存在，且置信度高，自动创建"""
    cleaned = (ai_detected_subject or "").strip()
    if not cleaned or cleaned in {"未分类", "其他", "未知"} or len(cleaned) < 2:
        return None

    if confidence < 0.85:
        return None

    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM subjects WHERE name = ?",
            (cleaned,),
        ).fetchone()
        if row:
            return row["id"]

        cursor = conn.execute(
            "INSERT INTO subjects (name, aliases, keywords) VALUES (?, ?, ?)",
            (cleaned, "[]", "[]"),
        )
        return cursor.lastrowid


def get_all_subjects() -> list[dict[str, Any]]:
    """获取所有科目列表"""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT
                s.*,
                COUNT(q.id) as actual_count
            FROM subjects s
            LEFT JOIN questions q ON q.subject_id = s.id
            GROUP BY s.id
            ORDER BY actual_count DESC, s.name
            """
        ).fetchall()

        subjects = []
        for row in rows:
            item = dict(row)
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


def remap_all_questions(*, include_keyword_fallback: bool = True) -> dict[str, int]:
    """
    重新映射所有未分类的题目。
    优先使用 ai_detected_subject 匹配；若启用 include_keyword_fallback，则对仍未分类的题目执行关键词兜底分类。
    """
    with _connect() as conn:
        subjects = _load_subjects_for_matching(conn)
        rows = conn.execute(
            """
            SELECT id, title, options, ai_detected_subject, subject_confidence
            FROM questions
            WHERE subject_id IS NULL
            """
        ).fetchall()

        ai_matched = 0
        keyword_matched = 0

        for row in rows:
            subject_id: Optional[int] = None
            ai_subject = (row["ai_detected_subject"] or "").strip()
            if ai_subject:
                subject_id, _ = _match_subject_from_list(
                    ai_subject,
                    float(row["subject_confidence"] or 0.5),
                    subjects,
                )
                if subject_id is not None:
                    ai_matched += 1

            if subject_id is None and include_keyword_fallback:
                options_list: list[str] = []
                if row["options"]:
                    try:
                        parsed = json.loads(row["options"])
                        if isinstance(parsed, list):
                            options_list = [str(x) for x in parsed]
                    except json.JSONDecodeError:
                        pass
                subject_id, _ = classify_by_keywords(
                    row["title"] or "",
                    options_list,
                    subjects_cache=subjects,
                )
                if subject_id is not None:
                    keyword_matched += 1

            if subject_id is not None:
                conn.execute(
                    "UPDATE questions SET subject_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (subject_id, row["id"]),
                )

        _sync_subject_counts(conn)
        return {
            "total": ai_matched + keyword_matched,
            "ai_matched": ai_matched,
            "keyword_matched": keyword_matched,
        }
