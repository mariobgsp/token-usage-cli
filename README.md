# token-usage-cli

Track how many AI tokens you burn on this laptop — and exactly how much it
costs — straight from the logs your AI tools already write. No cloud, no
accounts, no telemetry: everything stays in a local SQLite database.

```
$ token-usage scan && token-usage show

┌────────────────────────────────────────────────────────────────────────────┐
│ Token Usage  ·  Aug 2026  ·  sources: hermes, opencode, pi, manual         │
└────────────────────────────────────────────────────────────────────────────┘

  Monthly budget
  cost     [████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░]    0.8%   $0.75 / $100.00
  tokens   [█████████████████████░░░░░░░░░░░░░░░░░░░░░]   40.1%   4.0M / 10.0M tok

  Models · by cost (top 5 of 8)
  deepseek-v4-flash                    4.01M tok   $0.75   [████████████████████████████░░] 100%   145 req
  nvidia/nemotron-3-ultra-550b        291.9K tok   $0.00   [██░░░░░░░░░░░░░░░░░░░░░░░░░░░░]   7%     1 req
  ...

  Daily usage · last 14 days
  Aug 07  [████████████████████░░░░░░░░░░░░░░░░░░░░]  1.9M tok  $0.12
  ...

  187 entries · 4.0M tokens (3.8M in / 1.0M out / 10.3M cache) · total $0.75
```

## What it tracks

It **auto-detects** the AI tools installed on your machine and imports their
usage records (idempotently — re-scanning never double counts):

| Source | Where it looks | What it gets |
| --- | --- | --- |
| **opencode** | `~/.local/share/opencode/opencode.db` | exact per-session cost + input/output/cache/reasoning tokens |
| **pi** | `~/.pi/agent/sessions/*.jsonl` | exact per-message tokens + cost, provider/model |
| **Hermes** | `~/.hermes/state.db` | aggregated tokens + estimated/actual cost per session |
| **Codex** | `~/.codex/sessions/*.jsonl` | per-message tokens (cost estimated from pricing table) |
| **Claude Code** | `~/.claude/projects/*.jsonl` | per-message tokens + `costUSD` (or estimated) |
| **manual** | `token-usage track ...` | whatever you tell it |

Gemini CLI stores its usage as protobuf blobs, so it is not currently
supported — log it manually with `track`.

## Install

Zero dependencies — Python 3.9+ stdlib only.

```bash
# from the repo
pip install -e .

# or just run without installing
python3 -m token_usage_cli scan
```

Then:

```bash
token-usage scan    # import everything your tools already recorded
token-usage show    # usage bars + cost dashboard
```

## Usage

```
token-usage scan [--source opencode,pi,hermes,codex,claude] [-v]
token-usage show [--period today|week|month|all] [--days N] [--top N]
token-usage summary [--period month] [--json]
token-usage track -m gpt-4o -i 5000 -o 1000 [--cache-read 2000] [--cost 0.05] [--note "..."]
token-usage config [--budget 100] [--token-budget 10000000] [--pricing "model:in:out"]
token-usage pricing [gpt-4o]
token-usage reset [-y]
```

### Commands

- **`scan`** — auto-import usage from every installed tool. Safe to run
  repeatedly; records are deduplicated on `(source, source_id)`.
- **`show`** (alias `dashboard`) — the main view: a cost usage bar and a token
  usage bar against your monthly budgets, plus per-model and per-day bars.
- **`summary`** — a scriptable plain-text/JSON snapshot.
- **`track`** — manually record usage (for tools without readable logs).
- **`config`** — set your monthly budgets and per-model pricing overrides.
- **`pricing`** — show the built-in reference pricing table.
- **`reset`** — wipe the local database.

### Budgets & pricing

Budgets drive the usage bars and live in
`~/.config/token-usage-cli/config.json`:

```bash
token-usage config --budget 50 --token-budget 20000000
token-usage config --pricing "my-local-model:0.5:1.5:0.1:0.5"
token-usage config --currency USD
```

When a source reports an exact cost (opencode, pi, Hermes, Claude Code with
`costUSD`) it is used verbatim. Otherwise the built-in reference pricing
table (USD per 1M tokens for GPT-4o/4.1/4.5/o3, Claude Opus/Sonnet/Haiku,
Gemini 2.x/3.x, DeepSeek, Llama, Qwen, Mistral…) fills the gap. Override any
model with `--pricing`.

## How it works

- Storage: `~/.local/share/token-usage-cli/usage.db` (SQLite)
  (override with `TOKEN_USAGE_DATA_DIR`)
- Config: `~/.config/token-usage-cli/config.json`
  (override with `TOKEN_USAGE_CONFIG`)
- Colorless output: `--no-color` or `NO_COLOR=1`; non-TTY output is
  automatically plain.

## Development

```bash
python3 -m unittest discover tests -v
```

## License

MIT — see [LICENSE](LICENSE).
