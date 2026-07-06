from __future__ import annotations

import json
import re
from typing import Any


def parse_ai_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return {"answer": cleaned, "analysis": "", "confidence": 0.5}


def format_answer(question_type: str, raw_answer: str | list[str]) -> tuple[str, list[str]]:
    if isinstance(raw_answer, list):
        items = [str(item).strip() for item in raw_answer if str(item).strip()]
    else:
        text = str(raw_answer).strip()
        if question_type == "multiple":
            items = re.split(r"[#,\s，、]+", text)
        else:
            items = [text]
        items = [item.strip() for item in items if item.strip()]

    if question_type == "multiple":
        normalized = [item.upper() if re.fullmatch(r"[a-zA-Z]", item) else item for item in items]
        return "#".join(normalized), normalized

    if question_type == "single" and items:
        item = items[0].upper() if re.fullmatch(r"[a-zA-Z]", items[0]) else items[0]
        return item, [item]

    if question_type == "judgement" and items:
        text = items[0].lower()
        if text in {"true", "t", "yes", "y", "正确", "对", "是"}:
            return "正确", ["正确"]
        if text in {"false", "f", "no", "n", "错误", "错", "否"}:
            return "错误", ["错误"]

    return (items[0] if items else ""), items
