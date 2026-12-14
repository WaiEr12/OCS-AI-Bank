import json
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.services.answer_service import answer_question

router = APIRouter()


class OcsSearchRequest(BaseModel):
    title: str = ""
    type: str = "unknown"
    options: str | list[str] | None = None


@router.api_route("/search", methods=["POST", "GET"])
async def search(request: Request) -> dict:
    payload = await _read_ocs_payload(request)
    if not payload.title.strip():
        return {"code": 0, "msg": "题目为空"}

    result = answer_question(
        title=payload.title,
        question_type=payload.type,
        options=payload.options,
    )
    if not result.ok:
        return {"code": 0, "msg": result.error or "未能获取答案"}

    return {
        "code": 1,
        "question": result.question,
        "answer": result.answer,
        "analysis": result.analysis,
        "confidence": result.confidence,
        "source": result.source,
    }


async def _read_ocs_payload(request: Request) -> OcsSearchRequest:
    data: dict[str, Any] = {}

    content_type = request.headers.get("content-type", "")
    raw_body = await request.body()

    if raw_body:
        raw_text = raw_body.decode("utf-8", errors="ignore").strip()
        if "application/json" in content_type:
            data = _json_to_dict(raw_text)
        elif "application/x-www-form-urlencoded" in content_type:
            data = _form_to_dict(raw_text)
        elif "multipart/form-data" in content_type:
            try:
                form = await request.form()
                data = dict(form)
            except Exception:
                data = {}
        else:
            data = _json_to_dict(raw_text)
            if not data:
                data = {"title": raw_text}

    if not data:
        data = dict(request.query_params)

    return OcsSearchRequest(
        title=str(_first_present(data, "title", "question", "q", "subject") or ""),
        type=str(_first_present(data, "type", "question_type", "questionType") or "unknown"),
        options=_first_present(data, "options", "option", "choices", "answers"),
    )


def _json_to_dict(raw_text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return {}
    if isinstance(parsed, dict):
        return parsed
    return {}


def _form_to_dict(raw_text: str) -> dict[str, str]:
    parsed = parse_qs(raw_text, keep_blank_values=True)
    return {key: values[-1] if values else "" for key, values in parsed.items()}


def _first_present(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None
