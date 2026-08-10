"""SQLite storage for usage records.

Database lives at ~/.local/share/token-usage-cli/usage.db (override with
TOKEN_USAGE_DATA_DIR). Records are deduplicated on (source, source_id) so
re-scanning is always idempotent.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    source            TEXT NOT NULL,
    source_id         TEXT NOT NULL,
    ts                TEXT NOT NULL,            -- ISO-8601 UTC
    model             TEXT NOT NULL,
    provider          TEXT DEFAULT '',
    input_tokens      INTEGER NOT NULL DEFAULT 0,
    output_tokens     INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens  INTEGER NOT NULL DEFAULT 0,
    cost              REAL,                     -- USD, NULL = unknown
    note              TEXT DEFAULT '',
    UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage(ts);
CREATE INDEX IF NOT EXISTS idx_usage_model ON usage(model);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "token-usage-cli"


def db_path() -> Path:
    override = os.environ.get("TOKEN_USAGE_DATA_DIR")
    if override:
        return Path(override) / "usage.db"
    return data_dir() / "usage.db"


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    p = Path(path) if path else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


# --------------------------------------------------------------------------
# Inserts
# --------------------------------------------------------------------------

def insert_usage(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_id: str,
    ts: str,
    model: str,
    provider: str = "",
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    reasoning_tokens: int = 0,
    cost: Optional[float] = None,
    note: str = "",
) -> bool:
    """Insert one record; returns True if newly added, False if duplicate."""
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO usage
            (source, source_id, ts, model, provider, input_tokens, output_tokens,
             cache_read_tokens, cache_write_tokens, reasoning_tokens, cost, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source,
            source_id,
            ts,
            model,
            provider,
            int(input_tokens or 0),
            int(output_tokens or 0),
            int(cache_read_tokens or 0),
            int(cache_write_tokens or 0),
            int(reasoning_tokens or 0),
            cost,
            note,
        ),
    )
    return cur.rowcount > 0


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------

def query(
    conn: sqlite3.Connection,
    since: Optional[str] = None,
    until: Optional[str] = None,
    model: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM usage WHERE 1=1"
    params: List[Any] = []
    if since:
        sql += " AND ts >= ?"
        params.append(since)
    if until:
        sql += " AND ts < ?"
        params.append(until)
    if model:
        sql += " AND model = ?"
        params.append(model)
    sql += " ORDER BY ts"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def totals(
    conn: sqlite3.Connection,
    since: Optional[str] = None,
    until: Optional[str] = None,
) -> Dict[str, Any]:
    sql = """
        SELECT
            COUNT(*)                                AS entries,
            COUNT(DISTINCT model)                    AS models,
            COUNT(DISTINCT source)                   AS sources,
            COALESCE(SUM(input_tokens), 0)           AS input_tokens,
            COALESCE(SUM(output_tokens), 0)          AS output_tokens,
            COALESCE(SUM(cache_read_tokens), 0)      AS cache_read_tokens,
            COALESCE(SUM(cache_write_tokens), 0)     AS cache_write_tokens,
            COALESCE(SUM(reasoning_tokens), 0)       AS reasoning_tokens,
            COALESCE(SUM(input_tokens + output_tokens +
                       cache_read_tokens + cache_write_tokens +
                       reasoning_tokens), 0)         AS total_tokens,
            COALESCE(SUM(cost), 0)                   AS cost,
            COUNT(*) - COUNT(cost)                   AS uncosted
        FROM usage
        WHERE 1=1
    """
    params: List[Any] = []
    if since:
        sql += " AND ts >= ?"
        params.append(since)
    if until:
        sql += " AND ts < ?"
        params.append(until)
    row = conn.execute(sql, params).fetchone()
    return dict(row)


def by_model(
    conn: sqlite3.Connection,
    since: Optional[str] = None,
    until: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sql = """
        SELECT
            model,
            MAX(provider)                            AS provider,
            COUNT(*)                                 AS requests,
            COALESCE(SUM(input_tokens), 0)           AS input_tokens,
            COALESCE(SUM(output_tokens), 0)          AS output_tokens,
            COALESCE(SUM(cache_read_tokens), 0)      AS cache_read_tokens,
            COALESCE(SUM(cache_write_tokens), 0)     AS cache_write_tokens,
            COALESCE(SUM(reasoning_tokens), 0)       AS reasoning_tokens,
            COALESCE(SUM(input_tokens + output_tokens +
                       cache_read_tokens + cache_write_tokens +
                       reasoning_tokens), 0)         AS total_tokens,
            COALESCE(SUM(cost), 0)                   AS cost,
            COUNT(cost)                              AS costed
        FROM usage
        WHERE 1=1
    """
    params: List[Any] = []
    if since:
        sql += " AND ts >= ?"
        params.append(since)
    if until:
        sql += " AND ts < ?"
        params.append(until)
    sql += " GROUP BY model ORDER BY cost DESC, total_tokens DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def by_day(
    conn: sqlite3.Connection,
    since: Optional[str] = None,
    until: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sql = """
        SELECT
            substr(ts, 1, 10)                        AS day,
            COALESCE(SUM(input_tokens + output_tokens +
                       cache_read_tokens + cache_write_tokens +
                       reasoning_tokens), 0)         AS total_tokens,
            COALESCE(SUM(cost), 0)                   AS cost,
            COUNT(*)                                 AS requests
        FROM usage
        WHERE 1=1
    """
    params: List[Any] = []
    if since:
        sql += " AND ts >= ?"
        params.append(since)
    if until:
        sql += " AND ts < ?"
        params.append(until)
    sql += " GROUP BY day ORDER BY day"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def distinct_sources(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute("SELECT DISTINCT source FROM usage ORDER BY source").fetchall()
    return [r[0] for r in rows]


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM usage").fetchone()[0]


def clear(conn: sqlite3.Connection) -> int:
    return conn.execute("DELETE FROM usage").rowcount


# --------------------------------------------------------------------------
# Meta key/value
# --------------------------------------------------------------------------

def get_meta(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
