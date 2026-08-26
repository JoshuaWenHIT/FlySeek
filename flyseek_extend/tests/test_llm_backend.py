from __future__ import annotations

from flyseek.instruction.llm_backend import OpenAICompatibleBackend, create_backend


def test_qwen_backend_configuration():
    backend = create_backend({
        "backend": "qwen_vl_local",
        "qwen_vl_local": {
            "base_url": "http://localhost:9001/v1",
            "model": "unit-model",
            "max_tokens": 32,
        },
    })
    assert isinstance(backend, OpenAICompatibleBackend)
    assert backend.base_url == "http://localhost:9001/v1"
    assert backend.model == "unit-model"
    assert backend.max_tokens == 32


def test_openai_secret_expansion(monkeypatch):
    monkeypatch.setenv("UNIT_OPENAI_KEY", "secret")
    backend = create_backend({
        "backend": "openai",
        "openai": {"api_key": "${UNIT_OPENAI_KEY}"},
    })
    assert isinstance(backend, OpenAICompatibleBackend)
    assert backend.api_key == "secret"
