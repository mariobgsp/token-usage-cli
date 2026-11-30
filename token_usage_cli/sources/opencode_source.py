"""Source: opencode (https://opencode.ai).

Reads the opencode SQLite store at ~/.local/share/opencode/opencode.db.
Every row of the `session` table carries cost + per-bucket token counts,
so this is one of the most accurate sources available.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from token_usage_cli.sources.base import Source, resolve_file
from token_usage_cli.utils import parse_ts


class OpenCodeSource(Source):
    name = "opencode"
    description = "opencode CLI / agent (~/.local/share/opencode/opencode.db)"

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path

    def find_data(self) -> str | None:
        return resolve_file(
            self._db_path,
            os.environ.get("OPENCODE_DB"),
            str(Path.home() / ".local/share/opencode/opencode.db"),
            str(Path.home() / ".config/opencode/opencode.db"),
        )

    # ------------------------------------------------------------------

    @staticmethod
    def parse_model(raw: str) -> tuple[str, str]:
        """Return (model_name, provider) from opencode's model JSON blob."""
        try:
            obj = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            obj = {}
        mid = str(obj.get("id") or raw or "").strip()
        provider = str(obj.get("providerID") or "opencode").strip()
        variant = str(obj.get("variant") or "").strip()
        if not mid:
            mid = provider or "unknown"
        if provider in ("opencode", "opencode-go") or not provider:
            name = mid
        elif "/" in mid:
            # id is already fully qualified (vendor/model) — don't double-prefix
            name = mid
        else:
            name = f"{provider}/{mid}"
        if variant and variant != "default":
            name = f"{name} ({variant})"
        return name, provider

    def scan(
        self,
        conn: sqlite3.Connection,
        config: dict[str, Any],
        verbose: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        path = self.find_data()
        if not path:
            return [], 0
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """
            SELECT id, model, cost, tokens_input, tokens_output,
                   tokens_reasoning, tokens_cache_read, tokens_cache_write,
                   time_created, project_id
            FROM session
            WHERE cost > 0
               OR tokens_input > 0 OR tokens_output > 0
               OR tokens_cache_read > 0 OR tokens_cache_write > 0
               OR tokens_reasoning > 0
            """
        ).fetchall()
        db.close()

        seen = 0
        new: list[dict[str, Any]] = []
        for row in rows:
            seen += 1
            model, provider = self.parse_model(row["model"])
            ts = parse_ts(row["time_created"])
            rec = {
                "source_id": str(row["id"]),
                "ts": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "model": model,
                "provider": provider,
                "input_tokens": row["tokens_input"] or 0,
                "output_tokens": row["tokens_output"] or 0,
                "cache_read_tokens": row["tokens_cache_read"] or 0,
                "cache_write_tokens": row["tokens_cache_write"] or 0,
                "reasoning_tokens": row["tokens_reasoning"] or 0,
                "cost": row["cost"],
            }
            self._emit(conn, new, rec, verbose)
        return new, seen
