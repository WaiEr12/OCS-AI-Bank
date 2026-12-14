from __future__ import annotations

import time
from typing import Callable

from app.config import Settings, get_settings
from app.services.formatter import format_answer, parse_ai_json
from app.services.models import AiAnswer
from app.services.provider_config import get_failover_providers
from app.services.providers.chat_completions import ChatCompletionsProvider
from app.services.providers.ollama_chat import OllamaChatProvider
from app.services.providers.responses import ResponsesProvider
from app.services.subject_mapper import list_subject_names


def build_prompt(
    title: str,
    question_type: str,
    options: list[str],
    *,
    known_subjects: list[str] | None = None,
) -> str:
    options_block = "\n".join(options) if options else "无"
    subjects = known_subjects if known_subjects is not None else list_subject_names()
    subject_hint = (
        f"优先从以下标准科目中选择：{'、'.join(subjects[:40])}；若均不符合再填写最准确的学科名。"
        if subjects
        else '例如"高等数学"、"大学英语"、"计算机基础"、"思想道德与法治"等。'
    )
    return f"""
请回答下面的网课题目，并识别题目所属的学科科目。

要求：
1. 只返回 JSON，不要附加任何解释或 Markdown 代码块。
2. JSON 字段必须包含 answer、analysis、confidence、subject、subject_confidence。
3. 单选题 answer 返回一个选项字母，例如 "A"。
4. 多选题 answer 返回数组，例如 ["A", "C"]。
5. 判断题 answer 返回 "正确" 或 "错误"。
6. 填空题和简答题 answer 返回答案文本。
7. confidence 是答案的置信度，范围 0 到 1。
8. subject 是题目所属的学科科目，{subject_hint}
9. subject_confidence 是科目识别的置信度，范围 0 到 1。

题型：{question_type}
题目：{title}
选项：
{options_block}
""".strip()


def _ask_single_provider(
    settings: Settings,
    title: str,
    question_type: str,
    options: list[str],
    prompt: str,
) -> AiAnswer:
    provider = _build_provider(settings)
    text = provider.ask(prompt)
    data = parse_ai_json(text)
    answer, answer_items = format_answer(question_type, data.get("answer", ""))
    confidence = _parse_float(data.get("confidence", 0.5), 0.5)

    ai_detected_subject = str(data.get("subject", "") or "").strip()
    subject_confidence = _parse_float(data.get("subject_confidence", 0.5), 0.5)

    return AiAnswer(
        answer=answer,
        answer_items=answer_items,
        analysis=str(data.get("analysis", "") or ""),
        confidence=max(0.0, min(1.0, confidence)),
        provider=provider.name,
        model=settings.ai_model,
        ai_detected_subject=ai_detected_subject,
        subject_confidence=max(0.0, min(1.0, subject_confidence)),
    )


def ask_ai(
    title: str,
    question_type: str,
    options: list[str],
    *,
    allow_failover: bool = False,
    on_attempt: Callable[[str, str, bool, int, str], None] | None = None,
) -> AiAnswer:
    primary = get_settings()
    prompt = build_prompt(title, question_type, options)

    candidates: list[Settings] = [primary]
    if allow_failover and primary.ai_enable_failover:
        candidates.extend(get_failover_providers(primary))

    errors: list[str] = []
    for candidate in candidates:
        provider_label = _build_provider(candidate).name
        started = time.perf_counter()
        try:
            answer = _ask_single_provider(candidate, title, question_type, options, prompt)
            duration_ms = int((time.perf_counter() - started) * 1000)
            if on_attempt:
                on_attempt(answer.provider, answer.model, True, duration_ms, "")
            return answer
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            error_msg = str(exc)
            errors.append(f"[{provider_label}/{candidate.ai_model}] {error_msg}")
            if on_attempt:
                on_attempt(provider_label, candidate.ai_model, False, duration_ms, error_msg)

    raise RuntimeError("；".join(errors) if len(errors) > 1 else (errors[0] if errors else "AI 调用失败"))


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
