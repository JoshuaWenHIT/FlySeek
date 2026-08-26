"""Pluggable VLM/LLM backends for instruction generation (SKILL §4.6).

The offline ``mock`` backend is deterministic. ``qwen_vl_local`` and ``openai``
use the OpenAI-compatible chat-completions protocol; other providers remain
explicit optional hooks.

A backend provides:
  - ``extract_appearance(image_path, bbox)`` -> appearance dict / phrase (Step 1)
  - ``polish(text)``                          -> rewritten text (Step 5, optional)
"""

from __future__ import annotations

import base64
import os
import random
from pathlib import Path
from typing import Any

# Canned appearance phrases keyed loosely by the OpenFly aim_landmark label.
_MOCK_APPEARANCE_POOL: dict[str, list[str]] = {
    "car": [
        "the small car",
        "the compact sedan",
        "the dark-colored car",
        "the little hatchback",
    ],
    "vehicle": [
        "the small vehicle",
        "the moving vehicle",
    ],
    "default": [
        "the small motorized car",
        "the tracked vehicle",
    ],
}


class LLMBackend:
    """Backend interface."""

    name = "base"

    def extract_appearance(
        self, image_path: str | None = None, bbox: list[float] | None = None,
        *, label_hint: str = "",
    ) -> str:
        raise NotImplementedError

    def polish(self, text: str) -> str:
        return text


class MockBackend(LLMBackend):
    """Deterministic offline backend (no GPU / no network)."""

    name = "mock"

    def __init__(self, seed: int | None = None, appearance_pool: dict | None = None):
        self._rng = random.Random(seed)
        self._pool = appearance_pool or _MOCK_APPEARANCE_POOL

    def _bucket(self, label_hint: str) -> str:
        low = (label_hint or "").lower()
        if "car" in low or "sedan" in low or "taxi" in low or "hatchback" in low:
            return "car"
        if "vehicle" in low:
            return "vehicle"
        return "default"

    def extract_appearance(
        self, image_path: str | None = None, bbox: list[float] | None = None,
        *, label_hint: str = "",
    ) -> str:
        bucket = self._bucket(label_hint)
        phrases = self._pool.get(bucket, self._pool["default"])
        return self._rng.choice(phrases)

    def polish(self, text: str) -> str:
        return text


class OpenAICompatibleBackend(LLMBackend):
    """OpenAI-compatible chat backend used by local Qwen-VL and OpenAI."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        max_tokens: int = 256,
        timeout_s: float = 60.0,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or ""
        self.max_tokens = int(max_tokens)
        self.timeout_s = float(timeout_s)

    def _chat(self, content: Any) -> str:
        import requests

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": content}],
                "temperature": 0.2,
                "max_tokens": self.max_tokens,
            },
            timeout=self.timeout_s,
        )
        response.raise_for_status()
        data = response.json()
        return str(data["choices"][0]["message"]["content"]).strip()

    @staticmethod
    def _image_url(image_path: str) -> str:
        path = Path(image_path)
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    def extract_appearance(
        self,
        image_path: str | None = None,
        bbox: list[float] | None = None,
        *,
        label_hint: str = "",
    ) -> str:
        prompt = (
            "Describe only the visible tracked target in one short noun phrase. "
            "Mention type, color, and size only when clearly visible; do not "
            "describe navigation or predict a future position. "
            f"Label hint: {label_hint or 'vehicle'}. Bounding box: {bbox or 'unknown'}."
        )
        if image_path and Path(image_path).exists():
            content: Any = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": self._image_url(image_path)}},
            ]
        else:
            content = prompt
        return self._chat(content)

    def polish(self, text: str) -> str:
        return self._chat(
            "Rewrite this as one concise visual tracking instruction. Preserve "
            "all factual attributes, do not add navigation commands or future "
            f"locations, and return only the instruction:\n{text}"
        )


def _expand_secret(value: Any) -> str:
    text = str(value or "")
    if text.startswith("${") and text.endswith("}"):
        return os.getenv(text[2:-1], "")
    return text


def create_backend(config: dict[str, Any] | None = None) -> LLMBackend:
    """Instantiate a backend from a config dict (``{"backend": "mock", ...}``)."""
    config = config or {}
    name = str(config.get("backend", "mock")).lower()
    if name == "mock":
        mock_cfg = config.get("mock", {}) or {}
        return MockBackend(
            seed=mock_cfg.get("seed"),
            appearance_pool=mock_cfg.get("appearance_pool"),
        )
    if name == "qwen_vl_local":
        backend_cfg = config.get(name, {}) or {}
        return OpenAICompatibleBackend(
            name=name,
            base_url=str(backend_cfg.get("base_url", "http://localhost:8000/v1")),
            model=str(backend_cfg.get("model", "Qwen/Qwen2.5-VL-7B-Instruct")),
            api_key=_expand_secret(backend_cfg.get("api_key")),
            max_tokens=int(backend_cfg.get("max_tokens", 256)),
            timeout_s=float(backend_cfg.get("timeout_s", 120.0)),
        )
    if name == "openai":
        backend_cfg = config.get(name, {}) or {}
        return OpenAICompatibleBackend(
            name=name,
            base_url=str(backend_cfg.get("base_url", "https://api.openai.com/v1")),
            model=str(backend_cfg.get("model", "gpt-4o-mini")),
            api_key=_expand_secret(backend_cfg.get("api_key", "${OPENAI_API_KEY}")),
            max_tokens=int(backend_cfg.get("max_tokens", 256)),
            timeout_s=float(backend_cfg.get("timeout_s", 60.0)),
        )
    if name in ("claude", "glm", "gemini"):
        raise NotImplementedError(
            f"LLM backend {name!r} is a declared hook but not implemented in this "
            "scope. Implement extract_appearance/polish here and set "
            "configs/llm_backend.yaml backend accordingly. Use 'mock' for now."
        )
    raise ValueError(f"unknown LLM backend: {name!r}")


__all__ = [
    "LLMBackend",
    "MockBackend",
    "OpenAICompatibleBackend",
    "create_backend",
]
