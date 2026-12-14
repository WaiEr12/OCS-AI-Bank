from app.services.formatter import format_answer, parse_ai_json
from app.services.normalizer import infer_question_type, normalize_options, normalize_title


def test_parse_ai_json_variants():
    assert parse_ai_json('{"answer": "A", "confidence": 0.9}')["answer"] == "A"

    fenced = '```json\n{"answer": "B", "analysis": "ok", "confidence": 0.8}\n```'
    assert parse_ai_json(fenced)["answer"] == "B"

    with_prose = '根据题意分析如下：\n{"answer": "C", "analysis": "解析内容", "confidence": 0.95, "subject": "高等数学"}\n希望对你有帮助！'
    parsed = parse_ai_json(with_prose)
    assert parsed["answer"] == "C"
    assert parsed["subject"] == "高等数学"

    fallback = parse_ai_json("直接返回纯文本答案")
    assert fallback["answer"] == "直接返回纯文本答案"
    assert fallback["confidence"] == 0.5


def test_format_answer_all_types():
    assert format_answer("single", "a") == ("A", ["A"])
    assert format_answer("single", "选 B.") == ("B", ["B"])
    assert format_answer("single", "答案：C") == ("C", ["C"])
    assert format_answer("single", "牛顿第一定律") == ("牛顿第一定律", ["牛顿第一定律"])

    assert format_answer("multiple", "ABC") == ("A#B#C", ["A", "B", "C"])
    assert format_answer("multiple", ["b", "A", "B"]) == ("B#A", ["B", "A"])
    assert format_answer("multiple", "A、C，D") == ("A#C#D", ["A", "C", "D"])

    assert format_answer("judgement", True) == ("正确", ["正确"])
    assert format_answer("judgement", False) == ("错误", ["错误"])
    assert format_answer("judgement", "√") == ("正确", ["正确"])
    assert format_answer("judgement", "×") == ("错误", ["错误"])


def test_normalizer_helpers():
    assert normalize_title("【单选题】第1题： 什么是极限？") == "什么是极限?"
    assert normalize_options("a、选项一\nb. 选项二") == ["A. 选项一", "B. 选项二"]
    assert infer_question_type("下列哪些说法正确(多选)", "unknown", ["A. 1", "B. 2"]) == "multiple"
    assert infer_question_type("某题干____", "unknown", []) == "blank"
