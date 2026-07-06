from __future__ import annotations

import hashlib
import json
import re
from typing import Any


QUESTION_TYPE_MAP = {
    "single": "single",
    "单选": "single",
    "单选题": "single",
    "multiple": "multiple",
    "multi": "multiple",
    "多选": "multiple",
    "多选题": "multiple",
    "judgement": "judgement",
    "judge": "judgement",
    "判断": "judgement",
    "判断题": "judgement",
    "blank": "blank",
    "completion": "blank",
    "fill": "blank",
    "填空": "blank",
    "填空题": "blank",
    "short": "short",
    "essay": "short",
    "简答": "short",
    "简答题": "short",
}


def normalize_question_type(question_type: str | None) -> str:
    raw = (question_type or "unknown").strip().lower()
    return QUESTION_TYPE_MAP.get(raw, QUESTION_TYPE_MAP.get((question_type or "").strip(), raw or "unknown"))


def infer_question_type(title: str, question_type: str | None, options: list[str]) -> str:
    normalized = normalize_question_type(question_type)
    if normalized != "unknown":
        return normalized
    if re.search(r"多选|不定项|多项", title):
        return "multiple"
    if re.search(r"判断|正确|错误|对|错", title) and len(options) <= 2:
        return "judgement"
    if options:
        return "single"
    if re.search(r"填空|____|_{2,}|\(\s*\)", title):
        return "blank"
    return "short"


def normalize_title(title: str) -> str:
    text = re.sub(r"\s+", " ", title.strip())
    text = text.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "，": ",", "。": ".", "？": "?", "！": "!", "；": ";", "：": ":"}))
    text = re.sub(r"^[\[(（【]?(单选题|多选题|判断题|填空题|简答题|题目)[\])）】]?[:、\s]*", "", text)
    text = re.sub(r"^\s*(第\s*\d+\s*题|\d+\s*[题、.．)])[:、.．)\s]*", "", text)
    text = re.sub(r"^[、.．:)\s]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_options(options: str | list[str] | None) -> list[str]:
    if options is None:
        return []
    if isinstance(options, list):
        return [str(item).strip() for item in options if str(item).strip()]
    lines = [line.strip() for line in str(options).replace("\r\n", "\n").split("\n")]
    return [_normalize_option(line) for line in lines if line]


def _normalize_option(option: str) -> str:
    text = re.sub(r"\s+", " ", option.strip())
    text = re.sub(r"^([A-Ha-h])[\s.．、:：)]*", lambda m: f"{m.group(1).upper()}. ", text)
    return text.strip()


def options_to_json(options: list[str]) -> str:
    return json.dumps(options, ensure_ascii=False, separators=(",", ":"))


def answer_items_to_json(items: list[str]) -> str:
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


def hash_title(normalized_title: str) -> str:
    return hashlib.sha256(normalized_title.lower().encode("utf-8")).hexdigest()


def prepare_question(title: str, question_type: str | None, options: str | list[str] | None) -> dict[str, Any]:
    normalized_title = normalize_title(title)
    normalized_options = normalize_options(options)
    normalized_type = infer_question_type(normalized_title, question_type, normalized_options)
    return {
        "title": title.strip(),
        "normalized_title": normalized_title,
        "title_hash": hash_title(normalized_title),
        "question_type": normalized_type,
        "options": normalized_options,
        "options_json": options_to_json(normalized_options),
    }
