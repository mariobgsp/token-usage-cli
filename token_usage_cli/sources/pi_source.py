"""Source: pi coding agent (https://github.com/earendil-works/pi-coding-agent).

Reads pi session transcripts at ~/.pi/agent/sessions/**/*.jsonl. Each
`message` event carries {provider, model, usage{input, output, cacheRead,
cacheWrite, reasoning, totalTokens, cost{total}}} — exact per-request
token counts and cost.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from token_usage_cli.sources.base import Source
from token_usage_cli.utils import parse_ts


class PiSource(Source):
    name = "pi"
    description = "pi coding agent (~/.pi/agent/sessions/*.jsonl)"

    def __init__(self, session_dir: Optional[str] = None) -> None:
        self._session_dir = session_dir

    def find_data(self) -> Optional[str]:
        if self._session_dir:
            d = Path(self._session_dir)
            return str(d) if d.is_dir() else None
        base = os.environ.get("PI_DATA_DIR") or str(Path.home() / ".pi")
        d = Path(base) / "agent" / "sessions"
        return str(d) if d.is_dir() else None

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
            model, provider = "unknown", ""
            try:
                fh = open(path, "r", encoding="utf-8")
            except OSError:
                continue
            with fh:
                for lineno, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type")
                    if etype == "model_change":
                        model = self._clean(event.get("modelId")) or "unknown"
                        provider = self._clean(event.get("provider"))
                        continue
                    if etype != "message":
                        continue
                    msg = event.get("message") or {}
                    usage = msg.get("usage")
                    if not isinstance(usage, dict) or not usage:
                        continue
                    inp = usage.get("input") or 0
                    out = usage.get("output") or 0
                    cr = usage.get("cacheRead") or 0
                    cw = usage.get("cacheWrite") or 0
                    rn = usage.get("reasoning") or 0
                    if not (inp or out or cr or cw or rn):
                        continue
                    seen += 1
                    # Prefer per-message model metadata, fall back to the
                    # last model_change event in this transcript.
                    m = self._clean(msg.get("model")) or model
                    p = self._clean(msg.get("provider")) or provider
                    if p and p not in ("opencode", "opencode-go") and "/" not in m:
                        m = f"{p}/{m}"
                    cost = (usage.get("cost") or {}).get("total")
                    ts = parse_ts(event.get("timestamp") or msg.get("timestamp"))
                    rec = {
                        "source_id": f"{path.name}:{event.get('id') or lineno}",
                        "ts": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                        "model": m,
                        "provider": p,
                        "input_tokens": inp,
                        "output_tokens": out,
                        "cache_read_tokens": cr,
                        "cache_write_tokens": cw,
                        "reasoning_tokens": rn,
                        "cost": cost,
                    }
                    if self._insert(conn, rec):
                        new.append(rec)
                        if verbose:
                            print(f"  + pi        {rec['ts']}  {m}  cost={cost}")
        return new, seen
