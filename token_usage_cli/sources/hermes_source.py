"""Source: Hermes coding agent (https://github.com/NousResearch/hermes-agent).

Reads the Hermes state database at ~/.hermes/state.db. The
`session_model_usage` table aggregates tokens and cost per
(session, model, billing_provider, task).
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from token_usage_cli.sources.base import Source
from token_usage_cli.utils import parse_ts


class HermesSource(Source):
    name = "hermes"
    description = "Hermes agent (~/.hermes/state.db)"

    def __init__(self, db_path: Optional[str] = None) -> None:
        self._db_path = db_path

    def find_data(self) -> Optional[str]:
        if self._db_path:
            p = Path(self._db_path)
            return str(p) if p.exists() else None
        base = os.environ.get("HERMES_DATA_DIR") or str(Path.home() / ".hermes")
        p = Path(base) / "state.db"
        return str(p) if p.exists() else None

    # ------------------------------------------------------------------

    def scan(
        self,
        conn: sqlite3.Connection,
        config: Dict[str, Any],
        verbose: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        path = self.find_data()
        if not path:
            return [], 0
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """
            SELECT session_id, model, billing_provider, task,
                   api_call_count, input_tokens, output_tokens,
                   cache_read_tokens, cache_write_tokens, reasoning_tokens,
                   estimated_cost_usd, actual_cost_usd, last_seen
            FROM session_model_usage
            WHERE input_tokens > 0 OR output_tokens > 0
               OR cache_read_tokens > 0 OR cache_write_tokens > 0
            """
        ).fetchall()
        db.close()

        seen = 0
        new: List[Dict[str, Any]] = []
        for row in rows:
            seen += 1
            model = self._clean(row["model"])
            provider = self._clean(row["billing_provider"])
            cost = row["actual_cost_usd"]
            if cost is None:
                cost = row["estimated_cost_usd"]
            ts = parse_ts(row["last_seen"])
            rec = {
                # Dedupe key: a model+task aggregation per session.
                "source_id": f"{row['session_id']}|{model}|{row['task'] or ''}",
                "ts": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "model": model,
                "provider": provider,
                "input_tokens": row["input_tokens"] or 0,
                "output_tokens": row["output_tokens"] or 0,
                "cache_read_tokens": row["cache_read_tokens"] or 0,
                "cache_write_tokens": row["cache_write_tokens"] or 0,
                "reasoning_tokens": row["reasoning_tokens"] or 0,
                "cost": cost,
            }
            if self._insert(conn, rec):
                new.append(rec)
                if verbose:
                    print(f"  + hermes    {rec['ts']}  {model}  cost={cost}")
        return new, seen
