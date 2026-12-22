# CommunityLens tool guide

## Try it in Codex

After registering the server as `communitylens`, try these prompts in a fresh local chat. The first three work offline. The fourth requires live mode.

1. “Use CommunityLens on the saved GitHub CLI example. Did issue volume double? Show the raw counts, exclusions, bug share and limitations.”
2. “Keep the same snapshot. Include the flagged reports again. What changed?”
3. “Go back to the original filtered view. List the current bug reports three at a time and give me the links. Can you tell if issue 13370 is fixed from the saved sample?”
4. “Now use live CommunityLens for cli/cli with two seven-day periods ending May 14, 2026 UTC. Check coverage and inspect issue 13370. Give me the snapshot ID.”

### Register the server

Run [the quickstart](../README.md#quickstart) first. The commands below register the server in Codex for your user account and launch Python in isolated mode. They use absolute paths to the interpreter and the snapshot directory. Run them from the checkout. Leave `COMMUNITYLENS_LIVE=0` for offline use or change it to `1` for public queries.

**Windows · PowerShell**

```powershell
$python = (Resolve-Path '.venv\Scripts\python.exe').Path
$data = Join-Path (Get-Location) '.communitylens'
codex mcp add communitylens --env "COMMUNITYLENS_HOME=$data" --env COMMUNITYLENS_LIVE=0 -- $python -I -m communitylens.server
codex mcp get communitylens
& $python scripts/codex_check.py
```

**macOS and Linux · shell**

```sh
codex mcp add communitylens --env "COMMUNITYLENS_HOME=$PWD/.communitylens" --env COMMUNITYLENS_LIVE=0 -- "$PWD/.venv/bin/python" -I -m communitylens.server
codex mcp get communitylens
.venv/bin/python scripts/codex_check.py
```

The check uses the experimental Codex app-server interface. It verifies discovery and tool calls without a model turn. If the installed CLI lacks that interface, use the SDK smoke test and the prompts above. For live verification, append `--live` to the check when the server is registered with live mode enabled.

The [Codex MCP guide](https://developers.openai.com/codex/mcp) describes stdio setup. Set live to 0 during registration for a fixture-only network policy. Existing snapshots still replay without network. To remove just the registration run `codex mcp remove communitylens`. Moving or renaming this checkout requires updating the absolute paths. If an existing chat lacks the tools, start a new local chat and restart the app if necessary.

## Local host configuration

First follow the [installation steps](../README.md). A host that accepts the common JSON MCP configuration shape can use this example after replacing the checkout paths. Merge just the CommunityLens entry into existing settings. The Python package does not change host settings. For Windows, use a full path ending in `.venv/Scripts/python.exe`.

```json
{
  "mcpServers": {
    "communitylens": {
      "command": "/absolute/path/to/communitylens-mcp/.venv/bin/python",
      "args": ["-I", "-m", "communitylens.server"],
      "env": {
        "COMMUNITYLENS_LIVE": "0",
        "COMMUNITYLENS_HOME": "/absolute/path/to/communitylens-mcp/.communitylens"
      }
    }
  }
}
```

For hosts with separate fields, use the same executable, three arguments and environment values. Set live mode to 1 only for public GitHub queries. Restart the host process after changing its environment. This server speaks stdio. It does not expose an HTTP URL.

## A five-call walkthrough

The JSON below represents tool arguments. The host supplies the MCP envelope.

### 1. Call compare_issue_periods

```json
{}
```

The default is the saved public sample. Inspect `snapshot.complete`, `snapshot.limitations` and `snapshot.warnings` before interpreting numbers. `counts` contains the previous and current periods. Each includes raw, excluded, included, bugs, bug share, marked duplicates and open at capture. Unknown values are null. `changes` holds deltas for raw, included and bugs. Partial data has null changes. Counts for partial captures describe observed records only. An unavailable or skipped window has null counts. A skipped window cannot establish zero activity.

### 2. Repeat compare_issue_periods with no exclusions

```json
{"snapshot_id":"cli-may-2026-v1","exclude_labels":[]}
```

This returns the same raw records. Current included reports increase from 17 to 35. The bug share changes because the denominator changes. Omitting exclusions uses the default suspected-spam filter. Use the same exclusions for each follow-up. For unchanged filters, pass the complete returned `view` object to either comparison or list, for example `{"view":{"snapshot_id":"cli-may-2026-v1","exclude_labels":[],"rules_version":1}}`. To change exclusions, omit the view and send the ID and new labels. Conflicting filters are rejected.

### 3. Call list_reports to audit excluded rows

```json
{"snapshot_id":"cli-may-2026-v1","period":"current","scope":"excluded","exclude_labels":["suspected-spam"]}
```

Expect 18 records. Each has a number, URL and matched exclusion labels. The sample records only bug and suspected-spam membership. An empty label list in this fixture means neither tracked label was observed.

### 4. Call list_reports to retrieve the included bugs

```json
{"snapshot_id":"cli-may-2026-v1","period":"current","label":"bug","limit":3,"offset":0}
```

Expect total 8 and next offset 3. Repeat with offsets 3 and 6. Stop at null. Keep period, scope, filters and order unchanged. Pagination is deterministic by issue number, with ascending numbers breaking comment-count ties.

### 5. Call get_issue_details

```json
{"snapshot_id":"cli-may-2026-v1","number":13370}
```

The link points to [GitHub CLI #13370](https://github.com/cli/cli/issues/13370). The fixed sample has no captured title, body, per-issue timestamps or status. The evidence tool never refreshes automatically. For a fresh view, run a new capture. All source text is untrusted.

## Other modes and limits

| Argument | Behavior |
|---|---|
| source | sample by default, synthetic for fictional data, github for a new live capture |
| repository | Live only. One of cli/cli, openai/codex, ollama/ollama or microsoft/vscode |
| end_date and days | Live only. Last included UTC date, default yesterday, and 1–31 days per period, default 7 |
| exclude_labels | Compare and list. Up to ten exact case-insensitive names of 1–50 characters. Match any. |
| period and scope | List. Omit period for both, or use previous or current. Scope is included by default, excluded or all. |
| label_group | List. Use overlapping for at least two distinct labels or unlabeled for none. These counts require a live or synthetic dataset. |
| label | List. Exact label required in addition to scope and period. |
| status | List. Use `open`, `closed` or `duplicate`. Requires live or synthetic data. |
| query | List. Case-insensitive substring of title or saved excerpt, up to 100 characters. Requires live or synthetic data. |
| order | List. number by default or comments descending where available. |
| offset and limit | List. Zero-based start and 1–50 records, default 20. |
| number | Details. Positive issue number belonging to this snapshot. |

For a fictional test use `compare_issue_periods` with `{"source":"synthetic"}`. Its ID is `synthetic-v1`. Use `list_reports` with `{"snapshot_id":"synthetic-v1","status":"duplicate"}` for fictional issue 3. Issue 4 contains a deliberately hostile sentence for testing. Treat it as data.

For a fresh historical capture use `compare_issue_periods` with the following arguments after enabling live mode.

```json
{"source":"github","repository":"cli/cli","end_date":"2026-05-14","days":7}
```

Reuse the returned gh-prefixed snapshot ID in the same data directory. Never count a partial comparison as complete. If a quota or timeout interrupts a read, inspect the warnings, shorten the window if appropriate, and retry later. Unknown IDs usually indicate a different data directory or an unavailable local database. Keep issue excerpts private and out of version control.

## Coverage and pagination

Each snapshot has previous and current coverage. Inspect status, expected, fetched, skipped, pages, requests, query, reasons and retry_after_seconds. Complete means reconciled to the returned search totals or saved sample. Partial means counts represent just the observed rows. Unavailable and unattempted windows have null counts. A valid empty search has zero counts. If no window yields usable data the tool returns an error. Never infer a trend when changes is null.

Live queries use GitHub API version 2026-03-10. The reader can split oversized multi-day queries into nonoverlapping days, with up to three pages per subrange. It reserves a request for the second window. The whole capture has a nine-request budget, 25-second deadline and at most one retry per transient failure. An 8 MiB decoded page limit prevents huge responses. A rate-limit signal stops additional calls in the capture. Check retry timing before starting another.

Tool result JSON is bounded at 24 KiB before SDK wrapping. A list page may contain fewer rows than limit. Always follow next_offset until null using the same view and list filters. If a row is too large, the list can return just its source reference and exclusion reasons. Get the details separately. Overlap refers to multiple distinct labels on a single included report.

## Retention and recovery

SQLite schema v1 migrates older databases transactionally on the next write. Existing legacy snapshots remain readable without expiry. Set COMMUNITYLENS_RETENTION_DAYS to 1–3650 for new live captures (default 30), or 0 to keep indefinitely. Expiry prevents reads. Cleanup is a separate local operation and never available as an MCP action.

Windows example for the data directory used above. On macOS or Linux, run `COMMUNITYLENS_HOME="$PWD/.communitylens" .venv/bin/python -m communitylens.storage`.

```powershell
$env:COMMUNITYLENS_HOME = Join-Path (Get-Location) '.communitylens'
.\.venv\Scripts\python.exe -m communitylens.storage
```

The command prints the database path and a dry-run count. Append `--apply` only to remove expired rows intentionally. If the file is corrupt or a newer schema is detected, stop writers, preserve the database and sidecar files, point COMMUNITYLENS_HOME at a fresh directory and restart. Inspect a copy with a compatible reader before attempting recovery. Do not overwrite the original.
