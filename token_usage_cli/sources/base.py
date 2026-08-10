"""Base class for usage-data sources."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from token_usage_cli.db import insert_usage


class Source:
    """A source knows where an installed AI tool keeps its usage logs.

    Subclasses implement :meth:`find_data` (locate the log store) and
    :meth:`scan` (import usage records). Scans are idempotent: records are
    inserted with a (source, source_id) dedupe key, so re-running `scan`
    never double counts.
    """

    name = "base"
    description = ""

    def find_data(self):
        """Return the path of the log store, or None if not installed."""
        raise NotImplementedError

    def scan(
        self,
        conn: sqlite3.Connection,
        config: Dict[str, Any],
        verbose: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Import all usage records found.

        Returns (new_records, records_seen). Each record is a dict suitable
        for db.insert_usage() and must contain at least: source_id, ts,
        model, provider and the token/cost fields.
        """
        raise NotImplementedError

    def _insert(self, conn: sqlite3.Connection, rec: Dict[str, Any]) -> bool:
        return insert_usage(conn, source=self.name, **rec)

    @staticmethod
    def _clean(name: Any) -> str:
        return str(name or "unknown").strip() or "unknown"
