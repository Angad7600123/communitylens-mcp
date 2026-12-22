# CommunityLens

[![Checks](https://github.com/Angad7600123/communitylens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Angad7600123/communitylens-mcp/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-326c99)
![MCP stdio](https://img.shields.io/badge/MCP-stdio-087765)
![Alpha](https://img.shields.io/badge/status-alpha-b16a16)

CommunityLens is a read-only [Model Context Protocol](https://modelcontextprotocol.io/) server for investigating changes in GitHub issue volume. Compare two periods, test a different filter on the same data, and open the reports behind each count.

[Quickstart](#quickstart) · [Connect to Codex](docs/TOOLS.md#register-the-server) · [Tool reference](docs/TOOLS.md) · [Development](CONTRIBUTING.md)

## Did issue volume really double?

> Compare the two weeks in the saved GitHub CLI sample. Does the increase hold if we exclude suspected spam? Which bug reports should I read?

![Weekly GitHub CLI issues rose from 17 to 35. Excluding 18 reports labeled suspected-spam leaves 17 each week. The number labeled bug rose from 2 to 8.](docs/issue-volume.svg)

The raw count rose **106%**. All 18 reports labeled `suspected-spam` came in the second week. Setting those aside leaves **17 issues in each week**, while reports labeled `bug` rose **from 2 to 8**. Two of those reports concern [skill updates](https://github.com/cli/cli/issues/13370) and [skill discovery](https://github.com/cli/cli/issues/13372).

A label can be wrong. Run the comparison again with no exclusions to check the assumption. These counts describe reports and cannot establish how many distinct defects or affected users there were.

The [bundled sample](src/communitylens/adapters/cli_sample.json) contains public issue numbers and membership in two label groups for May 1–14, 2026 UTC. Labels reflect the capture date. For an interactive version, open [CommunityLens-demo.html](CommunityLens-demo.html) locally after cloning. It works offline except for links to GitHub.

## Quickstart

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git, then run these commands in a terminal.

```sh
git clone https://github.com/Angad7600123/communitylens-mcp.git
cd communitylens-mcp
uv sync --locked --python 3.12
uv run --locked python scripts/smoke.py
```

The smoke test starts a local MCP client and server, discovers all three tools, changes a filter, checks the evidence and exits. Look for **MCP stdio checks passed**. After installation this example needs no network, API key or AI subscription.

### Connect an assistant

Configure a local MCP host to start the installed server over standard input and output. From the repository root you can launch it with this command.

```sh
uv run --locked communitylens
```

The server waits for protocol messages. For a working host configuration, follow the [Codex instructions for Windows, macOS and Linux](docs/TOOLS.md#register-the-server) or use the [generic stdio example](docs/TOOLS.md#local-host-configuration).

Try asking your assistant to list the eight bug reports in the second week, three at a time. Then ask it to open the first report. The saved example supplies the source link. A live capture also includes the title, status and a short excerpt.

## Three tools

| Tool | Question it answers | What it returns |
| --- | --- | --- |
| `compare_issue_periods` | Did reports increase? | Raw and filtered counts, bug share, changes, coverage and a reusable view |
| `list_reports` | Which reports contributed? | Paginated issues, source links and exclusion reasons |
| `get_issue_details` | What did this report say? | Saved fields for one issue and a link when available |

A **snapshot** fixes the captured records. A **view** pairs that snapshot with the exclusion rules. Pass the returned view to follow-up calls to keep both fixed. For a different comparison, reuse the snapshot ID and supply new exclusions. Only an explicit live capture contacts GitHub.

[Follow the five-call walkthrough →](docs/TOOLS.md#a-five-call-walkthrough)

## Live GitHub data

Live mode is opt-in. Run this check to fetch the two historical GitHub CLI weeks from the public REST API and save a local snapshot.

```sh
uv run --locked python scripts/smoke.py --live
```

To enable live calls in an assistant, set `COMMUNITYLENS_LIVE=1` in the server process environment. Ask for `source=github` and one of `cli/cli`, `ollama/ollama`, `openai/codex` or `microsoft/vscode`. The default live comparison uses the last seven complete UTC days and the preceding seven.

- **Coverage.** A capture has a 25-second deadline and a nine-request budget. If either period is incomplete, the server withholds changes. An unavailable period has null counts. A successful empty search has zero.
- **Storage.** Live snapshots include public issue excerpts. The server defaults to `~/.communitylens`. Test scripts default to `.communitylens/` in the checkout. Set `COMMUNITYLENS_HOME` to the same directory for cross-process replay.
- **Retention.** New live snapshots expire for replay after 30 days by default. Removing expired rows is a separate [local cleanup step](docs/TOOLS.md#retention-and-recovery).
- **Access.** The server uses anonymous public requests and has no tools for creating, editing or deleting GitHub issues. Results sent to an assistant are subject to that host's data handling.

## How it works

```mermaid
flowchart LR
    A[AI assistant] <-->|MCP over stdio| B[CommunityLens]
    B --> C[Compare and filter]
    C --> D[Bundled examples]
    C --> E[(SQLite snapshots)]
    F[Public GitHub Issues] -->|Explicit capture| E
```

Python calculates every count. The assistant explains the result. The default sample, a synthetic test dataset and live GitHub captures all use the same [analytics functions](src/communitylens/analytics.py).

## Development

Run the [test suite and packaging checks](CONTRIBUTING.md#local-checks) locally. CI runs on Linux and Windows without live GitHub queries. For architecture and failure handling, see the [engineering guide](docs/ARCHITECTURE.md). Please use [private reporting](SECURITY.md) for security issues.
