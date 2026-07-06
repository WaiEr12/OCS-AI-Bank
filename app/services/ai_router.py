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
请回答下面的网课题目。

要求：
1. 只返回 JSON。
2. JSON 字段必须包含 answer、analysis、confidence。
3. 单选题 answer 返回一个选项字母，例如 "A"。
4. 多选题 answer 返回数组，例如 ["A", "C"]。
5. 判断题 answer 返回 "正确" 或 "错误"。
6. 填空题和简答题 answer 返回答案文本。
7. confidence 是 0 到 1 的数字。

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
    confidence = data.get("confidence", 0.5)
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.5

    return AiAnswer(
        answer=answer,
        answer_items=answer_items,
        analysis=str(data.get("analysis", "")),
        confidence=max(0, min(1, confidence)),
        provider=provider.name,
        model=settings.ai_model,
    )


def _build_provider(settings: Settings) -> ChatCompletionsProvider | ResponsesProvider | OllamaChatProvider:
    if settings.ai_wire_api == "ollama_chat":
        return OllamaChatProvider(settings)
    if settings.ai_wire_api == "chat_completions":
        return ChatCompletionsProvider(settings)
    return ResponsesProvider(settings)
