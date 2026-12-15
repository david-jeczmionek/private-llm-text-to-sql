"""Minimal client for an OpenAI-compatible chat endpoint.

Works with llama.cpp's llama-server, Ollama and vLLM. The model runs on your own machine or
server: no question, schema or result leaves it.
"""

import os
import time

import httpx

LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8081")
MODEL = os.environ.get("MODEL", "llama-3.2-3b-instruct")


class LLMClient:
    """Client for an OpenAI-compatible chat endpoint (llama-server)."""

    def __init__(self, url: str = LLM_URL, model: str = MODEL, timeout_s: float = 300.0):
        self.url = url.rstrip("/")
        self.model = model
        self._http = httpx.Client(timeout=timeout_s)

    def complete(
        self, messages: list[dict], max_tokens: int = 320, temperature: float = 0.0
    ) -> dict:
        """Returns {"text", "prompt_tokens", "completion_tokens", "seconds"}."""
        started = time.monotonic()
        r = self._http.post(
            f"{self.url}/v1/chat/completions",
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "seed": 0,
                # llama.cpp keeps the shared prefix (system prompt + schema) cached.
                "cache_prompt": True,
            },
        )
        r.raise_for_status()
        body = r.json()
        usage = body.get("usage", {})
        return {
            "text": body["choices"][0]["message"]["content"] or "",
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "seconds": round(time.monotonic() - started, 2),
        }

    def wait_ready(self, timeout_s: float = 300.0) -> None:
        """Blocks until the server has loaded the model."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                if self._http.get(f"{self.url}/health", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
        raise TimeoutError(f"LLM server at {self.url} not ready after {timeout_s:.0f} s")

    def close(self) -> None:
        """Release the HTTP connection pool."""
        self._http.close()
