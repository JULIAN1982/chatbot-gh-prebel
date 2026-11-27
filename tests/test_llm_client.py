"""Pruebas del caché de prompt y de la lectura de tokens/costo.
No llaman al modelo real.
"""

from types import SimpleNamespace

from app.brain.knowledge import build_system_prompt
from app.brain.llm_client import (
    LLMResult,
    extract_usage,
    finish_reason_of,
    needs_explicit_cache_mark,
    prepare_messages,
)

MESSAGES = [
    {"role": "system", "content": "instrucciones + documentos"},
    {"role": "user", "content": "pregunta"},
]


def test_claude_gets_cache_mark_only_on_system_prompt():
    prepared = prepare_messages(MESSAGES, "anthropic/claude-haiku-5.5", use_cache=True)
    system, user = prepared
    assert system["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert system["content"][0]["text"] == "instrucciones + documentos"
    assert user == MESSAGES[1]  # La pregunta no se cachea.
    assert MESSAGES[0]["content"] == "instrucciones + documentos"  # No modifica el original.


def test_models_without_explicit_cache_are_unchanged():
    assert prepare_messages(MESSAGES, "google/gemma-4-31b-it", use_cache=True) == MESSAGES
    assert prepare_messages(MESSAGES, "openai/gpt-4.1-mini", use_cache=True) == MESSAGES


def test_cache_can_be_turned_off():
    assert prepare_messages(MESSAGES, "anthropic/claude-haiku-5.5", use_cache=False) == MESSAGES


def test_gemini_needs_mark_but_gemma_does_not():
    assert needs_explicit_cache_mark("google/gemini-2.5-flash-lite")
    assert not needs_explicit_cache_mark("google/gemma-4-31b-it")


def test_extract_usage_from_openrouter_style_response():
    usage = SimpleNamespace(
        prompt_tokens=35000,
        completion_tokens=400,
        prompt_tokens_details={"cached_tokens": 34000, "cache_write_tokens": 0},
        model_extra={"cost": 0.00054},
    )
    data = extract_usage(usage)
    assert data["prompt_tokens"] == 35000
    assert data["cached_tokens"] == 34000
    assert data["cache_write_tokens"] == 0
    assert data["cost_usd"] == 0.00054


def test_extract_usage_without_details():
    data = extract_usage(SimpleNamespace(prompt_tokens=10, completion_tokens=5))
    assert data["cached_tokens"] is None and data["cost_usd"] is None
    assert extract_usage(None)["prompt_tokens"] is None


def test_finish_reason_detects_truncation():
    assert finish_reason_of(SimpleNamespace(finish_reason="length")) == "length"
    assert finish_reason_of(SimpleNamespace(finish_reason="stop")) == "stop"
    # Si el estándar no lo indica pero el proveedor sí (OpenRouter: native_finish_reason).
    native = SimpleNamespace(finish_reason=None, model_extra={"native_finish_reason": "max_tokens"})
    assert finish_reason_of(native) == "max_tokens"


def test_llm_result_truncated_flag():
    assert LLMResult("t", "m", 1, finish_reason="length").truncated
    assert not LLMResult("t", "m", 1, finish_reason="stop").truncated
    assert not LLMResult("t", "m", 1).truncated


def test_prompt_has_rule_for_data_from_different_contexts():
    assert "Datos de contextos distintos" in build_system_prompt()
