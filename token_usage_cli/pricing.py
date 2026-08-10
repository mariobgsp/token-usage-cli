"""Built-in model pricing (USD per 1M tokens) and helpers.

Costs are best-effort reference prices and can be overridden per model
via `token-usage config --pricing "model:input:output[:cache_read[:cache_write]]"`.

When a source (opencode, pi, Hermes) already reports an exact cost, that
cost is used verbatim and pricing only kicks in as a fallback.
"""

from __future__ import annotations

from typing import Dict, Optional

# Canonical model -> {input, output, cache_read, cache_write} USD per 1M tokens.
DEFAULT_PRICING: Dict[str, Dict[str, float]] = {
    # ---- OpenAI / OpenAI-compatible ----
    "gpt-4o": {"input": 2.50, "output": 10.00, "cache_read": 1.25, "cache_write": 3.75},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60, "cache_read": 0.075, "cache_write": 0.225},
    "gpt-4.1": {"input": 2.00, "output": 8.00, "cache_read": 0.50, "cache_write": 2.00},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60, "cache_read": 0.10, "cache_write": 0.40},
    "gpt-4.1-nano": {"input": 0.10, "output": 0.40, "cache_read": 0.025, "cache_write": 0.10},
    "gpt-4.5": {"input": 75.00, "output": 150.00, "cache_read": 37.50, "cache_write": 75.00},
    "o3": {"input": 2.00, "output": 8.00, "cache_read": 0.50, "cache_write": 2.00},
    "o3-mini": {"input": 1.10, "output": 4.40, "cache_read": 0.275, "cache_write": 1.10},
    "o4-mini": {"input": 1.10, "output": 4.40, "cache_read": 0.275, "cache_write": 1.10},
    "gpt-5": {"input": 1.25, "output": 10.00, "cache_read": 0.125, "cache_write": 1.25},
    "gpt-5-mini": {"input": 0.25, "output": 2.00, "cache_read": 0.025, "cache_write": 0.25},
    # ---- Anthropic ----
    "claude-opus-4": {"input": 15.00, "output": 75.00, "cache_read": 1.50, "cache_write": 18.75},
    "claude-opus-4-1": {"input": 15.00, "output": 75.00, "cache_read": 1.50, "cache_write": 18.75},
    "claude-sonnet-4": {"input": 3.00, "output": 15.00, "cache_read": 0.30, "cache_write": 3.75},
    "claude-sonnet-4-5": {"input": 3.00, "output": 15.00, "cache_read": 0.30, "cache_write": 3.75},
    "claude-haiku-3-5": {"input": 0.80, "output": 4.00, "cache_read": 0.08, "cache_write": 1.00},
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00, "cache_read": 0.10, "cache_write": 1.25},
    # ---- Google ----
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00, "cache_read": 0.3125, "cache_write": 1.25},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50, "cache_read": 0.075, "cache_write": 0.30},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40, "cache_read": 0.025, "cache_write": 0.10},
    "gemini-3-pro": {"input": 2.00, "output": 12.00, "cache_read": 0.50, "cache_write": 2.00},
    "gemini-3-flash": {"input": 0.30, "output": 2.50, "cache_read": 0.075, "cache_write": 0.30},
    # ---- DeepSeek ----
    "deepseek-chat": {"input": 0.27, "output": 1.10, "cache_read": 0.07, "cache_write": 0.27},
    "deepseek-reasoner": {"input": 0.55, "output": 2.19, "cache_read": 0.14, "cache_write": 0.55},
    # ---- Others / common open-router aliases ----
    "llama-3.3-70b": {"input": 0.30, "output": 0.60, "cache_read": 0.30, "cache_write": 0.60},
    "qwen2.5-coder-32b": {"input": 0.16, "output": 0.48, "cache_read": 0.16, "cache_write": 0.48},
    "mistral-large": {"input": 2.00, "output": 6.00, "cache_read": 1.00, "cache_write": 2.00},
}

# Provider-qualified strings that resolve to a canonical pricing key.
ALIASES: Dict[str, str] = {
    "gpt-4o-2024-05-13": "gpt-4o",
    "gpt-4o-2024-08-06": "gpt-4o",
    "gpt-4o-mini-2024-07-18": "gpt-4o-mini",
    "gpt-4.1-2025-04-14": "gpt-4.1",
    "gpt-4.1-mini-2025-04-14": "gpt-4.1-mini",
    "gpt-4.1-nano-2025-04-14": "gpt-4.1-nano",
    "gpt-4.5-preview-2025-02-27": "gpt-4.5",
    "o3-2025-04-16": "o3",
    "o4-mini-2025-04-16": "o4-mini",
    "claude-opus-4-20250514": "claude-opus-4",
    "claude-opus-4-1-20250805": "claude-opus-4-1",
    "claude-sonnet-4-20250514": "claude-sonnet-4",
    "claude-sonnet-4-5-20250929": "claude-sonnet-4-5",
    "claude-3-5-haiku-20241022": "claude-haiku-3-5",
    "claude-haiku-4-5-20251001": "claude-haiku-4-5",
    "deepseek/deepseek-chat": "deepseek-chat",
    "deepseek/deepseek-reasoner": "deepseek-reasoner",
    "deepseek-chat-v3-0324": "deepseek-chat",
    "deepseek-reasoner-v3": "deepseek-reasoner",
    "google/gemini-2.5-pro": "gemini-2.5-pro",
    "google/gemini-2.5-flash": "gemini-2.5-flash",
    "google/gemini-2.0-flash": "gemini-2.0-flash",
    "google/gemini-3-pro": "gemini-3-pro",
    "google/gemini-3-flash": "gemini-3-flash",
    "anthropic/claude-opus-4": "claude-opus-4",
    "anthropic/claude-sonnet-4-5": "claude-sonnet-4-5",
    "anthropic/claude-haiku-3-5": "claude-haiku-3-5",
    "meta-llama/llama-3.3-70b-instruct": "llama-3.3-70b",
    "qwen/qwen2.5-coder-32b-instruct": "qwen2.5-coder-32b",
}


def normalize_model(model: str) -> str:
    """Map a raw model string to a canonical pricing key (or the raw name)."""
    key = (model or "").strip().lower()
    if not key:
        return "unknown"
    if key in ALIASES:
        return ALIASES[key]
    # strip :free/:beta suffixes used by open router style ids
    if key.endswith((":free", ":beta", ":nitro")):
        key = key.rsplit(":", 1)[0]
    if key in ALIASES:
        return ALIASES[key]
    if key in DEFAULT_PRICING:
        return key
    # try dropping a date suffix: claude-sonnet-4-20250514
    import re

    m = re.match(r"^(.*?)-(\d{8})$", key)
    if m and m.group(1) in ALIASES:
        return ALIASES[m.group(1)]
    return key


def price_for(model: str, overrides: Optional[Dict[str, Dict[str, float]]] = None):
    """Return the pricing dict for a model, honoring user overrides."""
    if overrides:
        for k, v in overrides.items():
            if model.lower().strip() == k.lower().strip():
                return v
    return DEFAULT_PRICING.get(normalize_model(model))


def compute_cost(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read: int = 0,
    cache_write: int = 0,
    overrides: Optional[Dict[str, Dict[str, float]]] = None,
) -> Optional[float]:
    """Estimate USD cost from a pricing table. Returns None when unknown."""
    price = price_for(model, overrides)
    if not price:
        return None
    return (
        input_tokens / 1e6 * price.get("input", 0)
        + output_tokens / 1e6 * price.get("output", 0)
        + cache_read / 1e6 * price.get("cache_read", 0)
        + cache_write / 1e6 * price.get("cache_write", 0)
    )


def pricing_table(overrides: Optional[Dict[str, Dict[str, float]]] = None) -> list:
    """Merged, sorted pricing table for display."""
    merged: Dict[str, Dict[str, float]] = {}
    for k, v in DEFAULT_PRICING.items():
        merged[k] = dict(v)
    for k, v in (overrides or {}).items():
        merged.setdefault(k, {}).update(v)
    return sorted(merged.items(), key=lambda kv: kv[0])
