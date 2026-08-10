"""Scanning sources: each discovers usage records from an installed tool."""

from token_usage_cli.sources.base import Source
from token_usage_cli.sources.opencode_source import OpenCodeSource
from token_usage_cli.sources.pi_source import PiSource
from token_usage_cli.sources.hermes_source import HermesSource
from token_usage_cli.sources.codex_source import CodexSource
from token_usage_cli.sources.claude_source import ClaudeCodeSource

ALL_SOURCES = {
    "opencode": OpenCodeSource,
    "pi": PiSource,
    "hermes": HermesSource,
    "codex": CodexSource,
    "claude": ClaudeCodeSource,
}


def build_sources(names: list) -> list:
    out = []
    for name in names:
        name = name.strip().lower()
        if name in ALL_SOURCES:
            out.append(ALL_SOURCES[name]())
        else:
            raise ValueError(f"unknown source '{name}' (known: {', '.join(ALL_SOURCES)})")
    return out


def available_sources() -> dict:
    """Return {name: found_path_or_None} for every source."""
    found = {}
    for name, cls in ALL_SOURCES.items():
        try:
            found[name] = cls().find_data()
        except Exception:
            found[name] = None
    return found
