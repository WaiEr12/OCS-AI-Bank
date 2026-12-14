from __future__ import annotations

from app.db.database import (
    find_cached_question,
    find_similar_cached_question,
    log_provider_call,
    save_question,
)
from app.services.ai_router import ask_ai
from app.services.models import AnswerResult
from app.services.normalizer import answer_items_to_json, prepare_question


def answer_question(title: str, question_type: str, options: str | list[str] | None) -> AnswerResult:
    prepared = prepare_question(title, question_type, options)
    cached = find_cached_question(
        title_hash=prepared["title_hash"],
        question_type=prepared["question_type"],
        options_json=prepared["options_json"],
    )
    if cached:
        return AnswerResult(
            ok=True,
            question=cached["title"],
            answer=cached["answer"],
            analysis=cached.get("analysis") or "",
            confidence=float(cached.get("confidence") or 0),
            source="manual" if cached.get("verified") else "cache",
        )

    similar = find_similar_cached_question(
        normalized_title=prepared["normalized_title"],
        question_type=prepared["question_type"],
        options=prepared["options"],
    )
    if similar:
        return AnswerResult(
            ok=True,
            question=similar["title"],
            answer=similar["answer"],
            analysis=similar.get("analysis") or "",
            confidence=float(similar.get("confidence") or 0),
            source="similar_manual" if similar.get("verified") else "similar_cache",
        )

    def _record_attempt(provider: str, model: str, success: bool, duration_ms: int, error: str) -> None:
        log_provider_call(
            question_title=prepared["normalized_title"],
            question_type=prepared["question_type"],
            provider=provider,
            model=model,
            success=success,
            duration_ms=duration_ms,
            error=error,
        )

    try:
        ai_answer = ask_ai(
            title=prepared["normalized_title"],
            question_type=prepared["question_type"],
            options=prepared["options"],
            allow_failover=True,
            on_attempt=_record_attempt,
        )
    except Exception as exc:
        return AnswerResult(ok=False, error=str(exc))

    saved = save_question(
        title=prepared["title"],
        normalized_title=prepared["normalized_title"],
        title_hash=prepared["title_hash"],
        question_type=prepared["question_type"],
        options_json=prepared["options_json"],
        answer=ai_answer.answer,
        answer_items_json=answer_items_to_json(ai_answer.answer_items),
        analysis=ai_answer.analysis,
        confidence=ai_answer.confidence,
        source="ai",
        provider=ai_answer.provider,
        model=ai_answer.model,
        ai_detected_subject=ai_answer.ai_detected_subject,
        subject_confidence=ai_answer.subject_confidence,
    )
    return AnswerResult(
        ok=True,
        question=saved["title"],
        answer=saved["answer"],
        analysis=saved.get("analysis") or "",
        confidence=float(saved.get("confidence") or 0),
        source="ai",
    )
