import sqlite3
from pathlib import Path

from app import config as config_module
from app.db.database import (
    _connect,
    batch_update_questions,
    create_manual_question,
    delete_question,
    find_similar_cached_question,
    init_db,
    list_questions,
    save_question,
    update_question,
)
from app.services.normalizer import answer_items_to_json, prepare_question


def test_init_db_upgrades_legacy_schema(tmp_path: Path, monkeypatch):
    legacy_db = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(legacy_db)
    conn.execute(
        """
        CREATE TABLE questions (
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
    conn.commit()
    conn.close()

    env_file = tmp_path / ".env"
    env_file.write_text(f"DATABASE_PATH={legacy_db.as_posix()}\n", encoding="utf-8")
    monkeypatch.setattr(config_module, "ENV_PATH", env_file)
    config_module.reload_settings()

    init_db(seed_subjects=True)

    with _connect() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
        assert {"subject_id", "ai_detected_subject", "subject_confidence"}.issubset(cols)
        subject_count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        assert subject_count > 0


def test_similarity_is_order_sensitive_and_checks_options(isolated_env):
    p1 = prepare_question(
        "关于甲大于乙且丙大于丁的逻辑关系判断",
        "single",
        ["A. 甲最大", "B. 乙最大", "C. 丙最大", "D. 丁最大"],
    )
    create_manual_question(
        title=p1["title"],
        normalized_title=p1["normalized_title"],
        title_hash=p1["title_hash"],
        question_type=p1["question_type"],
        options_json=p1["options_json"],
        answer="A",
        answer_items_json=answer_items_to_json(["A"]),
        analysis="",
    )

    # 语序颠倒不应误命中
    reversed_hit = find_similar_cached_question(
        "关于丁大于丙且乙大于甲的逻辑关系判断",
        "single",
        ["A. 甲最大", "B. 乙最大", "C. 丙最大", "D. 丁最大"],
    )
    assert reversed_hit is None

    # 题干高度相似但选项顺序不同，不应返回错误选项字母
    shuffled_options_hit = find_similar_cached_question(
        "关于甲大于乙且丙大于丁的逻辑关系判断题",
        "single",
        ["A. 丁最大", "B. 丙最大", "C. 乙最大", "D. 甲最大"],
    )
    assert shuffled_options_hit is None

    # 题干高度相似且选项一致，应正常命中相似缓存
    valid_hit = find_similar_cached_question(
        "关于甲大于乙且丙大于丁的逻辑关系判断题",
        "single",
        ["A. 甲最大", "B. 乙最大", "C. 丙最大", "D. 丁最大"],
    )
    assert valid_hit is not None
    assert valid_hit["answer"] == "A"


def test_subject_counts_and_pagination_stay_accurate(isolated_env):
    with _connect() as conn:
        math_id = conn.execute("SELECT id FROM subjects WHERE name = '高等数学'").fetchone()["id"]
        english_id = conn.execute("SELECT id FROM subjects WHERE name = '大学英语'").fetchone()["id"]

    created_ids = []
    for i in range(5):
        p = prepare_question(f"测试题目 {i} 关于微积分与极限的计算", "short", None)
        q = save_question(
            title=p["title"],
            normalized_title=p["normalized_title"],
            title_hash=p["title_hash"],
            question_type=p["question_type"],
            options_json=p["options_json"],
            answer=f"答案{i}",
            answer_items_json=answer_items_to_json([f"答案{i}"]),
            analysis="",
            confidence=0.9,
            source="ai",
            provider="OpenAI",
            model="test",
            subject_id=math_id,
        )
        created_ids.append(q["id"])

    # 重复写入同一题（触发 ON CONFLICT DO UPDATE）不应虚增计数
    p0 = prepare_question("测试题目 0 关于微积分与极限的计算", "short", None)
    save_question(
        title=p0["title"],
        normalized_title=p0["normalized_title"],
        title_hash=p0["title_hash"],
        question_type=p0["question_type"],
        options_json=p0["options_json"],
        answer="答案0-更新",
        answer_items_json=answer_items_to_json(["答案0-更新"]),
        analysis="",
        confidence=0.95,
        source="ai",
        provider="OpenAI",
        model="test",
        subject_id=math_id,
    )

    with _connect() as conn:
        assert conn.execute("SELECT question_count FROM subjects WHERE id = ?", (math_id,)).fetchone()[0] == 5

    # 分页检查
    page1 = list_questions(limit=2, offset=0, subject_id=math_id)
    assert page1["total"] == 5
    assert len(page1["items"]) == 2
    assert page1["items"][0]["subject_name"] == "高等数学"

    # 移动 2 题到大学英语，删除 1 题
    moved = batch_update_questions(created_ids[:2], "move_subject", subject_id=english_id)
    assert moved == 2
    assert delete_question(created_ids[2]) is True

    # 编辑 1 题为未分类
    p3 = prepare_question("测试题目 3 关于微积分与极限的计算", "short", None)
    updated = update_question(
        question_id=created_ids[3],
        title=p3["title"],
        normalized_title=p3["normalized_title"],
        title_hash=p3["title_hash"],
        question_type=p3["question_type"],
        options_json=p3["options_json"],
        answer="新答案3",
        answer_items_json=answer_items_to_json(["新答案3"]),
        analysis="",
        verified=True,
        subject_id=None,
    )
    assert updated is not None
    assert updated["subject_id"] is None

    with _connect() as conn:
        assert conn.execute("SELECT question_count FROM subjects WHERE id = ?", (math_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT question_count FROM subjects WHERE id = ?", (english_id,)).fetchone()[0] == 2

    uncategorized = list_questions(subject_id=0)
    assert uncategorized["total"] == 1
