"""Configuration persistence (~/.config/token-usage-cli/config.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    # Monthly cost budget in USD (drives the cost usage bar).
    "budget": 100.0,
    # Monthly token budget (drives the token usage bar).
    "token_budget": 10_000_000,
    # Display currency label.
    "currency": "USD",
    # Per-model pricing overrides: {model: {input, output, cache_read, cache_write}}
    "pricing": {},
    # Models shown in the dashboard.
    "top_n": 8,
}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "token-usage-cli"


def config_path() -> Path:
    override = os.environ.get("TOKEN_USAGE_CONFIG")
    if override:
        return Path(override)
    return config_dir() / "config.json"


def load_config() -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                cfg.update(data)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"warning: could not read config {path}: {exc}")
    return cfg


def save_config(cfg: Dict[str, Any]) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return path
