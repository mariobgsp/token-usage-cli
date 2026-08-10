"""Source: Claude Code (https://docs.anthropic.com/en/docs/claude-code).

Reads session transcripts at ~/.claude/projects/*/*.jsonl. Assistant
messages carry a `usage` block and (in recent versions) a `costUSD`
field; otherwise cost is estimated from the pricing table.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from token_usage_cli.pricing import compute_cost
from token_usage_cli.sources.base import Source
from token_usage_cli.utils import parse_ts


class ClaudeCodeSource(Source):
    name = "claude"
    description = "Claude Code (~/.claude/projects/*.jsonl)"

    def __init__(self, projects_dir: Optional[str] = None) -> None:
        self._projects_dir = projects_dir

    def find_data(self) -> Optional[str]:
        if self._projects_dir:
            d = Path(self._projects_dir)
            return str(d) if d.is_dir() else None
        d = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        projects = d / "projects"
        return str(projects) if projects.is_dir() else None

    # ------------------------------------------------------------------

    def scan(
        self,
        conn: sqlite3.Connection,
        config: Dict[str, Any],
        verbose: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        root = self.find_data()
        if not root:
            return [], 0
        seen = 0
        new: List[Dict[str, Any]] = []
        for path in sorted(Path(root).rglob("*.jsonl")):
            with open(path, "r", encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(obj, dict):
                        continue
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
                    if self._insert(conn, rec):
                        new.append(rec)
                        if verbose:
                            print(f"  + claude    {rec['ts']}  {model}  cost={cost}")
        return new, seen
