# CommunityLens

[![Checks](https://github.com/Angad7600123/communitylens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Angad7600123/communitylens-mcp/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-326c99)
![MCP stdio](https://img.shields.io/badge/MCP-stdio-087765)
![Alpha](https://img.shields.io/badge/status-alpha-b16a16)

CommunityLens is a read-only [Model Context Protocol](https://modelcontextprotocol.io/) server for investigating changes in GitHub issue volume. Compare two periods, test a different filter on the same data, and open the reports behind each count.

[Quickstart](#quickstart) · [Connect to Codex](docs/TOOLS.md#register-the-server) · [Tool reference](docs/TOOLS.md) · [Development](CONTRIBUTING.md)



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


## Development

Run the [test suite and packaging checks](CONTRIBUTING.md#local-checks) locally. CI runs on Linux and Windows without live GitHub queries. For architecture and failure handling, see the [engineering guide](docs/ARCHITECTURE.md). Please use [private reporting](SECURITY.md) for security issues.
