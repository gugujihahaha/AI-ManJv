"""Minimal DeepSeek chat client used by the experiment 7 prototype."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from app.config import settings
from app.exp7 import config


class ModelCallError(RuntimeError):
    def __init__(self, message: str, error_type: str = "MODEL_ERROR") -> None:
        super().__init__(message)
        self.error_type = error_type


class ChatClient:
    def __init__(self, model: str | None = None, api_key: str | None = None,
                 base_url: str | None = None) -> None:
        self.model = model or config.MODEL
        self.api_key = api_key if api_key is not None else settings.deepseek_api_key
        self.base_url = (base_url or config.BASE_URL).rstrip("/")

    def chat(self, messages: list[dict], *, temperature: float, max_tokens: int,
             timeout: float, response_format: dict | None = None) -> dict:
        if not self.api_key:
            raise ModelCallError("未配置 DEEPSEEK_API_KEY，无法调用模型", "MODEL_CONFIG")
        body: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            body["response_format"] = response_format
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ModelCallError(f"接口返回错误（{exc.code}）：{detail}", "MODEL_HTTP") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ModelCallError(f"连接失败或超时：{exc}", "MODEL_TIMEOUT") from exc
        except json.JSONDecodeError as exc:
            raise ModelCallError("接口返回的不是 JSON", "MODEL_STRUCTURE") from exc

        try:
            choice = data["choices"][0]
            message = choice["message"]
            content = message["content"]
            if not isinstance(content, str) or not content.strip():
                raise ModelCallError("模型返回的 content 为空", "MODEL_STRUCTURE")
            usage = data.get("usage") or {}
            return {
                "content": content,
                "model": data.get("model", self.model),
                "finish_reason": choice.get("finish_reason", ""),
                "usage": {
                    "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
                    "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
                    "total_tokens": int(usage.get("total_tokens", 0) or 0),
                },
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
            }
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelCallError("接口返回结构异常", "MODEL_STRUCTURE") from exc
