"""
Provider-agnostic async LLM client.

Select the backend with the ``LLM_PROVIDER`` environment variable:

* ``groq``        – Groq Cloud (OpenAI-compatible), needs ``GROQ_API_KEY``
* ``openrouter``  – OpenRouter (OpenAI-compatible), needs ``OPENROUTER_API_KEY``
* ``ollama``      – local Ollama server (default when no key is configured)
* ``offline``     – never calls a model; callers use their canned fallbacks

If ``LLM_PROVIDER`` is unset, the first provider with an API key wins
(groq, then openrouter), otherwise Ollama is used.

Every call records latency and token usage in :data:`USAGE` so the
benchmark script can report computational cost.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field

import httpx

from services.ollama_client import OllamaClient, OllamaConnectionError

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

PROVIDERS: dict[str, dict[str, str]] = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "default_model": "llama-3.1-8b-instant",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
    },
}


class LLMUnavailableError(RuntimeError):
    """Raised when the configured provider cannot produce a reply."""


@dataclass
class UsageStats:
    """Cumulative counters for latency/token reporting."""

    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_latency_ms: float = 0.0
    per_call: list[dict] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def reset(self) -> None:
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_latency_ms = 0.0
        self.per_call.clear()

    def snapshot(self) -> dict:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


USAGE = UsageStats()


def resolve_provider() -> str:
    explicit = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit:
        return explicit
    for name, cfg in PROVIDERS.items():
        if os.getenv(cfg["key_env"]):
            return name
    return "ollama"


class LLMClient:
    """Uniform ``generate``/``chat`` interface over Groq, OpenRouter or Ollama."""

    def __init__(self, provider: str | None = None, model: str | None = None) -> None:
        self.provider = (provider or resolve_provider()).lower()
        self._ollama: OllamaClient | None = None
        self._http: httpx.AsyncClient | None = None

        if self.provider in PROVIDERS:
            cfg = PROVIDERS[self.provider]
            self.base_url = os.getenv(f"{self.provider.upper()}_BASE_URL", cfg["base_url"]).rstrip("/")
            self.api_key = os.getenv(cfg["key_env"], "")
            self.model = model or os.getenv("LLM_MODEL") or cfg["default_model"]
        elif self.provider == "ollama":
            self.model = model or os.getenv("OLLAMA_MODEL") or "qwen2.5-coder:1.5b"
            self._ollama = OllamaClient(
                base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                model=self.model,
            )
        elif self.provider == "offline":
            self.model = "offline"
        else:
            raise ValueError(
                f"Unknown LLM_PROVIDER '{self.provider}'. Use groq, openrouter, ollama or offline."
            )
        logger.info("[LLM] provider=%s model=%s", self.provider, self.model)

    def describe(self) -> str:
        return f"{self.provider}:{self.model}"

    def _client(self) -> httpx.AsyncClient:
        # One pooled client so parallel agent calls share connections.
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)
        return self._http

    async def chat(
        self,
        messages: list[dict],
        *,
        options: dict | None = None,
        usage_sink: list | None = None,
    ) -> str:
        opts = dict(options or {})
        max_tokens = int(opts.pop("max_tokens", opts.pop("num_predict", 350)))
        temperature = float(opts.pop("temperature", 0.7))
        start = time.perf_counter()
        waited_s = 0.0  # time spent sleeping on 429s; excluded from the reported latency
        request_id = ""  # provider response id, kept as evidence of the call
        started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        if self.provider == "offline":
            raise LLMUnavailableError("LLM_PROVIDER=offline")

        if self._ollama is not None:
            try:
                text = await self._ollama.chat(
                    messages, options={"max_tokens": max_tokens, "temperature": temperature}
                )
            except (OllamaConnectionError, httpx.HTTPError) as exc:
                raise LLMUnavailableError(str(exc)) from exc
            # Ollama /api/generate does not return usage here; estimate (~4 chars/token).
            prompt_tokens = sum(len(m.get("content", "")) for m in messages) // 4
            completion_tokens = len(text) // 4
        else:
            if not self.api_key:
                raise LLMUnavailableError(
                    f"{PROVIDERS[self.provider]['key_env']} is not set for provider {self.provider}"
                )
            headers = {"Authorization": f"Bearer {self.api_key}"}
            if self.provider == "openrouter":
                headers["X-Title"] = "Atlas DSA Tutor"
            payload = {
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            if "gpt-oss" in self.model:
                # Reasoning tokens count against max_tokens; keep them short.
                payload["reasoning_effort"] = "low"
            try:
                for attempt in range(4):
                    resp = await self._client().post(
                        f"{self.base_url}/chat/completions", json=payload, headers=headers
                    )
                    if resp.status_code != 429 or attempt == 3:
                        break
                    # Free tiers rate-limit bursts; honour Retry-After then retry.
                    try:
                        wait = float(resp.headers.get("retry-after", 2 * (attempt + 1)))
                    except ValueError:
                        wait = 2.0 * (attempt + 1)
                    logger.info("[LLM] 429 from %s, retrying in %.1fs", self.provider, wait)
                    waited_s += min(wait, 20.0)
                    await asyncio.sleep(min(wait, 20.0))
                resp.raise_for_status()
                data = resp.json()
                request_id = str(data.get("id") or "")
                text = data["choices"][0]["message"]["content"] or ""
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                detail = ""
                if isinstance(exc, httpx.HTTPStatusError):
                    detail = exc.response.text[:300]
                logger.warning("[LLM] %s request failed: %s %s", self.provider, exc, detail)
                raise LLMUnavailableError(f"{self.provider} request failed: {exc}") from exc
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)

        latency_ms = (time.perf_counter() - start - waited_s) * 1000
        USAGE.calls += 1
        USAGE.prompt_tokens += prompt_tokens
        USAGE.completion_tokens += completion_tokens
        USAGE.total_latency_ms += latency_ms
        record = {
            "latency_ms": round(latency_ms, 1),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "rate_limit_wait_ms": round(waited_s * 1000, 1),
            "request_id": request_id,
            "started_at": started_at,
            "model": self.model,
        }
        USAGE.per_call.append(record)
        if usage_sink is not None:
            usage_sink.append(record)
        return text.strip()

    async def generate(
        self,
        prompt: str,
        *,
        system: str = "",
        options: dict | None = None,
        usage_sink: list | None = None,
    ) -> str:
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return await self.chat(messages, options=options, usage_sink=usage_sink)


_shared: LLMClient | None = None


def get_llm() -> LLMClient:
    """Process-wide client, created lazily so ``.env`` is loaded first."""
    global _shared
    if _shared is None:
        _shared = LLMClient()
    return _shared


def set_llm(client: LLMClient | None) -> None:
    global _shared
    _shared = client


__all__ = ["LLMClient", "LLMUnavailableError", "USAGE", "get_llm", "set_llm", "resolve_provider"]
