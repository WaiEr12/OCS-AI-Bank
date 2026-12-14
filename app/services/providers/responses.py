from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.config import Settings


class ResponsesProvider:
    name = "OpenAI"

    def __init__(self, settings: Settings):
        self.settings = settings

    def ask(self, prompt: str) -> str:
        settings = self.settings
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY 未配置")

        payload: dict[str, Any] = {
            "model": settings.ai_model,
            "store": settings.ai_store,
            "reasoning": {"effort": settings.ai_reasoning_effort},
            "input": [
                {
                    "role": "system",
                    "content": "你是一个网课题库答题助手。必须只返回 JSON，不要输出 Markdown。",
                },
                {"role": "user", "content": prompt},
            ],
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{settings.ai_base_url}/responses",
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

        return self._extract_text(body)

    def _extract_text(self, data: dict[str, Any]) -> str:
        if data.get("output_text"):
            return str(data["output_text"])

        parts: list[str] = []
        for item in data.get("output", []):
            for content in item.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    parts.append(str(content["text"]))
        if parts:
            return "\n".join(parts)
        raise RuntimeError("AI 响应中没有可解析文本")
