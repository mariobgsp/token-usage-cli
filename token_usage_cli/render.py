"""Terminal rendering: usage bars, per-model table, dashboard, summary.

Everything here is pure text; colors are applied through utils.P which
honors --no-color / NO_COLOR / non-TTY stdout.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Dict, List

from token_usage_cli import utils

BAR_BLOCK = "█"
BAR_EMPTY = "░"

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def usage_bar(frac: float, width: int = 34) -> str:
    """Color-coded budget bar: green < 60%, yellow < 85%, red >= 85%."""
    frac = max(0.0, min(1.0, frac))
    filled = int(round(frac * width))
    body = BAR_BLOCK * filled + BAR_EMPTY * (width - filled)
    if frac < 0.60:
        return utils.P.green(body)
    if frac < 0.85:
        return utils.P.yellow(body)
    return utils.P.red(body)


def share_bar(frac: float, width: int = 28, color="cyan") -> str:
    frac = max(0.0, min(1.0, frac))
    filled = int(round(frac * width))
    if frac > 0 and filled == 0:
        filled = 1  # any usage deserves at least one block
    body = BAR_BLOCK * filled + BAR_EMPTY * (width - filled)
    return getattr(utils.P, color)(body)


def _pad(s: str, width: int) -> str:
    visible = len(_ANSI_RE.sub("", s))  # measure without escape codes
    if visible >= width:
        return s
    return s + " " * (width - visible)


def _pct(frac: float) -> str:
    """Percentage colored by utilization: green < 60%, yellow < 85%, red >= 85%."""
    text = f"{frac * 100:5.1f}%"
    if frac < 0.60:
        return utils.P.bright_green(utils.P.bold(text))
    if frac < 0.85:
        return utils.P.bright_yellow(utils.P.bold(text))
    return utils.P.bright_red(utils.P.bold(text))


def _hue_bar(frac: float, width: int = 28, index: int = 0) -> str:
    frac = max(0.0, min(1.0, frac))
    filled = int(round(frac * width))
    if frac > 0 and filled == 0:
        filled = 1  # any usage deserves at least one block
    body = BAR_BLOCK * filled + BAR_EMPTY * (width - filled)
    return utils.P.hue(index, body)


def period_label(period: str, since: _dt.datetime, until: _dt.datetime) -> str:
    if period == "today":
        return f"today ({since.strftime('%b %d')})"
    if period == "week":
        return "last 7 days"
    if period == "all":
        return "all time"
    return utils.month_label(since)


def render_dashboard(
    totals: Dict[str, Any],
    models: List[Dict[str, Any]],
    days: List[Dict[str, Any]],
    *,
    config: Dict[str, Any],
    period: str,
    since: _dt.datetime,
    until: _dt.datetime,
    sources: List[str],
) -> str:
    P = utils.P
    cur = config.get("currency", "USD")
    budget = float(config.get("budget", 100.0) or 0)
    token_budget = int(config.get("token_budget", 10_000_000) or 0)
    top_n = int(config.get("top_n", 8))

    lines: List[str] = []
    width = utils.term_width()

    # Header — bright cyan frame, yellow period, green sources
    label = period_label(period, since, until)
    header = f" {P.bold(P.bright_yellow('Token Usage'))}  ·  {P.bright_white(label)} "
    if sources:
        header += f" ·  sources: {P.bright_green(', '.join(sources))} "
    lines.append("")
    lines.append(P.bright_cyan("┌" + "─" * (width - 2) + "┐"))
    lines.append(P.bright_cyan("│") + _pad(header, width - 2) + P.bright_cyan("│"))
    lines.append(P.bright_cyan("└" + "─" * (width - 2) + "┘"))

    # Budget bars
    cost = totals["cost"] or 0.0
    total_tok = totals["total_tokens"] or 0
    cost_frac = cost / budget if budget else 0.0
    tok_frac = total_tok / token_budget if token_budget else 0.0

    lines.append("")
    lines.append(P.bold(P.bright_yellow("  ◆ Monthly budget")))
    bar_w = width - 46
    cost_bar = usage_bar(cost_frac, bar_w)
    tok_bar = usage_bar(tok_frac, bar_w)
    lines.append(
        f"  {_pad(P.bright_green(P.bold('cost')), 8)} {cost_bar} "
        f"{_pct(cost_frac)}  "
        f"{P.bright_white(utils.fmt_usd(cost, cur))} / {P.gray(utils.fmt_usd(budget, cur))}"
    )
    lines.append(
        f"  {_pad(P.bright_blue(P.bold('tokens')), 8)} {tok_bar} "
        f"{_pct(tok_frac)}  "
        f"{P.bright_white(utils.fmt_tokens(total_tok))} / {P.gray(utils.fmt_tokens(token_budget))} tok"
    )

    # Per-model rows — hue-cycled bars
    lines.append("")
    lines.append(P.bold(P.bright_magenta(
        f"  ◆ Models · by cost (top {min(top_n, len(models))} of {len(models)})")))
    if not models:
        lines.append(P.gray("  (no usage recorded yet — run `token-usage scan`)"))
    else:
        max_tokens = max((m["total_tokens"] for m in models), default=1) or 1
        name_w = max(16, min(30, width - 72))
        for rank, m in enumerate(models[:top_n]):
            name = utils.truncate(m["model"], name_w)
            name_col = P.bright_white if m["cost"] else P.gray
            bar = _hue_bar(m["total_tokens"] / max_tokens, width - 64, rank)
            share = m["total_tokens"] / total_tok if total_tok else 0.0
            cost_str = utils.fmt_usd(m["cost"], cur) if m["costed"] else "n/a"
            cost_col = P.bright_green(P.bold(cost_str)) if m["cost"] else P.gray(cost_str)
            reqs = str(m["requests"]) + " req"
            lines.append(
                f"  {_pad(name_col(name), name_w)} "
                f"{_pad(P.bright_cyan(utils.fmt_tokens(m['total_tokens']) + ' tok'), 12)} "
                f"{_pad(cost_col, 11)} {bar} "
                f"{P.hue(rank, f'{share * 100:4.1f}%')}  {P.dim(reqs)}"
            )

    # Daily chart — blue/green bars
    if days:
        lines.append("")
        lines.append(P.bold(P.bright_cyan("  ◆ Daily usage · last 14 days")))
        last14 = days[-14:]
        max_day = max((d["total_tokens"] for d in last14), default=1) or 1
        bar_w = width - 42
        for d in last14:
            frac = d["total_tokens"] / max_day
            bar = _hue_bar(frac, bar_w, 7)
            dt = _dt.date.fromisoformat(d["day"])
            cost_str = utils.fmt_usd(d["cost"], cur)
            cost_col = P.bright_green(cost_str) if d["cost"] else P.gray(cost_str)
            lines.append(
                f"  {_pad(P.bright_white(utils.day_label(dt)), 8)} {bar} "
                f"{P.bright_cyan(utils.fmt_tokens(d['total_tokens']) + ' tok')}  "
                f"{cost_col}"
            )

    # Footer
    lines.append("")
    uncosted = totals.get("uncosted", 0)
    footer = (
        f"  {P.bright_white(totals['entries'])} entries · "
        f"{P.bright_cyan(utils.fmt_tokens(total_tok))} tokens "
        f"({utils.fmt_tokens(totals['input_tokens'])} in / "
        f"{utils.fmt_tokens(totals['output_tokens'])} out / "
        f"{utils.fmt_tokens(totals['cache_read_tokens'])} cache) · "
        f"total {P.bright_yellow(P.bold(utils.fmt_usd(cost, cur)))}"
    )
    if uncosted:
        footer += f" · {P.yellow(f'{uncosted} entries without cost')}"
    lines.append(P.gray(footer))
    legend = (
        f"  {P.gray('budget bar:')} {P.green(BAR_BLOCK * 2)}{P.gray('<60%')}  "
        f"{P.yellow(BAR_BLOCK * 2)}{P.gray('<85%')}  "
        f"{P.red(BAR_BLOCK * 2)}{P.gray('≥85%')}  "
        f"{P.gray('model bars: rank-cycled hue')}"
    )
    lines.append(legend)
    lines.append("")
    return "\n".join(lines)


def render_summary(
    totals: Dict[str, Any],
    models: List[Dict[str, Any]],
    *,
    config: Dict[str, Any],
    period: str,
    since: _dt.datetime,
    until: _dt.datetime,
) -> str:
    cur = config.get("currency", "USD")
    lines = [
        f"period: {period_label(period, since, until)}",
        f"entries: {totals['entries']}",
        f"models: {totals['models']}",
        f"input_tokens: {totals['input_tokens']}",
        f"output_tokens: {totals['output_tokens']}",
        f"cache_read_tokens: {totals['cache_read_tokens']}",
        f"cache_write_tokens: {totals['cache_write_tokens']}",
        f"reasoning_tokens: {totals['reasoning_tokens']}",
        f"total_tokens: {totals['total_tokens']}",
        f"cost_{cur.lower()}: {totals['cost']:.8f}",
    ]
    if models:
        top = models[0]
        lines.append(f"top_model: {top['model']}")
        lines.append(f"top_model_cost_{cur.lower()}: {top['cost']:.8f}")
        lines.append(f"top_model_tokens: {top['total_tokens']}")
    return "\n".join(lines)


def render_pricing_table(config: Dict[str, Any], only: str = "") -> str:
    P = utils.P
    rows = pricing_rows(config)
    lines = [P.bold(f"{'model':<32} {'input $':>10} {'output $':>10} {'cache r $':>10} {'cache w $':>10}")]
    lines.append("─" * 74)
    for name, price in rows:
        if only and only not in name:
            continue
        lines.append(
            f"{name:<32} {price['input']:>10.2f} {price['output']:>10.2f} "
            f"{price['cache_read']:>10.2f} {price['cache_write']:>10.2f}"
        )
    if not only:
        lines.append("")
        lines.append(P.gray("Prices are USD per 1M tokens (reference). Override with:"))
        lines.append(P.gray('  token-usage config --pricing "model:input:output[:cache_read[:cache_write]]"'))
    return "\n".join(lines)


def pricing_rows(config: Dict[str, Any]) -> List:
    from token_usage_cli.pricing import pricing_table

    return pricing_table(config.get("pricing") or {})
