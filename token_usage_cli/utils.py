"""Formatting, ANSI color and time helpers (stdlib only)."""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import sys
from typing import Optional

RESET = "\x1b[0m"
# BOLD/DIM are bare SGR codes — paint() wraps them in "\x1b[{code}m".
BOLD = "1"
DIM = "2"

# 256-color palette indexes used by :func:`color` shortcuts.
_RED = "31"
_GREEN = "32"
_YELLOW = "33"
_BLUE = "34"
_MAGENTA = "35"
_CYAN = "36"
_WHITE = "37"
_GRAY = "90"
_BRIGHT_RED = "91"
_BRIGHT_GREEN = "92"
_BRIGHT_YELLOW = "93"
_BRIGHT_BLUE = "94"
_BRIGHT_MAGENTA = "95"
_BRIGHT_CYAN = "96"
_BRIGHT_WHITE = "97"


class Palette:
    """Namespace of color helpers that respect a global --no-color flag."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def paint(self, code: str, text: str) -> str:
        if not self.enabled:
            return text
        return f"\x1b[{code}m{text}{RESET}"

    def red(self, t: str) -> str:
        return self.paint(_RED, t)

    def green(self, t: str) -> str:
        return self.paint(_GREEN, t)

    def yellow(self, t: str) -> str:
        return self.paint(_YELLOW, t)

    def blue(self, t: str) -> str:
        return self.paint(_BLUE, t)

    def magenta(self, t: str) -> str:
        return self.paint(_MAGENTA, t)

    def cyan(self, t: str) -> str:
        return self.paint(_CYAN, t)

    def white(self, t: str) -> str:
        return self.paint(_WHITE, t)

    def gray(self, t: str) -> str:
        return self.paint(_GRAY, t)

    def bright_red(self, t: str) -> str:
        return self.paint(_BRIGHT_RED, t)

    def bright_green(self, t: str) -> str:
        return self.paint(_BRIGHT_GREEN, t)

    def bright_yellow(self, t: str) -> str:
        return self.paint(_BRIGHT_YELLOW, t)

    def bright_cyan(self, t: str) -> str:
        return self.paint(_BRIGHT_CYAN, t)

    def bright_blue(self, t: str) -> str:
        return self.paint(_BRIGHT_BLUE, t)

    def bright_magenta(self, t: str) -> str:
        return self.paint(_BRIGHT_MAGENTA, t)

    def bright_white(self, t: str) -> str:
        return self.paint(_BRIGHT_WHITE, t)

    # Vivid 256-color palette for cycling through ranked items.
    _HUE_256 = [196, 214, 220, 118, 48, 51, 45, 39, 93, 201, 213]

    def hue(self, index: int, t: str) -> str:
        """Color text with a vivid 256-color hue (red→orange→yellow→green→teal→blue→purple→pink)."""
        if not self.enabled:
            return t
        code = self._HUE_256[index % len(self._HUE_256)]
        return f"\x1b[38;5;{code}m{t}{RESET}"

    def bold(self, t: str) -> str:
        return self.paint(BOLD, t)

    def dim(self, t: str) -> str:
        return self.paint(DIM, t)


P = Palette(enabled=not os.environ.get("NO_COLOR") and sys.stdout.isatty())


def fmt_tokens(n: float) -> str:
    """Format a token count compactly: 1234 -> '1.2K', 4_000_000 -> '4.00M'."""
    if n >= 1e9:
        return f"{n / 1e9:.2f}B"
    if n >= 1e6:
        return f"{n / 1e6:.2f}M"
    if n >= 1e3:
        return f"{n / 1e3:.1f}K"
    return f"{int(round(n))}"


def fmt_usd(x: Optional[float], currency: str = "USD") -> str:
    """Format a USD amount with sensible precision for tiny AI bills."""
    if x is None:
        return "n/a"
    symbol = "$" if currency.upper() == "USD" else f"{currency} "
    if x == 0:
        return f"{symbol}0.00"
    ax = abs(x)
    if ax >= 1:
        return f"{symbol}{x:,.2f}"
    if ax >= 0.001:
        return f"{symbol}{x:,.4f}".rstrip("0").rstrip(".")
    if ax >= 0.00001:
        return f"{symbol}{x:,.6f}".rstrip("0").rstrip(".")
    return f"{symbol}{x:.3e}"


def parse_ts(v) -> _dt.datetime:
    """Parse a timestamp from epoch seconds, epoch ms, epoch us or ISO-8601.

    Returns a timezone-aware UTC datetime.
    """
    if isinstance(v, bool):
        raise ValueError(f"cannot parse timestamp: {v!r}")
    if isinstance(v, (int, float)):
        v = float(v)
        if v > 1e14:  # microseconds
            v /= 1e6
        elif v > 1e11:  # milliseconds
            v /= 1e3
        return _dt.datetime.fromtimestamp(v, tz=_dt.timezone.utc)
    if isinstance(v, str):
        s = v.strip().replace("Z", "+00:00")
        return _dt.datetime.fromisoformat(s).astimezone(_dt.timezone.utc)
    raise ValueError(f"cannot parse timestamp: {v!r}")


def now_utc() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def iso(dt: _dt.datetime) -> str:
    """Canonical ISO-8601 UTC string used for lexicographic range queries."""
    return dt.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def month_label(dt: _dt.datetime) -> str:
    return dt.strftime("%b %Y")


def day_label(dt: _dt.datetime) -> str:
    return dt.strftime("%b %d")


def term_width() -> int:
    try:
        w = shutil.get_terminal_size((100, 24)).columns
    except Exception:  # pragma: no cover
        w = 100
    return max(60, min(w, 140))


def truncate(s: str, width: int) -> str:
    if len(s) <= width:
        return s
    return s[: max(0, width - 1)] + "…"
