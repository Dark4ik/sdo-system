"""Клиент для локальной или удалённой OpenAI-compatible LLM (например, Qwen)."""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import json


class ModelClientError(RuntimeError):
    pass


class ModelNotConfiguredError(ModelClientError):
    pass


class OpenAICompatibleModelClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        self.base_url = (base_url or os.getenv("MODEL_API_URL", "")).strip().rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("MODEL_API_KEY", "")
        self.model = model or os.getenv("MODEL_NAME", "")
        self.timeout = int(timeout or os.getenv("MODEL_TIMEOUT", "90"))

    def _endpoint(self) -> str:
        if not self.base_url:
            raise ModelNotConfiguredError("Не задан MODEL_API_URL в .env")
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def chat_completion(
        self,
        messages: Sequence[Dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1800,
    ) -> Dict[str, Any]:
        endpoint = self._endpoint()
        if not self.model:
            raise ModelNotConfiguredError("Не задан MODEL_NAME в .env")

        payload = {
            "model": self.model,
            "messages": list(messages),
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
                body = json.loads(raw_body)
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:1500]
            raise ModelClientError("Ошибка HTTP модели ({}): {}".format(error.code, detail)) from error
        except (URLError, TimeoutError, OSError) as error:
            raise ModelClientError("Не удалось связаться с API модели: {}".format(error)) from error
        except json.JSONDecodeError as error:
            raise ModelClientError("API модели вернул некорректный JSON") from error

        try:
            answer = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ModelClientError("В ответе API модели отсутствует choices[0].message.content") from error
        if isinstance(answer, list):
            # Некоторые мультимодальные OpenAI-compatible API возвращают content как массив блоков.
            answer = "\n".join(
                str(part.get("text", "")) for part in answer if isinstance(part, dict)
            ).strip()
        answer = str(answer or "").strip()
        if not answer:
            raise ModelClientError("Модель вернула пустой ответ")

        return {
            "answer": answer,
            "model": body.get("model", self.model),
            "usage": body.get("usage", {}),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "raw_id": body.get("id"),
        }

    def generate_answer(
        self,
        question: str,
        context: str,
        *,
        system_prompt: Optional[str] = None,
        history: Optional[Sequence[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        system = system_prompt or (
            "Ты — помощник по системе дистанционного обучения СДО. "
            "Отвечай на русском языке только на основании предоставленного контекста. "
            "Не выдумывай факты; при нехватке данных прямо скажи об этом."
        )
        messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
        if history:
            for item in history[-8:]:
                role = item.get("role")
                content = str(item.get("content", ""))
                if role in {"user", "assistant"} and content:
                    messages.append({"role": role, "content": content[:3000]})
        messages.append({
            "role": "user",
            "content": "Вопрос:\n{}\n\nКонтекст документов:\n{}".format(question, context),
        })
        return self.chat_completion(messages)


# Для старого кода инициализировать клиента можно через get_model_client().
def get_model_client() -> OpenAICompatibleModelClient:
    return OpenAICompatibleModelClient()
