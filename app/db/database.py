from __future__ import annotations

from contextlib import contextmanager
from difflib import SequenceMatcher
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator

from app.config import get_settings

_UNSET: Any = object()
_DEFAULT_SUBJECTS_CONFIG = Path("docs/subjects_keywords.json")


class DuplicateQuestionError(ValueError):
    """Raised when updating a question conflicts with an existing unique question key."""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    db_path = Path(get_settings().database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    for key in ("options", "answer_items"):
        if item.get(key):
            try:
                item[key] = json.loads(item[key])
            except (json.JSONDecodeError, TypeError):
                pass
    return item


def _sync_subject_counts(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE subjects
        SET question_count = (
            SELECT COUNT(*) FROM questions WHERE subject_id = subjects.id
        )
        """
    )


def _seed_default_subjects(conn: sqlite3.Connection, config_path: Path = _DEFAULT_SUBJECTS_CONFIG) -> int:
    if not config_path.exists():
        return 0
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    subjects = data.get("subjects", [])
    inserted = 0
    for subject in subjects:
        name = str(subject.get("name") or "").strip()
        if not name:
            continue
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO subjects (name, aliases, keywords, color, icon, description)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                json.dumps(subject.get("aliases") or [], ensure_ascii=False),
                json.dumps(subject.get("keywords") or [], ensure_ascii=False),
                subject.get("color", "#3B82F6"),
                subject.get("icon", "📚"),
                subject.get("description", ""),
            ),
        )
        if cursor.rowcount > 0:
            inserted += 1
    return inserted


def init_db(*, seed_subjects: bool = True) -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                aliases TEXT,
                keywords TEXT,
                color TEXT DEFAULT '#3B82F6',
                icon TEXT DEFAULT '📚',
                description TEXT,
                question_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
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
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
                ai_detected_subject TEXT,
                subject_confidence REAL DEFAULT 0
            )
            """
        )

        # 兼容旧版数据库：自动补充科目相关字段
        existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
        if "subject_id" not in existing_cols:
            conn.execute("ALTER TABLE questions ADD COLUMN subject_id INTEGER REFERENCES subjects(id)")
        if "ai_detected_subject" not in existing_cols:
            conn.execute("ALTER TABLE questions ADD COLUMN ai_detected_subject TEXT")
        if "subject_confidence" not in existing_cols:
            conn.execute("ALTER TABLE questions ADD COLUMN subject_confidence REAL DEFAULT 0")

        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_questions_hash_type_options
            ON questions(title_hash, question_type, options)
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_subject_id ON questions(subject_id)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_questions_ai_detected_subject ON questions(ai_detected_subject)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_questions_type_verified ON questions(question_type, verified)"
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
        conn.execute("CREATE INDEX IF NOT EXISTS idx_provider_logs_created_at ON provider_logs(created_at DESC)")

        if seed_subjects:
            subject_count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
            if subject_count == 0:
                _seed_default_subjects(conn)


def find_cached_question(title_hash: str, question_type: str, options_json: str) -> dict[str, Any] | None:
    aliases = _question_type_aliases(question_type)
    placeholders = ", ".join("?" for _ in aliases)
    with _connect() as conn:
        row = conn.execute(
            f"""
            SELECT * FROM questions
            WHERE title_hash = ? AND question_type IN ({placeholders}) AND COALESCE(options, '') = COALESCE(?, '')
            ORDER BY verified DESC, updated_at DESC
            LIMIT 1
            """,
            [title_hash, *aliases, options_json],
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE questions SET hit_count = hit_count + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (row["id"],),
            )
        return _row_to_dict(row)


def _parse_options_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return []


def find_similar_cached_question(
    normalized_title: str,
    question_type: str,
    options: list[str] | None = None,
) -> dict[str, Any] | None:
    compact = "".join(str(normalized_title).lower().split())
    if len(compact) < 6:
        return None

    incoming_options = _parse_options_list(options)
    is_choice = question_type in {"single", "multiple"}
    aliases = _question_type_aliases(question_type)
    placeholders = ", ".join("?" for _ in aliases)

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM questions
            WHERE question_type IN ({placeholders})
            ORDER BY verified DESC, hit_count DESC, updated_at DESC
            LIMIT 500
            """,
            aliases,
        ).fetchall()
        best: sqlite3.Row | None = None
        best_score = 0.0
        for row in rows:
            candidate = "".join(str(row["normalized_title"]).lower().split())
            if not candidate:
                continue

            # 选择题必须确保选项一致，避免选项顺序或内容不同导致返回错误的字母答案
            if is_choice:
                candidate_options = _parse_options_list(row["options"])
                if incoming_options or candidate_options:
                    if candidate_options != incoming_options:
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
                item["similarity"] = round(best_score, 4)
            return item
    return None


def _similarity(left: str, right: str) -> float:
    if left == right:
        return 1.0
    if not left or not right:
        return 0.0
    len_ratio = min(len(left), len(right)) / max(len(left), len(right))
    if len_ratio < 0.8:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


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
    subject_id: int | None = None,
    ai_detected_subject: str = "",
    subject_confidence: float = 0.0,
) -> dict[str, Any]:
    from app.services.subject_mapper import (
        auto_create_subject_if_needed,
        classify_by_keywords,
        normalize_subject,
    )

    resolved_subject_id: int | None = None
    if subject_id is not None:
        resolved_subject_id = subject_id if subject_id > 0 else None
    else:
        if ai_detected_subject and ai_detected_subject.strip():
            resolved_subject_id, _ = normalize_subject(ai_detected_subject, subject_confidence)
            if resolved_subject_id is None and subject_confidence >= 0.85:
                resolved_subject_id = auto_create_subject_if_needed(ai_detected_subject, subject_confidence)

        if resolved_subject_id is None:
            options_list = _parse_options_list(options_json)
            kw_subject_id, _ = classify_by_keywords(title, options_list)
            if kw_subject_id is not None:
                resolved_subject_id = kw_subject_id

    with _connect() as conn:
        if resolved_subject_id is not None:
            exists = conn.execute("SELECT id FROM subjects WHERE id = ?", (resolved_subject_id,)).fetchone()
            if not exists:
                resolved_subject_id = None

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
                subject_id = COALESCE(excluded.subject_id, questions.subject_id),
                ai_detected_subject = CASE
                    WHEN excluded.ai_detected_subject != '' THEN excluded.ai_detected_subject
                    ELSE questions.ai_detected_subject
                END,
                subject_confidence = CASE
                    WHEN excluded.subject_confidence > 0 THEN excluded.subject_confidence
                    ELSE questions.subject_confidence
                END,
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
                resolved_subject_id,
                ai_detected_subject,
                subject_confidence,
            ),
        )

        _sync_subject_counts(conn)

        row = conn.execute(
            """
            SELECT q.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            WHERE q.title_hash = ? AND q.question_type = ? AND COALESCE(q.options, '') = COALESCE(?, '')
            """,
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
    subject_id: int | None = None,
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
        subject_id=subject_id,
    )


def list_questions(
    q: str = "",
    question_type: str = "",
    limit: int = 50,
    offset: int = 0,
    subject_id: int | None = None,
    verified: bool | None = None,
    source: str = "",
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if q:
        clauses.append("(q.title LIKE ? OR q.answer LIKE ? OR COALESCE(q.analysis, '') LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    if question_type:
        aliases = _question_type_aliases(question_type)
        placeholders = ", ".join("?" for _ in aliases)
        clauses.append(f"q.question_type IN ({placeholders})")
        params.extend(aliases)
    if subject_id is not None:
        if subject_id == 0:
            clauses.append("q.subject_id IS NULL")
        else:
            clauses.append("q.subject_id = ?")
            params.append(subject_id)
    if verified is not None:
        clauses.append("q.verified = ?")
        params.append(1 if verified else 0)
    if source:
        clauses.append("q.source = ?")
        params.append(source)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with _connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM questions q {where}", params).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT q.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            {where}
            ORDER BY q.verified DESC, q.updated_at DESC, q.id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        return {
            "items": [_row_to_dict(row) or {} for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }


def _question_type_aliases(question_type: str) -> list[str]:
    if question_type == "blank":
        return ["blank", "completion", "fill"]
    if question_type == "short":
        return ["short", "essay"]
    return [question_type]


def get_question(question_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT q.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            WHERE q.id = ?
            """,
            (question_id,),
        ).fetchone()
        return _row_to_dict(row)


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
    subject_id: int | None = _UNSET,
) -> dict[str, Any] | None:
    with _connect() as conn:
        existing = conn.execute("SELECT id, subject_id FROM questions WHERE id = ?", (question_id,)).fetchone()
        if existing is None:
            return None

        if subject_id is _UNSET:
            next_subject_id = existing["subject_id"]
        elif subject_id is None or subject_id <= 0:
            next_subject_id = None
        else:
            subject_row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
            if subject_row is None:
                raise ValueError("所选科目不存在")
            next_subject_id = subject_id

        try:
            conn.execute(
                """
                UPDATE questions
                SET title = ?, normalized_title = ?, title_hash = ?, question_type = ?, options = ?,
                    answer = ?, answer_items = ?, analysis = ?, source = 'manual',
                    verified = ?, subject_id = ?, updated_at = CURRENT_TIMESTAMP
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
                    next_subject_id,
                    question_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateQuestionError("已存在相同题目、题型和选项的记录") from exc

        _sync_subject_counts(conn)

        row = conn.execute(
            """
            SELECT q.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            WHERE q.id = ?
            """,
            (question_id,),
        ).fetchone()
        return _row_to_dict(row)


def delete_question(question_id: int) -> bool:
    with _connect() as conn:
        cursor = conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
        if cursor.rowcount > 0:
            _sync_subject_counts(conn)
            return True
        return False


def batch_update_questions(
    question_ids: list[int],
    action: str,
    subject_id: int | None = None,
) -> int:
    clean_ids = sorted({int(qid) for qid in question_ids if int(qid) > 0})
    if not clean_ids:
        raise ValueError("请至少选择一道题目")

    placeholders = ", ".join("?" for _ in clean_ids)
    with _connect() as conn:
        if action == "delete":
            cursor = conn.execute(f"DELETE FROM questions WHERE id IN ({placeholders})", clean_ids)
            _sync_subject_counts(conn)
            return cursor.rowcount
        if action == "verify":
            cursor = conn.execute(
                f"UPDATE questions SET verified = 1, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
                clean_ids,
            )
            return cursor.rowcount
        if action == "unverify":
            cursor = conn.execute(
                f"UPDATE questions SET verified = 0, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
                clean_ids,
            )
            return cursor.rowcount
        if action == "move_subject":
            target_subject_id: int | None = None
            if subject_id is not None and subject_id > 0:
                row = conn.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
                if not row:
                    raise ValueError("目标科目不存在")
                target_subject_id = subject_id
            cursor = conn.execute(
                f"UPDATE questions SET subject_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
                [target_subject_id, *clean_ids],
            )
            _sync_subject_counts(conn)
            return cursor.rowcount
        raise ValueError(f"不支持的批量操作: {action}")


def export_questions() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT q.*, s.name AS subject_name
            FROM questions q
            LEFT JOIN subjects s ON q.subject_id = s.id
            ORDER BY q.id ASC
            """
        ).fetchall()
        return [_row_to_dict(row) or {} for row in rows]


def import_questions(items: list[dict[str, Any]]) -> int:
    count = 0
    with _connect() as conn:
        subject_name_to_id = {
            row["name"]: row["id"]
            for row in conn.execute("SELECT id, name FROM subjects").fetchall()
        }

    for item in items:
        title = str(item.get("title") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if not title or not answer:
            continue

        raw_subject_id = item.get("subject_id")
        subject_id: int | None = None
        if raw_subject_id is not None and str(raw_subject_id).strip() != "":
            try:
                parsed_id = int(raw_subject_id)
                if parsed_id > 0:
                    subject_id = parsed_id
            except (TypeError, ValueError):
                subject_id = None

        if subject_id is None and item.get("subject_name"):
            subject_id = subject_name_to_id.get(str(item["subject_name"]).strip())

        ai_detected_subject = str(item.get("ai_detected_subject") or item.get("subject_name") or "").strip()
        try:
            subject_confidence = float(item.get("subject_confidence") or 0.0)
        except (TypeError, ValueError):
            subject_confidence = 0.0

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
            subject_id=subject_id,
            ai_detected_subject=ai_detected_subject,
            subject_confidence=subject_confidence,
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
        classified = conn.execute("SELECT COUNT(*) FROM questions WHERE subject_id IS NOT NULL").fetchone()[0]
        ai_calls = conn.execute("SELECT COUNT(*) FROM provider_logs").fetchone()[0]
        ai_failures = conn.execute("SELECT COUNT(*) FROM provider_logs WHERE success = 0").fetchone()[0]
        type_rows = conn.execute(
            """
            SELECT
                CASE WHEN question_type IN ('completion', 'fill') THEN 'blank'
                     WHEN question_type = 'essay' THEN 'short'
                     ELSE question_type END AS question_type,
                COUNT(*) AS count
            FROM questions
            GROUP BY CASE WHEN question_type IN ('completion', 'fill') THEN 'blank'
                          WHEN question_type = 'essay' THEN 'short'
                          ELSE question_type END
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
            "classified": classified,
            "uncategorized": total - classified,
            "ai_calls": ai_calls,
            "ai_failures": ai_failures,
            "types": [dict(row) for row in type_rows],
        }
