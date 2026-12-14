from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings, update_settings

PROVIDERS_PATH = Path("config/ai_providers.json")


def _mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}{'*' * 12}{api_key[-4:]}"


def _current_provider() -> dict[str, Any]:
    settings = get_settings()
    return {
        "name": "当前配置",
        "wire_api": settings.ai_wire_api,
        "base_url": settings.ai_base_url,
        "api_key": settings.openai_api_key,
        "model": settings.ai_model,
        "reasoning_effort": settings.ai_reasoning_effort,
        "store": settings.ai_store,
        "timeout_seconds": settings.request_timeout_seconds,
    }


def _default_data() -> dict[str, Any]:
    provider = _current_provider()
    provider["name"] = "默认服务商"
    return {"active": provider["name"], "providers": [provider]}


def _read_data() -> dict[str, Any]:
    if not PROVIDERS_PATH.exists():
        data = _default_data()
        _write_data(data)
        return data
    try:
        data = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = _default_data()
    if not isinstance(data, dict):
        data = _default_data()
    data.setdefault("active", "")
    data.setdefault("providers", [])
    if not data["providers"]:
        data = _default_data()
    return data


def _write_data(data: dict[str, Any]) -> None:
    PROVIDERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROVIDERS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _sanitize(provider: dict[str, Any], *, include_key: bool = False) -> dict[str, Any]:
    item = dict(provider)
    api_key = str(item.get("api_key") or "")
    item["has_api_key"] = bool(api_key)
    item["api_key_masked"] = _mask_api_key(api_key)
    if not include_key:
        item.pop("api_key", None)
    return item


def list_ai_providers() -> dict[str, Any]:
    data = _read_data()
    return {
        "active": data.get("active") or "",
        "providers": [_sanitize(provider) for provider in data.get("providers", [])],
        "ollama_preset": {
            "name": "Ollama 本地 qwen3.5:9b",
            "wire_api": "ollama_chat",
            "base_url": "http://localhost:11434/api/chat",
            "api_key": "ollama",
            "model": "qwen3.5:9b",
            "reasoning_effort": "medium",
            "store": False,
            "timeout_seconds": 180,
        },
    }


def get_ai_provider(name: str) -> dict[str, Any] | None:
    data = _read_data()
    provider = next((item for item in data.get("providers", []) if item.get("name") == name), None)
    return dict(provider) if provider else None


def get_failover_providers(base_settings: Settings) -> list[Settings]:
    """返回除当前配置外的可用备用服务商 Settings 列表，按配置顺序排列。"""
    if not PROVIDERS_PATH.exists():
        return []
    try:
        data = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []

    active_name = data.get("active") or ""
    primary_sig = (base_settings.ai_wire_api, base_settings.ai_base_url, base_settings.ai_model)
    backups: list[Settings] = []
    seen_sigs = {primary_sig}

    for item in data.get("providers", []):
        if not isinstance(item, dict):
            continue
        if item.get("name") == active_name:
            continue
        wire_api = str(item.get("wire_api") or "responses").strip()
        base_url = str(item.get("base_url") or "").strip().rstrip("/")
        model = str(item.get("model") or "").strip()
        api_key = str(item.get("api_key") or "").strip()
        if not base_url or not model:
            continue
        if wire_api != "ollama_chat" and not api_key:
            continue
        sig = (wire_api, base_url, model)
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        backups.append(
            Settings(
                openai_api_key=api_key,
                ai_base_url=base_url,
                ai_wire_api=wire_api,
                ai_model=model,
                ai_reasoning_effort=str(item.get("reasoning_effort") or "medium").strip(),
                ai_store=bool(item.get("store", False)),
                ai_enable_failover=base_settings.ai_enable_failover,
                admin_token=base_settings.admin_token,
                database_path=base_settings.database_path,
                request_timeout_seconds=float(item.get("timeout_seconds") or 60),
            )
        )
    return backups


def upsert_ai_provider(provider: dict[str, Any], *, activate: bool = False) -> dict[str, Any]:
    name = str(provider.get("name") or "").strip()
    if not name:
        raise ValueError("服务商名称不能为空")

    data = _read_data()
    providers = data.get("providers", [])
    existing = next((item for item in providers if item.get("name") == name), None)
    current_key = str(existing.get("api_key") or "") if existing else ""
    api_key = str(provider.get("api_key") or "").strip() or current_key
    next_provider = {
        "name": name,
        "wire_api": str(provider.get("wire_api") or "responses").strip(),
        "base_url": str(provider.get("base_url") or "").strip().rstrip("/"),
        "api_key": api_key,
        "model": str(provider.get("model") or "").strip(),
        "reasoning_effort": str(provider.get("reasoning_effort") or "medium").strip(),
        "store": bool(provider.get("store", False)),
        "timeout_seconds": float(provider.get("timeout_seconds") or 60),
    }
    _validate_provider(next_provider)

    if existing:
        existing.update(next_provider)
    else:
        providers.append(next_provider)
    if activate or not data.get("active"):
        data["active"] = name
        _apply_provider(next_provider)

    _write_data(data)
    return _sanitize(next_provider)


def activate_ai_provider(name: str) -> dict[str, Any]:
    data = _read_data()
    provider = next((item for item in data.get("providers", []) if item.get("name") == name), None)
    if not provider:
        raise ValueError("服务商不存在")
    data["active"] = name
    _write_data(data)
    _apply_provider(provider)
    return _sanitize(provider)


def delete_ai_provider(name: str) -> None:
    data = _read_data()
    providers = [item for item in data.get("providers", []) if item.get("name") != name]
    if len(providers) == len(data.get("providers", [])):
        raise ValueError("服务商不存在")
    data["providers"] = providers
    if data.get("active") == name:
        data["active"] = providers[0]["name"] if providers else ""
        if providers:
            _apply_provider(providers[0])
    _write_data(data)


def _validate_provider(provider: dict[str, Any]) -> None:
    if provider["wire_api"] not in {"responses", "chat_completions", "ollama_chat"}:
        raise ValueError("API 类型必须是 responses、chat_completions 或 ollama_chat")
    if provider["reasoning_effort"] not in {"minimal", "low", "medium", "high", "xhigh"}:
        raise ValueError("思考深度不合法")
    if not provider["base_url"]:
        raise ValueError("Base URL 不能为空")
    if not provider["model"]:
        raise ValueError("模型不能为空")


def _apply_provider(provider: dict[str, Any]) -> None:
    updates = {
        "AI_WIRE_API": str(provider["wire_api"]),
        "AI_BASE_URL": str(provider["base_url"]).rstrip("/"),
        "AI_MODEL": str(provider["model"]),
        "AI_REASONING_EFFORT": str(provider["reasoning_effort"]),
        "AI_STORE": "true" if provider.get("store") else "false",
        "AI_REQUEST_TIMEOUT_SECONDS": str(provider.get("timeout_seconds") or 60),
    }
    api_key = str(provider.get("api_key") or "").strip()
    if api_key:
        updates["OPENAI_API_KEY"] = api_key
    update_settings(updates)
