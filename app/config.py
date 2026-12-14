from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

ENV_PATH = Path(".env")
_CONFIG_LOCK = RLock()


def _read_env_file(path: Path | None = None) -> dict[str, str]:
    target = path if path is not None else ENV_PATH
    values: dict[str, str] = {}
    if not target.exists():
        return values

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _load_env_file(path: Path | None = None, *, override: bool = False) -> None:
    for key, value in _read_env_file(path).items():
        if override:
            os.environ[key] = value
        else:
            os.environ.setdefault(key, value)


def _bool_value(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _float_value(value: str, default: float) -> float:
    try:
        parsed = float(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    ai_base_url: str
    ai_wire_api: str
    ai_model: str
    ai_reasoning_effort: str
    ai_store: bool
    ai_enable_failover: bool
    admin_token: str
    database_path: str
    request_timeout_seconds: float

    @property
    def masked_api_key(self) -> str:
        if not self.openai_api_key:
            return ""
        if len(self.openai_api_key) <= 8:
            return "*" * len(self.openai_api_key)
        return f"{self.openai_api_key[:4]}{'*' * 12}{self.openai_api_key[-4:]}"


def _get_value(file_values: dict[str, str], name: str, default: str = "") -> str:
    return file_values.get(name, os.getenv(name, default))


def _settings_from_env() -> Settings:
    file_values = _read_env_file()
    return Settings(
        openai_api_key=_get_value(file_values, "OPENAI_API_KEY", ""),
        ai_base_url=_get_value(file_values, "AI_BASE_URL", "https://bmai.kun8.vip/v1").rstrip("/"),
        ai_wire_api=_get_value(file_values, "AI_WIRE_API", "responses"),
        ai_model=_get_value(file_values, "AI_MODEL", "gpt-5.5"),
        ai_reasoning_effort=_get_value(file_values, "AI_REASONING_EFFORT", "xhigh"),
        ai_store=_bool_value(_get_value(file_values, "AI_STORE", "false")),
        ai_enable_failover=_bool_value(_get_value(file_values, "AI_ENABLE_FAILOVER", "false")),
        admin_token=_get_value(file_values, "ADMIN_TOKEN", "change-me"),
        database_path=_get_value(file_values, "DATABASE_PATH", "data/ocs_ai_bank.sqlite3"),
        request_timeout_seconds=_float_value(_get_value(file_values, "AI_REQUEST_TIMEOUT_SECONDS", "60"), 60.0),
    )


def _write_env_updates(updates: dict[str, str]) -> None:
    existing_lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    seen: set[str] = set()
    next_lines: list[str] = []

    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            next_lines.append(raw_line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in updates:
            next_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            next_lines.append(raw_line)

    for key, value in updates.items():
        if key not in seen:
            next_lines.append(f"{key}={value}")

    ENV_PATH.write_text("\n".join(next_lines) + "\n", encoding="utf-8")


_load_env_file()
_settings = _settings_from_env()
settings = _settings


def get_settings() -> Settings:
    with _CONFIG_LOCK:
        return _settings


def reload_settings() -> Settings:
    global _settings, settings
    with _CONFIG_LOCK:
        _load_env_file(override=True)
        _settings = _settings_from_env()
        settings = _settings
        return _settings


def update_settings(updates: dict[str, str]) -> Settings:
    normalized = {key: str(value) for key, value in updates.items() if value is not None}
    with _CONFIG_LOCK:
        _write_env_updates(normalized)
        for key, value in normalized.items():
            os.environ[key] = value
        return reload_settings()
