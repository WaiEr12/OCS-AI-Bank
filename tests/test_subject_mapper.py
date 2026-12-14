from app.db.database import _connect, save_question
from app.services.normalizer import answer_items_to_json, prepare_question
from app.services.subject_mapper import (
    auto_create_subject_if_needed,
    classify_by_keywords,
    normalize_subject,
    remap_all_questions,
)


def test_subject_normalization_and_no_single_char_false_positive(isolated_env):
    sid, name = normalize_subject("高等数学", 0.9)
    assert sid is not None and name == "高等数学"

    sid_alias, name_alias = normalize_subject("高数", 0.8)
    assert sid_alias == sid and name_alias == "高等数学"

    # 单字不应模糊误匹配
    sid_short, name_short = normalize_subject("法", 0.5)
    assert sid_short is None and name_short == "未分类"


def test_keyword_fallback_and_batch_remap(isolated_env):
    sid, name = classify_by_keywords("求函数 f(x) 的导数与定积分以及洛必达法则极限", [])
    assert sid is not None and name == "高等数学"

    # 插入两道未分类题目：一道带 AI 识别名但当时未匹配，一道完全没有 AI 识别名（模拟存量题）
    p1 = prepare_question("已知矩阵的秩与特征值特征向量求对角化", "short", None)
    p2 = prepare_question("某道自定义科目题目", "short", None)
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO questions (title, normalized_title, title_hash, question_type, options, answer,
                                   answer_items, analysis, confidence, source, provider, model, verified,
                                   subject_id, ai_detected_subject, subject_confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0)
            """,
            (
                p1["title"],
                p1["normalized_title"],
                p1["title_hash"],
                p1["question_type"],
                p1["options_json"],
                "略",
                answer_items_to_json(["略"]),
                "",
                0.8,
                "ai",
                "OpenAI",
                "test",
                0,
            ),
        )
        conn.execute(
            """
            INSERT INTO questions (title, normalized_title, title_hash, question_type, options, answer,
                                   answer_items, analysis, confidence, source, provider, model, verified,
                                   subject_id, ai_detected_subject, subject_confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '高数上', 0.9)
            """,
            (
                p2["title"],
                p2["normalized_title"],
                p2["title_hash"],
                p2["question_type"],
                p2["options_json"],
                "略",
                answer_items_to_json(["略"]),
                "",
                0.8,
                "ai",
                "OpenAI",
                "test",
                0,
            ),
        )

    result = remap_all_questions(include_keyword_fallback=True)
    assert result["ai_matched"] == 1
    assert result["keyword_matched"] == 1
    assert result["total"] == 2


def test_auto_create_subject_threshold(isolated_env):
    assert auto_create_subject_if_needed("未分类", 0.99) is None
    assert auto_create_subject_if_needed("量子密码学", 0.7) is None
    created_id = auto_create_subject_if_needed("量子密码学", 0.92)
    assert created_id is not None
    # 再次调用应幂等返回相同 ID
    assert auto_create_subject_if_needed("量子密码学", 0.95) == created_id
