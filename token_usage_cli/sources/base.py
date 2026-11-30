"""Base class for usage-data sources."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from token_usage_cli.db import insert_usage


def iter_jsonl(root: str, recursive: bool = True) -> Iterator[tuple[Path, int, dict[str, Any]]]:
    """Yield (path, lineno, obj) for every JSON object in `root`'s *.jsonl files.

    One walk for all transcript sources: blank lines, undecodable lines and
    non-object lines are skipped the same way everywhere, and a file that
    cannot be opened (half-written transcript, bad permissions) is skipped
    rather than failing the whole scan.
    """
    pattern = "**/*.jsonl" if recursive else "*.jsonl"
    for path in sorted(Path(root).glob(pattern)):
        try:
            with open(path, encoding="utf-8") as fh:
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
                    yield path, lineno, obj
        except OSError:
            continue


def resolve_file(explicit: str | None, *candidates: str | None) -> str | None:
    """Locate a state/database file: explicit arg wins, else first existing candidate."""
    if explicit:
        p = Path(explicit)
        return str(p) if p.exists() else None
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


def resolve_subdir(explicit: str | None, env_var: str, home_name: str, *sub: str) -> str | None:
    """Locate `<base>/<sub...>/`: explicit arg wins, else `$ENV_VAR`, else `~/.name`.

    The transcript sources all resolve a log directory the same way — only the
    env var, the home dot-dir and the trailing components differ."""
    if explicit:
        d = Path(explicit)
        return str(d) if d.is_dir() else None
    d = Path(os.environ.get(env_var) or str(Path.home() / home_name), *sub)
    return str(d) if d.is_dir() else None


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
        config: dict[str, Any],
        verbose: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        """Import all usage records found.

        Returns (new_records, records_seen). Each record is a dict suitable
        for db.insert_usage() and must contain at least: source_id, ts,
        model, provider and the token/cost fields.
        """
        raise NotImplementedError

    def _insert(self, conn: sqlite3.Connection, rec: dict[str, Any]) -> bool:
        return insert_usage(conn, source=self.name, **rec)

    def _emit(
        self, conn: sqlite3.Connection, new: list[dict[str, Any]],
        rec: dict[str, Any], verbose: bool = False,
    ) -> bool:
        """Insert one record; on first sight append to `new` (and log when verbose).

        Every source printed `  + <name padded to 12> <ts>  <model>  cost=<cost>`;
        one helper keeps that format identical everywhere."""
        if self._insert(conn, rec):
            new.append(rec)
            if verbose:
                print(f"  + {self.name:<9} {rec['ts']}  {rec['model']}  cost={rec['cost']}")
            return True
        return False

    @staticmethod
    def _clean(name: Any) -> str:
        return str(name or "unknown").strip() or "unknown"
