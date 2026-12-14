from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel

from app.api.auth import is_auth_required, require_admin
from app.config import get_settings, update_settings
from app.db.database import (
    DuplicateQuestionError,
    _UNSET,
    batch_update_questions,
    create_manual_question,
    delete_question,
    export_questions,
    get_question,
    get_stats,
    import_questions,
    list_provider_logs,
    list_questions,
    log_provider_call,
    update_question,
)
from app.services.ai_router import ask_ai
from app.services.formatter import format_answer
from app.services.normalizer import answer_items_to_json, prepare_question
from app.services.provider_config import (
    activate_ai_provider,
    delete_ai_provider,
    get_ai_provider,
    list_ai_providers,
    upsert_ai_provider,
)

router = APIRouter()


class QuestionUpdate(BaseModel):
    title: str
    question_type: str = "unknown"
    options: str | list[str] | None = None
    answer: str
    analysis: str | None = ""
    verified: bool = True
    subject_id: int | None = None


class QuestionCreate(BaseModel):
    title: str
    question_type: str = "unknown"
    options: str | list[str] | None = None
    answer: str
    analysis: str | None = ""
    subject_id: int | None = None


class BatchQuestionAction(BaseModel):
    question_ids: list[int]
    action: Literal["delete", "verify", "unverify", "move_subject"]
    subject_id: int | None = None


class ImportPayload(BaseModel):
    items: list[dict]


class AiConfigUpdate(BaseModel):
    name: str | None = None
    wire_api: str
    base_url: str
    api_key: str | None = None
    model: str
    reasoning_effort: str = "medium"
    store: bool = False
    enable_failover: bool | None = None
    timeout_seconds: float = 60


class ModelListRequest(BaseModel):
    name: str | None = None
    wire_api: str | None = None
    base_url: str
    api_key: str | None = None
    timeout_seconds: float = 30


@router.get("/auth/status")
def auth_status() -> dict:
    return {"auth_required": is_auth_required()}


@router.get("/ai-config")
def ai_config(authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    settings = get_settings()
    return {
        "wire_api": settings.ai_wire_api,
        "base_url": settings.ai_base_url,
        "api_key_masked": settings.masked_api_key,
        "has_api_key": bool(settings.openai_api_key),
        "model": settings.ai_model,
        "reasoning_effort": settings.ai_reasoning_effort,
        "store": settings.ai_store,
        "enable_failover": settings.ai_enable_failover,
        "timeout_seconds": settings.request_timeout_seconds,
        "providers": list_ai_providers(),
    }


@router.put("/ai-config")
def save_ai_config(payload: AiConfigUpdate, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    wire_api = payload.wire_api.strip()
    if wire_api not in {"responses", "chat_completions", "ollama_chat"}:
        raise HTTPException(status_code=400, detail="wire_api must be responses, chat_completions or ollama_chat")
    reasoning_effort = payload.reasoning_effort.strip() or "medium"
    if reasoning_effort not in {"minimal", "low", "medium", "high", "xhigh"}:
        raise HTTPException(status_code=400, detail="reasoning_effort is invalid")

    updates = {
        "AI_WIRE_API": wire_api,
        "AI_BASE_URL": payload.base_url.strip().rstrip("/"),
        "AI_MODEL": payload.model.strip(),
        "AI_REASONING_EFFORT": reasoning_effort,
        "AI_STORE": "true" if payload.store else "false",
        "AI_REQUEST_TIMEOUT_SECONDS": str(payload.timeout_seconds),
    }
    if payload.enable_failover is not None:
        updates["AI_ENABLE_FAILOVER"] = "true" if payload.enable_failover else "false"
    if payload.api_key and payload.api_key.strip():
        updates["OPENAI_API_KEY"] = payload.api_key.strip()

    settings = update_settings(updates)
    if payload.name:
        try:
            upsert_ai_provider(
                {
                    "name": payload.name,
                    "wire_api": wire_api,
                    "base_url": payload.base_url,
                    "api_key": payload.api_key,
                    "model": payload.model,
                    "reasoning_effort": reasoning_effort,
                    "store": payload.store,
                    "timeout_seconds": payload.timeout_seconds,
                },
                activate=True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "wire_api": settings.ai_wire_api,
        "base_url": settings.ai_base_url,
        "api_key_masked": settings.masked_api_key,
        "has_api_key": bool(settings.openai_api_key),
        "model": settings.ai_model,
        "reasoning_effort": settings.ai_reasoning_effort,
        "store": settings.ai_store,
        "enable_failover": settings.ai_enable_failover,
        "timeout_seconds": settings.request_timeout_seconds,
    }


@router.get("/ai-providers")
def ai_providers(authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    return list_ai_providers()


@router.post("/ai-providers")
def save_ai_provider(payload: AiConfigUpdate, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    try:
        item = upsert_ai_provider(payload.model_dump(), activate=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.enable_failover is not None:
        update_settings({"AI_ENABLE_FAILOVER": "true" if payload.enable_failover else "false"})
    return item


@router.post("/ai-providers/{name}/activate")
def activate_provider(name: str, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    try:
        item = activate_ai_provider(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "provider": item}


@router.delete("/ai-providers/{name}")
def delete_provider(name: str, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    try:
        delete_ai_provider(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/ai-config/test")
def test_ai_config(authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    started = time.perf_counter()

    def _record_test_attempt(provider: str, model: str, success: bool, duration_ms: int, error: str) -> None:
        log_provider_call(
            question_title="[连接测试] 1+1 等于多少？",
            question_type="single",
            provider=provider,
            model=model,
            success=success,
            duration_ms=duration_ms,
            error=error,
        )

    try:
        answer = ask_ai(
            title="1+1 等于多少？",
            question_type="single",
            options=["A. 1", "B. 2"],
            allow_failover=False,
            on_attempt=_record_test_attempt,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "elapsed_seconds": round(time.perf_counter() - started, 3)}
    return {
        "ok": True,
        "answer": answer.answer,
        "analysis": answer.analysis,
        "confidence": answer.confidence,
        "provider": answer.provider,
        "model": answer.model,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


@router.post("/ai-config/models")
def ai_models(payload: ModelListRequest, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    settings = get_settings()
    saved_provider = get_ai_provider(payload.name or "") if payload.name else None
    api_key = (payload.api_key or "").strip() or str((saved_provider or {}).get("api_key") or "") or settings.openai_api_key
    try:
        models = _fetch_models(
            wire_api=(payload.wire_api or "").strip(),
            base_url=payload.base_url.strip().rstrip("/"),
            api_key=api_key,
            timeout_seconds=payload.timeout_seconds,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "models": []}
    return {"ok": True, "models": models}


def _fetch_models(wire_api: str, base_url: str, api_key: str, timeout_seconds: float) -> list[str]:
    if not base_url:
        raise RuntimeError("Base URL 不能为空")
    url = _ollama_tags_url(base_url) if wire_api == "ollama_chat" else f"{base_url}/models"
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {api_key or 'ollama'}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"模型列表接口返回 HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"模型列表接口连接失败: {exc}") from exc

    try:
        body: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("模型列表响应不是合法 JSON") from exc

    data = body.get("data")
    if isinstance(data, list):
        models = [str(item.get("id")) for item in data if isinstance(item, dict) and item.get("id")]
        return sorted(set(models))
    models = body.get("models")
    if isinstance(models, list):
        return sorted(set(str(item.get("name") if isinstance(item, dict) else item) for item in models))
    raise RuntimeError("模型列表响应格式不支持")


def _ollama_tags_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/api/chat"):
        return base[: -len("/chat")] + "/tags"
    if base.endswith("/api"):
        return f"{base}/tags"
    return f"{base}/api/tags"


@router.get("/questions")
def questions(
    q: str = "",
    question_type: str = "",
    subject_id: int | None = Query(default=None),
    verified: bool | None = Query(default=None),
    source: str = "",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    authorization: str | None = Header(default=None),
) -> dict:
    require_admin(authorization)
    return list_questions(
        q=q,
        question_type=question_type,
        subject_id=subject_id,
        verified=verified,
        source=source,
        limit=limit,
        offset=offset,
    )


@router.get("/stats")
def stats(authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    return get_stats()


@router.get("/logs")
def logs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    authorization: str | None = Header(default=None),
) -> dict:
    require_admin(authorization)
    return list_provider_logs(limit=limit, offset=offset)


@router.post("/questions")
def create(payload: QuestionCreate, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    if not payload.title.strip() or not payload.answer.strip():
        raise HTTPException(status_code=400, detail="题目和答案不能为空")
    prepared = prepare_question(payload.title, payload.question_type, payload.options)
    answer, answer_items = format_answer(prepared["question_type"], payload.answer)
    return create_manual_question(
        title=prepared["title"],
        normalized_title=prepared["normalized_title"],
        title_hash=prepared["title_hash"],
        question_type=prepared["question_type"],
        options_json=prepared["options_json"],
        answer=answer,
        answer_items_json=answer_items_to_json(answer_items),
        analysis=payload.analysis or "",
        subject_id=payload.subject_id,
    )


@router.post("/questions/batch")
def batch_questions(payload: BatchQuestionAction, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    try:
        affected = batch_update_questions(
            question_ids=payload.question_ids,
            action=payload.action,
            subject_id=payload.subject_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "affected": affected}


@router.get("/questions/{question_id}")
def question(question_id: int, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    item = get_question(question_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Question not found")
    return item


@router.put("/questions/{question_id}")
def update(
    question_id: int,
    payload: QuestionUpdate,
    authorization: str | None = Header(default=None),
) -> dict:
    require_admin(authorization)
    if not payload.title.strip() or not payload.answer.strip():
        raise HTTPException(status_code=400, detail="题目和答案不能为空")
    prepared = prepare_question(payload.title, payload.question_type, payload.options)
    answer, answer_items = format_answer(prepared["question_type"], payload.answer)
    subject_arg = payload.subject_id if "subject_id" in payload.model_fields_set else _UNSET
    try:
        item = update_question(
            question_id=question_id,
            title=prepared["title"],
            normalized_title=prepared["normalized_title"],
            title_hash=prepared["title_hash"],
            question_type=prepared["question_type"],
            options_json=prepared["options_json"],
            answer=answer,
            answer_items_json=answer_items_to_json(answer_items),
            analysis=payload.analysis or "",
            verified=payload.verified,
            subject_id=subject_arg,
        )
    except DuplicateQuestionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if item is None:
        raise HTTPException(status_code=404, detail="Question not found")
    return item


@router.delete("/questions/{question_id}")
def delete(question_id: int, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    deleted = delete_question(question_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Question not found")
    return {"ok": True}


@router.get("/export")
def export(authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    return {"items": export_questions()}


@router.post("/import")
def import_data(payload: ImportPayload, authorization: str | None = Header(default=None)) -> dict:
    require_admin(authorization)
    normalized_items = []
    for item in payload.items:
        prepared = prepare_question(
            str(item.get("title") or ""),
            str(item.get("question_type") or "unknown"),
            item.get("options"),
        )
        answer, answer_items = format_answer(prepared["question_type"], item.get("answer") or "")
        normalized_items.append(
            {
                **item,
                "title": prepared["title"],
                "normalized_title": prepared["normalized_title"],
                "title_hash": prepared["title_hash"],
                "question_type": prepared["question_type"],
                "options": prepared["options"],
                "answer": answer,
                "answer_items": answer_items,
            }
        )
    return {"imported": import_questions(normalized_items)}


@router.get("/export.csv")
def export_csv(authorization: str | None = Header(default=None)) -> Response:
    require_admin(authorization)
    rows = export_questions()
    lines = ["id,title,question_type,subject,answer,analysis,verified,hit_count"]
    for row in rows:
        values = [
            row.get("id"),
            row.get("title"),
            row.get("question_type"),
            row.get("subject_name") or "未分类",
            row.get("answer"),
            row.get("analysis"),
            row.get("verified"),
            row.get("hit_count"),
        ]
        lines.append(",".join(_csv_cell(value) for value in values))
    content = "\ufeff" + "\n".join(lines)
    return Response(content, media_type="text/csv; charset=utf-8")


def _csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    return '"' + text.replace('"', '""') + '"'
