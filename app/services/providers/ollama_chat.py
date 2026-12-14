from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.config import Settings


class OllamaChatProvider:
    name = "Ollama Chat"

    def __init__(self, settings: Settings):
        self.settings = settings

    def ask(self, prompt: str) -> str:
        settings = self.settings
        payload: dict[str, Any] = {
            "model": settings.ai_model,
            "stream": False,
            "messages": [
                {
                    "role": "system",
                    "content": "你是一个网课题库答题助手。必须只返回 JSON，不要输出 Markdown。",
                },
                {"role": "user", "content": prompt},
            ],
            "options": {
                "temperature": 0.1,
                "num_predict": 512,
            },
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            _ollama_chat_url(settings.ai_base_url),
            data=data,
            method="POST",
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(request, timeout=settings.request_timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Ollama 返回 HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Ollama 连接失败: {exc}") from exc

        try:
            body = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Ollama 返回非 JSON 响应: {raw[:200]}") from exc

        content = body.get("message", {}).get("content")
        if content:
            return str(content)
        raise RuntimeError("Ollama 响应中没有可解析文本")


def _ollama_chat_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/api/chat"):
        return base
    if base.endswith("/api"):
        return f"{base}/chat"
    return f"{base}/api/chat"
