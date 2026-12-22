"""Exercise CommunityLens through a fresh Codex app-server. No model turn or file edits."""

import argparse
import asyncio
import json
import os
import shutil


async def check(live=False):
    binary = shutil.which("codex.cmd" if os.name == "nt" else "codex")
    if not binary:
        raise RuntimeError("Install Codex CLI before running this check.")
    process = await asyncio.create_subprocess_exec(
        binary,
        "app-server",
        "--stdio",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=16 * 1024 * 1024,
    )
    counter = 0

    async def rpc(method, params, notify=False):
        nonlocal counter
        counter += 1
        request = {"method": method, "params": params}
        if not notify:
            request["id"] = counter
        process.stdin.write((json.dumps(request) + "\n").encode())
        await process.stdin.drain()
        if notify:
            return
        async with asyncio.timeout(60):
            while line := await process.stdout.readline():
                event = json.loads(line)
                if "method" in event and "id" in event:
                    raise RuntimeError("Unexpected request from Codex: " + event["method"])
                if event.get("id") == counter:
                    if "error" in event:
                        raise RuntimeError(str(event["error"])[:400])
                    return event["result"]
        raise RuntimeError("Codex stopped during " + method)

    try:
        await rpc(
            "initialize",
            {
                "clientInfo": {"name": "communitylens_check", "version": "1.0.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        await rpc("initialized", {}, True)
        thread = await rpc(
            "thread/start", {"ephemeral": True, "cwd": os.getcwd(), "sandbox": "read-only"}
        )
        tid = thread["thread"]["id"]
        for _ in range(20):
            status = await rpc(
                "mcpServerStatus/list", {"threadId": tid, "serverName": "communitylens"}
            )
            entry = next((r for r in status["data"] if r["name"] == "communitylens"), None)
            if entry and entry["tools"]:
                break
            await asyncio.sleep(1)
        if not entry or not entry["tools"]:
            raise RuntimeError("No CommunityLens tools discovered by Codex.")
        print("Codex discovered", sorted(entry["tools"]), flush=True)

        async def call(tool, **args):
            result = await rpc(
                "mcpServer/tool/call",
                {"threadId": tid, "server": "communitylens", "tool": tool, "arguments": args},
            )
            if result.get("isError"):
                raise ValueError(result["content"][0]["text"][:400])
            return result.get("structuredContent") or json.loads(result["content"][0]["text"])

        compare = await call("compare_issue_periods")
        view = compare["view"]
        assert compare["changes"]["included"]["absolute"] == 0
        assert compare["counts"]["current"]["raw"] == 35
        assert (
            await call("compare_issue_periods", snapshot_id=view["snapshot_id"], exclude_labels=[])
        )["counts"]["current"]["included"] == 35
        excluded = await call("list_reports", view=view, scope="excluded")
        assert excluded["total"] == 18 and all(r["excluded_by"] for r in excluded["reports"])
        ids = []
        offset = 0
        while offset is not None:
            page = await call(
                "list_reports", view=view, limit=3, period="current", label="bug", offset=offset
            )
            ids.extend(row["number"] for row in page["reports"])
            offset = page["next_offset"]
        assert len(set(ids)) == 8 and ids[0] == 13370
        detail = await call("get_issue_details", snapshot_id=view["snapshot_id"], number=ids[0])
        assert detail["issue"]["state"] is None
        print("Saved comparison passed. Current bugs:", ids, detail["url"], flush=True)
        demo = await call("compare_issue_periods", source="synthetic")
        dup = await call("list_reports", view=demo["view"], status="duplicate")
        assert [r["number"] for r in dup["reports"]] == [3]
        if live:
            result = await call(
                "compare_issue_periods",
                source="github",
                repository="cli/cli",
                days=7,
                end_date="2026-05-14",
            )
            print("Live", result["snapshot"]["snapshot_id"], result["counts"], flush=True)
            assert result["snapshot"]["complete"]
            assert await call("compare_issue_periods", view=result["view"]) == result
        print("Codex app-server MCP checks passed.", flush=True)
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 10)
        except TimeoutError:
            process.terminate()
            await process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live", action="store_true", help="Also request CLI issue data from public GitHub."
    )
    asyncio.run(check(parser.parse_args().live))
