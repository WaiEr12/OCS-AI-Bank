from __future__ import annotations

import json
import re
from typing import Any


def parse_ai_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    # 尝试从带前后说明文字的响应中提取 JSON 对象
    decoder = json.JSONDecoder()
    idx = 0
    while True:
        start = cleaned.find("{", idx)
        if start == -1:
            break
        try:
            obj, _ = decoder.raw_decode(cleaned, start)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        idx = start + 1

    return {"answer": cleaned, "analysis": "", "confidence": 0.5}


def _extract_choice_letter(text: str) -> str | None:
    stripped = text.strip()
    if re.fullmatch(r"[A-Ha-h]", stripped):
        return stripped.upper()
    match = re.fullmatch(r"(?:答案[:：]?\s*|选\s*)?([A-Ha-h])[\.．、:：\)\s]*", stripped)
    if match:
        return match.group(1).upper()
    return None


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def format_answer(question_type: str, raw_answer: str | list[str] | bool | int | float | None) -> tuple[str, list[str]]:
    if raw_answer is None:
        return "", []

    if question_type == "judgement" and isinstance(raw_answer, bool):
        label = "正确" if raw_answer else "错误"
        return label, [label]

    if isinstance(raw_answer, list):
        items = [str(item).strip() for item in raw_answer if str(item).strip()]
    else:
        text = str(raw_answer).strip()
        if question_type == "multiple":
            if re.fullmatch(r"[A-Ha-h]{2,8}", text):
                items = list(text.upper())
            else:
                items = re.split(r"[#,\s，、;；]+", text)
        else:
            items = [text] if text else []
        items = [item.strip() for item in items if item.strip()]

    if question_type == "multiple":
        normalized: list[str] = []
        for item in items:
            if re.fullmatch(r"[A-Ha-h]{2,8}", item):
                normalized.extend(list(item.upper()))
            else:
                letter = _extract_choice_letter(item)
                normalized.append(letter if letter else item)
        normalized = _dedupe_preserve_order(normalized)
        return "#".join(normalized), normalized

    if question_type == "single" and items:
        letter = _extract_choice_letter(items[0])
        item = letter if letter else items[0]
        return item, [item]

    if question_type == "judgement" and items:
        text = items[0].lower()
        if text in {"true", "t", "yes", "y", "1", "正确", "对", "是", "√"}:
            return "正确", ["正确"]
        if text in {"false", "f", "no", "n", "0", "错误", "错", "否", "×"}:
            return "错误", ["错误"]

    return (items[0] if items else ""), items
