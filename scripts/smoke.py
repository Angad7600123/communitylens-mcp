"""Exercise the installed server over real MCP stdio. No host registration needed."""

import argparse
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(live: bool) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "communitylens.server"],
        env={
            "COMMUNITYLENS_LIVE": "1" if live else "0",
            "COMMUNITYLENS_HOME": os.getenv(
                "COMMUNITYLENS_HOME", os.path.abspath(".communitylens")
            ),
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        names = sorted(tool.name for tool in (await session.list_tools()).tools)
        assert names == ["compare_issue_periods", "get_issue_details", "list_reports"]

        async def call(name, args):
            result = await session.call_tool(name, args)
            if result.isError:
                raise RuntimeError(result.content[0].text)
            return result.structuredContent or json.loads(result.content[0].text)

        args = (
            {"source": "github", "repository": "cli/cli", "end_date": "2026-05-14", "days": 7}
            if live
            else {}
        )
        comparison = await call("compare_issue_periods", args)
        meta = comparison["snapshot"]
        print(json.dumps({"tools": names, **comparison}, indent=2))
        base = {"snapshot_id": meta["snapshot_id"]}
        assert await call("compare_issue_periods", base) == comparison
        assert meta["complete"], meta["warnings"]
        unfiltered = await call("compare_issue_periods", {**base, "exclude_labels": []})
        for period in ("previous", "current"):
            assert unfiltered["counts"][period]["included"] == comparison["counts"][period]["raw"]
        result = await call("list_reports", {**base, "period": "current", "label": "bug"})
        assert result["total"] == comparison["counts"]["current"]["bugs"]
        if result["reports"]:
            number = result["reports"][0]["number"]
            detail = await call("get_issue_details", {**base, "number": number})
            assert detail["issue"]["number"] == number
            print("Evidence:", detail["url"])
        if not live:
            assert result["total"] == 8 and comparison["changes"]["included"]["absolute"] == 0
            bad = await session.call_tool("list_reports", {**base, "limit": 51})
            assert bad.isError
        print("MCP stdio checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Capture public GitHub CLI issues and persist the snapshot locally.",
    )
    asyncio.run(run(parser.parse_args().live))
