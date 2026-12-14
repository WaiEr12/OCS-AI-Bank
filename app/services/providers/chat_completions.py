from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.config import Settings


class ChatCompletionsProvider:
    name = "OpenAI Chat"

    def __init__(self, settings: Settings):
        self.settings = settings

    def ask(self, prompt: str) -> str:
        settings = self.settings
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY 未配置")

        payload: dict[str, Any] = {
            "model": settings.ai_model,
            "messages": [
                {
                    "role": "system",
                    "content": "你是一个网课题库答题助手。必须只返回 JSON，不要输出 Markdown。",
                },
                {"role": "user", "content": prompt},
            ],
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{settings.ai_base_url}/chat/completions",
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=settings.request_timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"AI 接口返回 HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"AI 接口连接失败: {exc}") from exc

        try:
            body = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"AI 接口返回非 JSON 响应: {raw[:200]}") from exc

        choices = body.get("choices") or []
        if choices:
            content = choices[0].get("message", {}).get("content")
            if content:
                return str(content)
        raise RuntimeError("AI 响应中没有可解析文本")
