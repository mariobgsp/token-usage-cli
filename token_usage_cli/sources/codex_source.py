"""Source: OpenAI Codex CLI (https://github.com/openai/codex).

Reads rollout transcripts at ~/.codex/sessions/*.jsonl. Each message
object carries a `usage` block (input_tokens, output_tokens,
cache_read_input_tokens, cache_creation_input_tokens, total_tokens).
Codex does not record USD cost, so it is estimated from the pricing table.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from token_usage_cli.pricing import compute_cost
from token_usage_cli.sources.base import Source
from token_usage_cli.utils import parse_ts


class CodexSource(Source):
    name = "codex"
    description = "OpenAI Codex CLI (~/.codex/sessions/*.jsonl)"

    def __init__(self, session_dir: Optional[str] = None) -> None:
        self._session_dir = session_dir

    def find_data(self) -> Optional[str]:
        if self._session_dir:
            d = Path(self._session_dir)
            return str(d) if d.is_dir() else None
        base = os.environ.get("CODEX_CONFIG_DIR") or str(Path.home() / ".codex")
        d = Path(base) / "sessions"
        return str(d) if d.is_dir() else None

    # ------------------------------------------------------------------

    @staticmethod
    def _extract(obj: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Pull (ts, model, usage) out of either Codex JSONL layout.

        Handles both the flat layout (usage/model/timestamp on the record)
        and the wrapped layout (payload.message with usage/model, timestamp
        on the envelope).
        """
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else None
        ts = obj.get("timestamp")
        if payload:
            body = payload.get("message") if isinstance(payload.get("message"), dict) else payload
            usage = body.get("usage")
            model = body.get("model") or body.get("modelID")
            if not ts:
                ts = payload.get("timestamp")
        else:
            usage = obj.get("usage")
            model = obj.get("model") or obj.get("modelID")
        if not isinstance(usage, dict):
            return None
        if not model or not ts:
            return None
        return {"ts": ts, "model": model, "usage": usage}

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
        for path in sorted(Path(root).glob("*.jsonl")):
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
                    info = self._extract(obj)
                    if not info:
                        continue
                    usage = info["usage"]
                    inp = usage.get("input_tokens") or 0
                    out = usage.get("output_tokens") or 0
                    cr = usage.get("cache_read_input_tokens") or 0
                    cw = usage.get("cache_creation_input_tokens") or 0
                    if not (inp or out or cr or cw):
                        continue
                    seen += 1
                    model = self._clean(info["model"])
                    cost = compute_cost(model, inp, out, cr, cw, config.get("pricing"))
                    ts = parse_ts(info["ts"])
                    rec = {
                        "source_id": f"{path.name}:{lineno}",
                        "ts": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                        "model": model,
                        "provider": "codex",
                        "input_tokens": inp,
                        "output_tokens": out,
                        "cache_read_tokens": cr,
                        "cache_write_tokens": cw,
                        "reasoning_tokens": 0,
                        "cost": cost,
                    }
                    if self._insert(conn, rec):
                        new.append(rec)
                        if verbose:
                            print(f"  + codex     {rec['ts']}  {model}  cost={cost}")
        return new, seen
