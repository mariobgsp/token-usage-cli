"""Unit tests for token-usage-cli (stdlib unittest, no deps)."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from token_usage_cli import config, db, pricing, utils
from token_usage_cli.sources.codex_source import CodexSource
from token_usage_cli.sources.hermes_source import HermesSource
from token_usage_cli.sources.opencode_source import OpenCodeSource
from token_usage_cli.sources.pi_source import PiSource


class UtilsTest(unittest.TestCase):
    def test_fmt_tokens(self):
        self.assertEqual(utils.fmt_tokens(999), "999")
        self.assertEqual(utils.fmt_tokens(1234), "1.2K")
        self.assertEqual(utils.fmt_tokens(4_000_000), "4.00M")
        self.assertEqual(utils.fmt_tokens(1.5e9), "1.50B")

    def test_fmt_usd(self):
        self.assertEqual(utils.fmt_usd(0.0008), "$0.0008")
        self.assertEqual(utils.fmt_usd(12.5), "$12.50")
        self.assertEqual(utils.fmt_usd(None), "n/a")
        self.assertEqual(utils.fmt_usd(0.0000002), "$2.000e-07")

    def test_parse_ts(self):
        self.assertEqual(utils.parse_ts(1_700_000_000).year, 2023)
        self.assertEqual(utils.parse_ts(1_700_000_000_000).year, 2023)  # ms
        self.assertEqual(utils.parse_ts(1_700_000_000_000_000).year, 2023)  # us
        iso = utils.parse_ts("2026-08-01T12:00:00Z")
        self.assertEqual(iso.strftime("%Y-%m-%d"), "2026-08-01")
        self.assertEqual(iso.tzinfo is not None, True)


class PricingTest(unittest.TestCase):
    def test_normalize_alias(self):
        self.assertEqual(pricing.normalize_model("claude-sonnet-4-20250514"),
                         "claude-sonnet-4")
        self.assertEqual(pricing.normalize_model("gpt-4o-2024-08-06"), "gpt-4o")
        self.assertEqual(pricing.normalize_model("deepseek/deepseek-chat"),
                         "deepseek-chat")

    def test_compute_cost(self):
        cost = pricing.compute_cost("gpt-4o", input_tokens=1_000_000,
                                    output_tokens=1_000_000)
        self.assertAlmostEqual(cost, 12.50, places=4)

    def test_compute_cost_unknown(self):
        self.assertIsNone(pricing.compute_cost("totally-unknown-model", 100, 100))

    def test_override(self):
        overrides = {"my-model": {"input": 1.0, "output": 2.0,
                                  "cache_read": 0, "cache_write": 0}}
        cost = pricing.compute_cost("my-model", 1_000_000, 1_000_000,
                                    overrides=overrides)
        self.assertAlmostEqual(cost, 3.0, places=4)


class DbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "usage.db"
        self.conn = db.connect(self.path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _row(self, i=1, cost=0.01):
        return dict(source="test", source_id=f"id-{i}", ts="2026-08-01T00:00:00+00:00",
                    model="gpt-4o", provider="test", input_tokens=1000,
                    output_tokens=500, cost=cost)

    def test_dedupe(self):
        r = self._row()
        self.assertTrue(db.insert_usage(self.conn, **r))
        self.assertFalse(db.insert_usage(self.conn, **r))  # same (source, source_id)
        self.assertEqual(db.count(self.conn), 1)

    def test_totals_and_range(self):
        db.insert_usage(self.conn, **self._row(1, 0.01))
        db.insert_usage(self.conn, **dict(self._row(2, 0.02),
                                          ts="2026-09-01T00:00:00+00:00"))
        t = db.totals(self.conn, "2026-08-01", "2026-09-01")
        self.assertEqual(t["entries"], 1)
        self.assertAlmostEqual(t["cost"], 0.01, places=6)
        self.assertEqual(t["total_tokens"], 1500)

    def test_by_model_and_day(self):
        db.insert_usage(self.conn, **self._row(1))
        db.insert_usage(self.conn, **dict(self._row(2), model="claude-sonnet-4"))
        models = db.by_model(self.conn)
        self.assertEqual(len(models), 2)
        days = db.by_day(self.conn)
        self.assertEqual(days[0]["day"], "2026-08-01")

    def test_clear(self):
        db.insert_usage(self.conn, **self._row())
        self.assertEqual(db.clear(self.conn), 1)
        self.assertEqual(db.count(self.conn), 0)


class OpenCodeSourceTest(unittest.TestCase):
    def test_parse_model(self):
        self.assertEqual(
            OpenCodeSource.parse_model(
                '{"id":"deepseek-v4-flash","providerID":"opencode-go","variant":"max"}'
            ),
            ("deepseek-v4-flash (max)", "opencode-go"),
        )
        self.assertEqual(
            OpenCodeSource.parse_model('{"id":"hy3","providerID":"openrouter"}'),
            ("openrouter/hy3", "openrouter"),
        )
        self.assertEqual(OpenCodeSource.parse_model("garbage"), ("garbage", "opencode"))

    def test_scan(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = Path(tmp.name) / "opencode.db"
        con = sqlite3.connect(db_path)
        con.executescript("""
            CREATE TABLE session (
                id TEXT, model TEXT, cost REAL, tokens_input INTEGER,
                tokens_output INTEGER, tokens_reasoning INTEGER,
                tokens_cache_read INTEGER, tokens_cache_write INTEGER,
                time_created INTEGER, project_id TEXT
            );
        """)
        con.execute(
            "INSERT INTO session VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("abc123", '{"id":"deepseek-v4-flash","providerID":"opencode-go"}',
             0.005, 41066, 2816, 14392, 300800, 0, 1786289826720, "p1"),
        )
        con.commit()
        con.close()

        src = OpenCodeSource(db_path=str(db_path))
        conn = db.connect(Path(tmp.name) / "usage.db")
        new, seen = src.scan(conn, {})
        self.assertEqual(seen, 1)
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["model"], "deepseek-v4-flash")
        self.assertEqual(new[0]["input_tokens"], 41066)
        self.assertEqual(new[0]["cost"], 0.005)
        self.assertEqual(new[0]["ts"].startswith("2026-08"), True)
        # idempotent
        new2, _ = src.scan(conn, {})
        self.assertEqual(len(new2), 0)
        conn.close()
        tmp.cleanup()


class PiSourceTest(unittest.TestCase):
    def test_scan(self):
        tmp = tempfile.TemporaryDirectory()
        sess = Path(tmp.name) / "sessions"
        sess.mkdir()
        (sess / "s1.jsonl").write_text(
            json.dumps({"type": "model_change", "provider": "opencode-go",
                        "modelId": "deepseek-v4-flash",
                        "timestamp": "2026-08-10T14:19:50Z"})
            + "\n"
            + json.dumps({
                "type": "message", "id": "msg-1",
                "timestamp": "2026-08-10T14:21:52Z",
                "message": {
                    "role": "assistant", "model": "deepseek-v4-flash",
                    "provider": "opencode-go",
                    "usage": {"input": 991, "output": 1105, "cacheRead": 2432,
                              "cacheWrite": 0, "reasoning": 887,
                              "cost": {"total": 0.0002274748}},
                },
            })
            + "\n"
        )
        src = PiSource(session_dir=str(sess))
        conn = db.connect(Path(tmp.name) / "usage.db")
        new, seen = src.scan(conn, {})
        self.assertEqual(seen, 1)
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["model"], "deepseek-v4-flash")
        self.assertEqual(new[0]["input_tokens"], 991)
        self.assertEqual(new[0]["output_tokens"], 1105)
        self.assertEqual(new[0]["cache_read_tokens"], 2432)
        self.assertEqual(new[0]["cost"], 0.0002274748)
        new2, _ = src.scan(conn, {})
        self.assertEqual(len(new2), 0)
        conn.close()
        tmp.cleanup()


class HermesSourceTest(unittest.TestCase):
    def test_scan(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = Path(tmp.name) / "state.db"
        con = sqlite3.connect(db_path)
        con.executescript("""
            CREATE TABLE session_model_usage (
                session_id TEXT, model TEXT, billing_provider TEXT,
                billing_base_url TEXT, billing_mode TEXT, task TEXT,
                api_call_count INTEGER, input_tokens INTEGER, output_tokens INTEGER,
                cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                reasoning_tokens INTEGER, estimated_cost_usd REAL,
                actual_cost_usd REAL, cost_status TEXT, cost_source TEXT,
                first_seen REAL, last_seen REAL
            );
        """)
        con.execute(
            "INSERT INTO session_model_usage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("sess1", "nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter",
             "", "", "", 32, 291878, 4238, 661504, 0, 1888,
             0.0, 0.1234, "estimated", "x", 1785421406.6, 1785422014.8),
        )
        con.commit()
        con.close()

        src = HermesSource(db_path=str(db_path))
        conn = db.connect(Path(tmp.name) / "usage.db")
        new, seen = src.scan(conn, {})
        self.assertEqual(seen, 1)
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["model"], "nvidia/nemotron-3-ultra-550b-a55b:free")
        self.assertEqual(new[0]["cost"], 0.1234)  # actual beats estimated
        self.assertEqual(new[0]["input_tokens"], 291878)
        conn.close()
        tmp.cleanup()


class CodexSourceTest(unittest.TestCase):
    def test_scan_modern_layout(self):
        tmp = tempfile.TemporaryDirectory()
        sess = Path(tmp.name) / "sessions"
        sess.mkdir()
        (sess / "r1.jsonl").write_text(
            json.dumps({
                "timestamp": "2026-08-01T10:00:00Z",
                "type": "response_item",
                "payload": {
                    "type": "message", "role": "assistant",
                    "model": "gpt-4.1",
                    "usage": {"input_tokens": 500, "output_tokens": 100,
                              "cache_read_input_tokens": 50,
                              "cache_creation_input_tokens": 10,
                              "total_tokens": 660},
                },
            })
            + "\n"
        )
        src = CodexSource(session_dir=str(sess))
        conn = db.connect(Path(tmp.name) / "usage.db")
        new, seen = src.scan(conn, {})
        self.assertEqual(seen, 1)
        self.assertEqual(new[0]["model"], "gpt-4.1")
        self.assertEqual(new[0]["input_tokens"], 500)
        # cost estimated: 500/1e6*2 + 100/1e6*8 + 50/1e6*0.5 + 10/1e6*2
        self.assertAlmostEqual(new[0]["cost"], 0.001 + 0.0008 + 0.000025 + 0.00002, places=8)
        conn.close()
        tmp.cleanup()


class ConfigTest(unittest.TestCase):
    def test_load_defaults_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["TOKEN_USAGE_CONFIG"] = str(Path(tmp) / "c.json")
            cfg = config.load_config()
            self.assertEqual(cfg["budget"], 100.0)
            cfg["budget"] = 42.0
            config.save_config(cfg)
            cfg2 = config.load_config()
            self.assertEqual(cfg2["budget"], 42.0)
            del os.environ["TOKEN_USAGE_CONFIG"]


if __name__ == "__main__":
    unittest.main()
