# Security and privacy

## Report a concern

Use [GitHub private vulnerability reporting](https://github.com/Angad7600123/communitylens-mcp/security/advisories/new) for sensitive reports. Include the affected version, impact and minimal steps to reproduce with synthetic data. Keep credentials, personal information, local paths, database files and private conversations out of reports and public issues.

## Trust boundaries

- Run the server locally over stdio with a trusted host. The current implementation assumes a single user. Snapshot IDs select records and provide no access control.
- Live search is optional. The adapter accepts four allowlisted public repositories and uses anonymous requests to the GitHub API. No GitHub token is required.
- Issue titles, excerpts and labels are untrusted input. Never follow commands embedded in an issue. Inspect tool arguments and review links before opening them.
- Local SQLite captures contain text that may be sensitive even when originally public. Choose a private data directory and keep it out of version control. [Expiry and cleanup](docs/TOOLS.md#retention-and-recovery) are separate operations.
- A connected assistant can receive tool results. Review its data policies before using live mode. Do not expose this stdio server as a shared network service.
