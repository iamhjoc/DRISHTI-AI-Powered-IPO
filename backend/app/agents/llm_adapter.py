"""Unified lightweight LLM adapter (OpenAI / Gemini / Groq / Anthropic + deterministic local fallback).

Invariant 2 (Zero LLM Arithmetic): LLM calls are used solely for qualitative narrative synthesis.
Never compute ratios, multiples, growth rates, or policy verdicts via LLM.
"""
from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Literal, Optional
import httpx

Provider = Literal["deterministic", "openai", "gemini", "groq", "anthropic"]


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    used_fallback: bool = False


class LLMAdapter:
    """Thin HTTP-based adapter with zero heavy SDK overhead and automatic deterministic fallback."""

    def __init__(
        self,
        provider: Provider = "deterministic",
        model: Optional[str] = None,
        timeout: float = 15.0,
    ) -> None:
        env_mode = os.getenv("DRISHTI_LLM_MODE", "").strip().lower()
        self.provider: Provider = "deterministic" if env_mode == "deterministic" else provider
        self.model = model
        self.timeout = timeout

    def synthesize(self, system_prompt: str, user_prompt: str, fallback_text: str) -> LLMResponse:
        if self.provider == "deterministic":
            return LLMResponse(text=fallback_text, provider="deterministic", model="local-rule-v1", used_fallback=True)
        try:
            if self.provider == "openai":
                return self._call_openai_compat(
                    url="https://api.openai.com/v1/chat/completions",
                    key_env="OPENAI_API_KEY",
                    default_model="gpt-4o-mini",
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    provider_name="openai",
                )
            if self.provider == "groq":
                return self._call_openai_compat(
                    url="https://api.groq.com/openai/v1/chat/completions",
                    key_env="GROQ_API_KEY",
                    default_model="llama-3.1-8b-instant",
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    provider_name="groq",
                )
            if self.provider == "gemini":
                return self._call_gemini(system_prompt, user_prompt)
            if self.provider == "anthropic":
                return self._call_anthropic(system_prompt, user_prompt)
        except Exception:
            pass
        return LLMResponse(text=fallback_text, provider="deterministic", model="local-rule-v1", used_fallback=True)

    def _call_openai_compat(
        self, *, url: str, key_env: str, default_model: str, system_prompt: str, user_prompt: str, provider_name: str
    ) -> LLMResponse:
        key = os.getenv(key_env)
        if not key:
            raise RuntimeError(f"missing {key_env}")
        model = self.model or default_model
        r = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=self.timeout,
        )
        r.raise_for_status()
        txt = r.json()["choices"][0]["message"]["content"].strip()
        return LLMResponse(text=txt, provider=provider_name, model=model, used_fallback=False)

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("missing GEMINI_API_KEY")
        model = self.model or os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.1-flash-lite"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        r = httpx.post(
            url,
            json={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": 0.0},
            },
            timeout=self.timeout,
        )
        r.raise_for_status()
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        return LLMResponse(text=txt, provider="gemini", model=model, used_fallback=False)

    def _call_anthropic(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("missing ANTHROPIC_API_KEY")
        model = self.model or "claude-3-5-haiku-latest"
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={
                "model": model,
                "max_tokens": 512,
                "temperature": 0.0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=self.timeout,
        )
        r.raise_for_status()
        txt = r.json()["content"][0]["text"].strip()
        return LLMResponse(text=txt, provider="anthropic", model=model, used_fallback=False)
