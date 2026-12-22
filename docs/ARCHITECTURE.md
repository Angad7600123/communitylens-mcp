# How a comparison is built

CommunityLens runs as a local stdio process. The host calls tools and decides how to explain the results. The server calculates counts and records the evidence needed to check them.

## Request path

| Component | Responsibility |
| --- | --- |
| [Server](../src/communitylens/server.py) | Register tools, validate arguments, choose a source and resolve the active view. |
| [Source adapters](../src/communitylens/adapters) | Load the fixed or fictional example, or run a bounded public issue search. |
| [Models](../src/communitylens/models.py) | Check window length, issue identity, creation dates and coverage invariants. |
| [Storage](../src/communitylens/storage.py) | Save live snapshots transactionally and read them without refreshing the source. |
| [Analytics](../src/communitylens/analytics.py) | Compute counts and deltas, apply reversible exclusions, page through matching records and return source links. |

## Counting rules

The live reader selects issues by creation date in two adjacent UTC intervals of equal length. Each interval includes both boundary dates. Open status and labels reflect the capture time. A current status cannot reconstruct a historical backlog.

1. Count each issue number once within a repository. If a repeated ID appears while paging, flag possible drift. An issue marked as a duplicate is still a distinct report.
2. Match exact labels after trimming and case folding. A report matching two excluded labels is excluded once. Keep both reasons.
3. Divide included bug reports by all included reports to compute bug share. A zero denominator yields null.
4. Subtract the previous count from the current count for absolute change. Divide the difference by the previous count for percentage change. When the baseline is zero, return null percent and describe the result as new or unchanged.
5. Group reports with multiple labels separately from unlabeled reports. The saved example only captures two label memberships, so it cannot answer questions about all labels.

## Partial data

The [GitHub reader](../src/communitylens/adapters/github.py) tracks expected and fetched totals, skipped records, successful pages, request count and failure reasons for each window. For large searches it splits date ranges into disjoint UTC days when the shared request budget allows. A repeated ID, changing page total or malformed record makes the comparison incomplete.

| Window state | Meaning | Counts |
| --- | --- | --- |
| `complete` | All observed membership reconciled to the source total | Numeric, including zero |
| `partial` | Some reports were retrieved but coverage is uncertain | Observed rows only |
| `unavailable` | The request yielded no usable result | Null |
| `unattempted` | An earlier failure, quota or deadline prevented the call | Null |

A comparison requires both windows to be complete to report changes. A capture with no usable period returns a tool error. See [coverage and pagination](TOOLS.md#coverage-and-pagination) for limits and retry behavior.

## Reproduction

The [fixed example](../github-sample.json) stores aggregate research counts plus issue numbers and two label groups for a two-week subset. No author records or issue bodies are bundled. [Parity tests](../tests/test_analytics.py) check that the packaged sample reproduces those IDs. [Failure tests](../tests/test_reliability.py) cover cancellation, migration rollback, changing upstream data and filter drift.

For live data, keep the returned snapshot ID and view with the analysis. A new capture receives a new ID. To audit exclusions, use the same view with `scope=excluded`. To change exclusions, send the same ID with an explicit new list, then use the resulting view on subsequent pages.
