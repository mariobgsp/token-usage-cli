"""Command-line interface for token-usage-cli."""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

from token_usage_cli import __version__, config as config_mod, db
from token_usage_cli import pricing as pricing_mod
from token_usage_cli import render, utils
from token_usage_cli.sources import ALL_SOURCES, build_sources

PROG = "token-usage"


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------

def period_range(period: str, days: Optional[int]) -> Tuple[_dt.datetime, _dt.datetime]:
    """Return (since, until) datetimes (UTC) for a period."""
    now = utils.now_utc()
    if days:
        return now - _dt.timedelta(days=days), now
    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, now
    if period == "week":
        return now - _dt.timedelta(days=7), now
    if period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, now
    if period == "all":
        return _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc), now
    raise ValueError(f"unknown period: {period}")


def _iso(dt: _dt.datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_track(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    conn = db.connect()
    model = args.model.strip()
    cost = args.cost
    if cost is None:
        cost = pricing_mod.compute_cost(
            model,
            args.input,
            args.output,
            args.cache_read,
            args.cache_write,
            cfg.get("pricing"),
        )
        if cost is None:
            print(
                f"warning: no price known for '{model}' — cost left unrecorded. "
                "Pass --cost or add pricing: token-usage config --pricing "
                f'"{model}:INPUT:OUTPUT"',
                file=sys.stderr,
            )
    ts = args.ts or utils.now_utc()
    if isinstance(ts, str):
        ts = utils.parse_ts(ts)
    rec = {
        "source_id": f"manual:{utils.now_utc().timestamp():.6f}:{model}",
        "ts": _iso(ts),
        "model": model,
        "provider": args.provider or "manual",
        "input_tokens": args.input,
        "output_tokens": args.output,
        "cache_read_tokens": args.cache_read,
        "cache_write_tokens": args.cache_write,
        "reasoning_tokens": args.reasoning,
        "cost": cost,
        "note": args.note or "",
    }
    db.insert_usage(conn, source="manual", **rec)
    conn.commit()
    conn.close()
    print(f"recorded: {rec['ts']}  {model}  "
          f"{utils.fmt_tokens(args.input)} in / {utils.fmt_tokens(args.output)} out  "
          f"cost={utils.fmt_usd(cost, cfg.get('currency', 'USD'))}")
    if args.note:
        print(f"note: {args.note}")
    return 0


def cmd_scan(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    conn = db.connect()
    names = args.source.split(",") if args.source else list(ALL_SOURCES)
    sources = build_sources(names)
    total_new = 0
    total_seen = 0
    for src in sources:
        data = src.find_data()
        if not data:
            print(f"{src.name:<9} not found ({src.description.split(' (')[0]}) — skipped")
            continue
        try:
            new, seen = src.scan(conn, cfg, verbose=args.verbose)
        except Exception as exc:  # never let one source kill the scan
            print(f"{src.name:<9} scan failed: {exc}", file=sys.stderr)
            continue
        conn.commit()
        total_new += len(new)
        total_seen += seen
        print(f"{src.name:<9} {data}  ·  {seen} records seen, {len(new)} imported")
    conn.close()
    print(f"done: {total_new} new usage records imported ({total_seen} seen)")
    return 0


def cmd_show(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    since, until = period_range(args.period, args.days)
    conn = db.connect()
    totals = db.totals(conn, _iso(since), _iso(until))
    models = db.by_model(conn, _iso(since), _iso(until))
    days = db.by_day(conn, _iso(since), _iso(until))
    sources = db.distinct_sources(conn)
    conn.close()

    cfg = dict(cfg)
    if args.top:
        cfg["top_n"] = args.top
    text = render.render_dashboard(
        totals, models, days, config=cfg, period=args.period,
        since=since, until=until, sources=sources,
    )
    print(text)
    return 0


def cmd_summary(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    since, until = period_range(args.period, args.days)
    conn = db.connect()
    totals = db.totals(conn, _iso(since), _iso(until))
    models = db.by_model(conn, _iso(since), _iso(until))
    conn.close()

    if args.json:
        payload = {
            "period": args.period,
            "since": _iso(since),
            "until": _iso(until),
            **totals,
        }
        if models:
            payload["top_model"] = models[0]
        print(json.dumps(payload, indent=2))
    else:
        print(render.render_summary(totals, models, config=cfg, period=args.period,
                                    since=since, until=until))
    return 0


def cmd_config(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    changed = False
    if args.budget is not None:
        cfg["budget"] = args.budget
        changed = True
    if args.token_budget is not None:
        cfg["token_budget"] = args.token_budget
        changed = True
    if args.currency:
        cfg["currency"] = args.currency.upper()
        changed = True
    if args.pricing:
        pricing = dict(cfg.get("pricing") or {})
        for spec in args.pricing:
            parts = spec.split(":")
            if len(parts) < 3:
                print(f"invalid pricing spec: '{spec}' (need model:input:output)",
                      file=sys.stderr)
                return 2
            model, inp, out = parts[0], float(parts[1]), float(parts[2])
            cr = float(parts[3]) if len(parts) > 3 else 0.0
            cw = float(parts[4]) if len(parts) > 4 else cr
            pricing[model] = {"input": inp, "output": out,
                              "cache_read": cr, "cache_write": cw}
        cfg["pricing"] = pricing
        changed = True
    if args.unset_pricing:
        pricing = dict(cfg.get("pricing") or {})
        for model in args.unset_pricing:
            pricing.pop(model, None)
        cfg["pricing"] = pricing
        changed = True

    if changed:
        path = config_mod.save_config(cfg)
        print(f"saved config → {path}")
    else:
        print(json.dumps(cfg, indent=2, sort_keys=True))
    return 0


def cmd_pricing(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    print(render.render_pricing_table(cfg, args.model or ""))
    return 0


def cmd_reset(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    conn = db.connect()
    n = db.count(conn)
    if n == 0:
        print("nothing to reset (database is empty)")
        conn.close()
        return 0
    if not args.yes:
        ans = input(f"delete all {n} usage records? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("aborted")
            conn.close()
            return 1
    removed = db.clear(conn)
    conn.commit()
    conn.close()
    print(f"reset: removed {removed} usage records")
    return 0


def cmd_version(args: argparse.Namespace, cfg: Dict[str, Any]) -> int:
    print(f"{PROG} {__version__}")
    return 0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Track AI token usage and spend from local tool logs "
                    "(opencode, pi, Hermes, Codex, Claude Code, manual) "
                    "with usage bars and cost.",
        epilog="examples:\n"
               "  token-usage scan\n"
               "  token-usage show\n"
               "  token-usage track -m gpt-4o -i 5000 -o 1000 --cost 0.05\n"
               "  token-usage summary --period month --json\n"
               "  token-usage config --budget 50 --token-budget 20000000",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--no-color", action="store_true",
                       help=argparse.SUPPRESS)

    p = sub.add_parser("track", help="manually record a usage entry")
    _add_common(p)
    p.add_argument("-m", "--model", required=True, help="model name, e.g. gpt-4o")
    p.add_argument("--provider", default="", help="provider label (default: manual)")
    p.add_argument("-i", "--input", type=int, default=0, help="input tokens")
    p.add_argument("-o", "--output", type=int, default=0, help="output tokens")
    p.add_argument("--cache-read", type=int, default=0, help="cache read tokens")
    p.add_argument("--cache-write", type=int, default=0, help="cache write tokens")
    p.add_argument("--reasoning", type=int, default=0, help="reasoning tokens")
    p.add_argument("--cost", type=float, default=None,
                   help="cost in USD (default: estimated from pricing table)")
    p.add_argument("--ts", default=None, help="ISO timestamp (default: now)")
    p.add_argument("--note", default="", help="optional note")
    p.set_defaults(func=cmd_track)

    p = sub.add_parser("scan", help="auto-import usage from installed tools")
    _add_common(p)
    p.add_argument("--source", default=None,
                   help=f"comma-separated sources: {', '.join(ALL_SOURCES)} (default: all)")
    p.add_argument("-v", "--verbose", action="store_true", help="list every imported record")
    p.set_defaults(func=cmd_scan)

    for name in ("show", "dashboard"):
        p = sub.add_parser(name, help="show usage bars and cost dashboard")
        _add_common(p)
        p.add_argument("--period", choices=["today", "week", "month", "all"],
                       default="month", help="reporting period (default: month)")
        p.add_argument("--days", type=int, default=None,
                       help="last N days instead of a period")
        p.add_argument("--top", type=int, default=None, help="number of models to list")
        p.set_defaults(func=cmd_show)

    p = sub.add_parser("summary", help="plain-text or JSON summary")
    _add_common(p)
    p.add_argument("--period", choices=["today", "week", "month", "all"],
                   default="month")
    p.add_argument("--days", type=int, default=None)
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("config", help="view or update configuration")
    _add_common(p)
    p.add_argument("--budget", type=float, default=None, help="monthly cost budget (USD)")
    p.add_argument("--token-budget", type=int, default=None, help="monthly token budget")
    p.add_argument("--currency", default=None, help="display currency label (e.g. USD)")
    p.add_argument("--pricing", action="append", default=None,
                   metavar="MODEL:IN:OUT[:CACHE_READ[:CACHE_WRITE]]",
                   help="set per-model pricing (repeatable)")
    p.add_argument("--unset-pricing", action="append", default=None,
                   metavar="MODEL", help="remove a pricing override (repeatable)")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("pricing", help="show the model pricing table")
    _add_common(p)
    p.add_argument("model", nargs="?", default="", help="filter by model name substring")
    p.set_defaults(func=cmd_pricing)

    p = sub.add_parser("reset", help="delete all usage records")
    _add_common(p)
    p.add_argument("--yes", "-y", action="store_true", help="skip confirmation")
    p.set_defaults(func=cmd_reset)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.no_color:
        utils.P.enabled = False
    cfg = config_mod.load_config()
    try:
        return args.func(args, cfg)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
