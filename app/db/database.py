from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.config import get_settings


def _connect() -> sqlite3.Connection:
    db_path = Path(get_settings().database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    for key in ("options", "answer_items"):
        if item.get(key):
            try:
                item[key] = json.loads(item[key])
            except json.JSONDecodeError:
                pass
    return item


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                normalized_title TEXT NOT NULL,
                title_hash TEXT NOT NULL,
                question_type TEXT NOT NULL,
                options TEXT,
                answer TEXT NOT NULL,
                answer_items TEXT,
                analysis TEXT,
                confidence REAL DEFAULT 0,
                source TEXT NOT NULL,
                provider TEXT,
                model TEXT,
                verified INTEGER DEFAULT 0,
                hit_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_questions_hash_type_options
            ON questions(title_hash, question_type, options)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS provider_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_title TEXT NOT NULL,
                question_type TEXT NOT NULL,
                provider TEXT,
                model TEXT,
                success INTEGER NOT NULL,
                duration_ms INTEGER DEFAULT 0,
                error TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def find_cached_question(title_hash: str, question_type: str, options_json: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM questions
            WHERE title_hash = ? AND question_type = ? AND COALESCE(options, '') = COALESCE(?, '')
            ORDER BY verified DESC, updated_at DESC
            LIMIT 1
            """,
            (title_hash, question_type, options_json),
        ).fetchone()
        if row:
            conn.execute("UPDATE questions SET hit_count = hit_count + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (row["id"],))
        return _row_to_dict(row)


def find_similar_cached_question(normalized_title: str, question_type: str) -> dict[str, Any] | None:
    compact = "".join(str(normalized_title).lower().split())
    if len(compact) < 6:
        return None

    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM questions
            WHERE question_type = ?
            ORDER BY verified DESC, hit_count DESC, updated_at DESC
            LIMIT 500
            """,
            (question_type,),
        ).fetchall()
        best: sqlite3.Row | None = None
        best_score = 0.0
        for row in rows:
            candidate = "".join(str(row["normalized_title"]).lower().split())
            if not candidate:
                continue
            score = _similarity(compact, candidate)
            if score > best_score:
                best = row
                best_score = score
        if best is not None and best_score >= 0.92:
            conn.execute(
                "UPDATE questions SET hit_count = hit_count + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (best["id"],),
            )
            item = _row_to_dict(best)
            if item:
                item["similarity"] = best_score
            return item
    return None


def _similarity(left: str, right: str) -> float:
    if left == right:
        return 1.0
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def save_question(
    *,
    title: str,
    normalized_title: str,
    title_hash: str,
    question_type: str,
    options_json: str,
    answer: str,
    answer_items_json: str,
    analysis: str,
    confidence: float,
    source: str,
    provider: str,
    model: str,
    verified: bool = False,
    ai_detected_subject: str = "",
    subject_confidence: float = 0.0,
) -> dict[str, Any]:
    from app.services.subject_mapper import normalize_subject, auto_create_subject_if_needed

    # 科目映射
    subject_id, normalized_subject = normalize_subject(ai_detected_subject, subject_confidence)

    # 如果未匹配到标准科目，但置信度高，考虑自动创建
    if subject_id is None and subject_confidence >= 0.85:
        subject_id = auto_create_subject_if_needed(ai_detected_subject, subject_confidence)

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO questions (
                title, normalized_title, title_hash, question_type, options, answer,
                answer_items, analysis, confidence, source, provider, model, verified,
                subject_id, ai_detected_subject, subject_confidence
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(title_hash, question_type, options)
            DO UPDATE SET
                title = excluded.title,
                normalized_title = excluded.normalized_title,
                answer = excluded.answer,
                answer_items = excluded.answer_items,
                analysis = excluded.analysis,
                confidence = excluded.confidence,
                source = excluded.source,
                provider = excluded.provider,
                model = excluded.model,
                verified = excluded.verified,
                subject_id = excluded.subject_id,
                ai_detected_subject = excluded.ai_detected_subject,
                subject_confidence = excluded.subject_confidence,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                title,
                normalized_title,
                title_hash,
                question_type,
                options_json,
                answer,
                answer_items_json,
                analysis,
                confidence,
                source,
                provider,
                model,
                1 if verified else 0,
                subject_id,
                ai_detected_subject,
                subject_confidence,
            ),
        )

        # 更新科目题目计数
        if subject_id:
            conn.execute(
                "UPDATE subjects SET question_count = question_count + 1 WHERE id = ?",
                (subject_id,)
            )

        row = conn.execute(
            "SELECT * FROM questions WHERE title_hash = ? AND question_type = ? AND COALESCE(options, '') = COALESCE(?, '')",
            (title_hash, question_type, options_json),
        ).fetchone()
        item = _row_to_dict(row)
        assert item is not None
        return item


def create_manual_question(
    *,
    title: str,
    normalized_title: str,
    title_hash: str,
    question_type: str,
    options_json: str,
    answer: str,
    answer_items_json: str,
    analysis: str,
) -> dict[str, Any]:
    return save_question(
        title=title,
        normalized_title=normalized_title,
        title_hash=title_hash,
        question_type=question_type,
        options_json=options_json,
        answer=answer,
        answer_items_json=answer_items_json,
        analysis=analysis,
        confidence=1,
        source="manual",
        provider="manual",
        model="manual",
        verified=True,
    )


def list_questions(q: str, question_type: str, limit: int, offset: int) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if q:
        clauses.append("(title LIKE ? OR answer LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if question_type:
        aliases = _question_type_aliases(question_type)
        placeholders = ", ".join("?" for _ in aliases)
        clauses.append(f"question_type IN ({placeholders})")
        params.extend(aliases)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.extend([limit, offset])

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM questions
            {where}
            ORDER BY verified DESC, updated_at DESC
            LIMIT ? OFFSET ?
            """,
            params,
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]


def _question_type_aliases(question_type: str) -> list[str]:
    if question_type == "blank":
        return ["blank", "completion", "fill"]
    if question_type == "short":
        return ["short", "essay"]
    return [question_type]


def get_question(question_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        return _row_to_dict(conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone())


def update_question(
    question_id: int,
    title: str,
    normalized_title: str,
    title_hash: str,
    question_type: str,
    options_json: str,
    answer: str,
    answer_items_json: str,
    analysis: str,
    verified: bool,
) -> dict[str, Any] | None:
    with _connect() as conn:
        conn.execute(
            """
            UPDATE questions
            SET title = ?, normalized_title = ?, title_hash = ?, question_type = ?, options = ?,
                answer = ?, answer_items = ?, analysis = ?, source = 'manual',
                verified = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                title,
                normalized_title,
                title_hash,
                question_type,
                options_json,
                answer,
                answer_items_json,
                analysis,
                1 if verified else 0,
                question_id,
            ),
        )
        return _row_to_dict(conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone())


def delete_question(question_id: int) -> bool:
    with _connect() as conn:
        cursor = conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
        return cursor.rowcount > 0


def export_questions() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM questions ORDER BY id ASC").fetchall()
        return [_row_to_dict(row) or {} for row in rows]


def import_questions(items: list[dict[str, Any]]) -> int:
    count = 0
    for item in items:
        title = str(item.get("title") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if not title or not answer:
            continue
        save_question(
            title=title,
            normalized_title=str(item.get("normalized_title") or title),
            title_hash=str(item.get("title_hash") or ""),
            question_type=str(item.get("question_type") or "unknown"),
            options_json=json.dumps(item.get("options") or [], ensure_ascii=False, separators=(",", ":")),
            answer=answer,
            answer_items_json=json.dumps(item.get("answer_items") or [answer], ensure_ascii=False, separators=(",", ":")),
            analysis=str(item.get("analysis") or ""),
            confidence=float(item.get("confidence") or 1),
            source=str(item.get("source") or "manual"),
            provider=str(item.get("provider") or "import"),
            model=str(item.get("model") or "import"),
            verified=bool(item.get("verified", True)),
        )
        count += 1
    return count


def log_provider_call(
    *,
    question_title: str,
    question_type: str,
    provider: str,
    model: str,
    success: bool,
    duration_ms: int,
    error: str = "",
) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO provider_logs (
                question_title, question_type, provider, model, success, duration_ms, error
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (question_title, question_type, provider, model, 1 if success else 0, duration_ms, error),
        )


def list_provider_logs(limit: int = 20, offset: int = 0) -> dict[str, Any]:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM provider_logs").fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM provider_logs ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }


def get_stats() -> dict[str, Any]:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        verified = conn.execute("SELECT COUNT(*) FROM questions WHERE verified = 1").fetchone()[0]
        ai = conn.execute("SELECT COUNT(*) FROM questions WHERE source = 'ai'").fetchone()[0]
        manual = conn.execute("SELECT COUNT(*) FROM questions WHERE source = 'manual'").fetchone()[0]
        hits = conn.execute("SELECT COALESCE(SUM(hit_count), 0) FROM questions").fetchone()[0]
        low_confidence = conn.execute("SELECT COUNT(*) FROM questions WHERE confidence < 0.6").fetchone()[0]
        ai_calls = conn.execute("SELECT COUNT(*) FROM provider_logs").fetchone()[0]
        ai_failures = conn.execute("SELECT COUNT(*) FROM provider_logs WHERE success = 0").fetchone()[0]
        type_rows = conn.execute(
            """
            SELECT
                CASE WHEN question_type = 'completion' THEN 'blank' ELSE question_type END AS question_type,
                COUNT(*) AS count
            FROM questions
            GROUP BY CASE WHEN question_type = 'completion' THEN 'blank' ELSE question_type END
            ORDER BY count DESC
            """
        ).fetchall()
        return {
            "total": total,
            "verified": verified,
            "ai": ai,
            "manual": manual,
            "hit_count": hits,
            "low_confidence": low_confidence,
            "ai_calls": ai_calls,
            "ai_failures": ai_failures,
            "types": [dict(row) for row in type_rows],
        }
