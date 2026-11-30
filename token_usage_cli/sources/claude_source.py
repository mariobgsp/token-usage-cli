"""Source: Claude Code (https://docs.anthropic.com/en/docs/claude-code).

Reads session transcripts at ~/.claude/projects/*/*.jsonl. Assistant
messages carry a `usage` block and (in recent versions) a `costUSD`
field; otherwise cost is estimated from the pricing table.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from token_usage_cli.pricing import compute_cost
from token_usage_cli.sources.base import Source, iter_jsonl, resolve_subdir
from token_usage_cli.utils import parse_ts


class ClaudeCodeSource(Source):
    name = "claude"
    description = "Claude Code (~/.claude/projects/*.jsonl)"

    def __init__(self, projects_dir: str | None = None) -> None:
        self._projects_dir = projects_dir

    def find_data(self) -> str | None:
        return resolve_subdir(
            self._projects_dir, "CLAUDE_CONFIG_DIR", ".claude", "projects")

    # ------------------------------------------------------------------

    def scan(
        self,
        conn: sqlite3.Connection,
        config: dict[str, Any],
        verbose: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        root = self.find_data()
        if not root:
            return [], 0
        seen = 0
        new: list[dict[str, Any]] = []
        for path, lineno, obj in iter_jsonl(root, recursive=True):
            msg = obj.get("message") or {}
            if isinstance(msg, dict):
                usage = msg.get("usage") or obj.get("usage") or {}
                model = msg.get("model") or obj.get("model")
            else:
                usage = obj.get("usage") or {}
                model = obj.get("model")
            if not isinstance(usage, dict) or not usage:
                continue
            inp = usage.get("input_tokens") or 0
            out = usage.get("output_tokens") or 0
            cr = usage.get("cache_read_input_tokens") or 0
            cw = usage.get("cache_creation_input_tokens") or 0
            if not (inp or out or cr or cw):
                continue
            seen += 1
            model = self._clean(model or "claude-unknown")
            cost = usage.get("costUSD")
            if cost is None:
                cost = usage.get("cost")
            if cost is None:
                cost = compute_cost(model, inp, out, cr, cw, config.get("pricing"))
            ts = parse_ts(obj.get("timestamp") or obj.get("ts"))
            mid = ""
            if isinstance(msg, dict):
                mid = msg.get("id") or ""
            rec = {
                "source_id": mid or f"{path.name}:{lineno}",
                "ts": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "model": model,
                "provider": "anthropic",
                "input_tokens": inp,
                "output_tokens": out,
                "cache_read_tokens": cr,
                "cache_write_tokens": cw,
                "reasoning_tokens": usage.get("reasoning_tokens") or 0,
                "cost": cost,
            }
            self._emit(conn, new, rec, verbose)
        return new, seen
