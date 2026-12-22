# Development guide

CommunityLens is maintained by the repository owner. Bug reports and reproducible examples are welcome through [GitHub Issues](https://github.com/Angad7600123/communitylens-mcp/issues). For sensitive findings, use [private reporting](SECURITY.md).

## Local checks

From the repository root, use Python 3.12 through [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked --python 3.12
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
uv run --locked python scripts/smoke.py
uv build --wheel
```

Tests use fixed fixtures, simulated HTTP responses and temporary SQLite files. The smoke script opens an MCP session using a local subprocess. Live GitHub data can change, so CI never requires a successful public issue search.

## Integration checks

| Command after `uv run --locked python` | What it checks |
| --- | --- |
| `scripts/verify.py` | 100 warm local calls, response sizes and p95 latency. Timing depends on the machine. |
| `scripts/verify.py --live` | Also captures two public Ollama windows and replays them in a second process with live mode disabled. |
| `scripts/codex_check.py` | Discovery, filters, pagination and issue detail through a registered Codex app-server. |
| `scripts/codex_check.py --live` | Also captures public GitHub CLI issues through Codex with live mode enabled. |

Use a [registered Codex server](docs/TOOLS.md#register-the-server) only for the last two checks. The app-server protocol is experimental. The script runs tool calls without asking a model to interpret results.

## Review checklist

- Add regression tests for changes to filters, snapshot compatibility or source handling.
- Keep examples reproducible without keys, live API access or private files.
- Preserve null results for unavailable windows and withhold trends on incomplete data.
- Keep local configuration, logs, live captures and identifying data out of commits.
- Update the [tool reference](docs/TOOLS.md) when the contract changes.
