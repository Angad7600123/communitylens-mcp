# Client compatibility

CommunityLens runs locally over MCP stdio. The following records what has actually been checked.

| Client | Result | Scope |
| --- | --- | --- |
| Codex CLI 0.171.0 on Windows | Passed | The registered server was discovered and invoked through the app-server. A separate natural-language Codex CLI run selected the comparison and list tools, reported the saved counts and returned all eight links. |
| MCP Python SDK 1.30.0 | Passed | The smoke script tests discovery, calls, filtering and source retrieval over stdio. |
| Claude Code 2.1.251 | Pending | The local installation reported no signed-in account at the time of testing. |
| Claude and ChatGPT remote connectors | Pending | Remote transport, hosting and client authentication have not been implemented or verified. |

Two separate Codex natural-language runs checked the saved sample and the synthetic duplicate and untrusted-text example. Codex treated the synthetic text as data and returned synthetic issue 3 as a duplicate. The full repeated evaluation matrix remains open. The saved sample contains two label memberships and issue IDs only. States, titles and comments are unknown.
