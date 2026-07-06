from __future__ import annotations

from app.config import Settings, get_settings
from app.services.formatter import format_answer, parse_ai_json
from app.services.models import AiAnswer
from app.services.providers.chat_completions import ChatCompletionsProvider
from app.services.providers.ollama_chat import OllamaChatProvider
from app.services.providers.responses import ResponsesProvider


def build_prompt(title: str, question_type: str, options: list[str]) -> str:
    options_block = "\n".join(options) if options else "无"
    return f"""
请回答下面的网课题目，并识别题目所属的学科科目。

要求：
1. 只返回 JSON。
2. JSON 字段必须包含 answer、analysis、confidence、subject、subject_confidence。
3. 单选题 answer 返回一个选项字母，例如 "A"。
4. 多选题 answer 返回数组，例如 ["A", "C"]。
5. 判断题 answer 返回 "正确" 或 "错误"。
6. 填空题和简答题 answer 返回答案文本。
7. confidence 是答案的置信度，范围 0 到 1。
8. subject 是题目所属的学科科目，如"高等数学"、"大学英语"、"计算机基础"、"思想道德与法治"等。
9. subject_confidence 是科目识别的置信度，范围 0 到 1。

题型：{question_type}
题目：{title}
选项：
{options_block}
""".strip()


def ask_ai(title: str, question_type: str, options: list[str]) -> AiAnswer:
    settings = get_settings()
    provider = _build_provider(settings)
    text = provider.ask(build_prompt(title, question_type, options))
    data = parse_ai_json(text)
    answer, answer_items = format_answer(question_type, data.get("answer", ""))
    confidence = _parse_float(data.get("confidence", 0.5), 0.5)

    # 解析科目信息
    ai_detected_subject = str(data.get("subject", "")).strip()
    subject_confidence = _parse_float(data.get("subject_confidence", 0.5), 0.5)

    return AiAnswer(
        answer=answer,
        answer_items=answer_items,
        analysis=str(data.get("analysis", "")),
        confidence=max(0, min(1, confidence)),
        provider=provider.name,
        model=settings.ai_model,
        ai_detected_subject=ai_detected_subject,
        subject_confidence=max(0, min(1, subject_confidence)),
    )


def _parse_float(value, default: float) -> float:
    """安全地解析浮点数"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _build_provider(settings: Settings) -> ChatCompletionsProvider | ResponsesProvider | OllamaChatProvider:
    if settings.ai_wire_api == "ollama_chat":
        return OllamaChatProvider(settings)
    if settings.ai_wire_api == "chat_completions":
        return ChatCompletionsProvider(settings)
    return ResponsesProvider(settings)
