"""Time 100 warm MCP calls. Optionally capture a second repo and replay offline."""

import argparse
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def session(live=False):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "communitylens.server"],
        env={
            "COMMUNITYLENS_HOME": os.getenv(
                "COMMUNITYLENS_HOME", os.path.abspath(".communitylens")
            ),
            "COMMUNITYLENS_LIVE": str(int(live)),
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, **kwargs):
            result = await client.call_tool(tool, kwargs)
            if result.isError:
                raise ValueError(result.content[0].text)
            return result.structuredContent or json.loads(result.content[0].text)

        yield call


async def run(live):
    async with session() as call:
        sample = await call("compare_issue_periods", exclude_labels=[])
        view = sample["view"]
        jobs = [
            ("compare_issue_periods", {"view": view}),
            ("list_reports", {"view": view, "period": "current", "limit": 50}),
            (
                "list_reports",
                {"snapshot_id": view["snapshot_id"], "label": "bug", "period": "current"},
            ),
            ("get_issue_details", {"snapshot_id": view["snapshot_id"], "number": 13370}),
        ]
        times = []
        sizes = []
        for i in range(100):
            tool, args = jobs[i % 4]
            start = perf_counter()
            result = await call(tool, **args)
            times.append(1000 * (perf_counter() - start))
            sizes.append(len(json.dumps(result, ensure_ascii=False).encode()))
            if i % 4 in (1, 2):
                assert result["total"] == (35 if i % 4 == 1 else 8)
        print(f"100 warm calls, p95 {sorted(times)[94]:.2f} ms, largest JSON {max(sizes)} bytes")
        assert sorted(times)[94] < 500 and max(sizes) <= 24576
    if live:
        async with session(True) as call:
            result = await call(
                "compare_issue_periods",
                source="github",
                repository="ollama/ollama",
                days=1,
                end_date="2026-05-02",
            )
            assert result["snapshot"]["complete"], result["snapshot"]["warnings"]
        async with session() as call:
            assert await call("compare_issue_periods", view=result["view"]) == result
            print(
                "Replayed after restart with live mode disabled", result["snapshot"]["snapshot_id"]
            )
            for period in ("previous", "current"):
                page = await call("list_reports", view=result["view"], scope="all", period=period)
                assert page["next_offset"] is None
                print(
                    period,
                    [
                        (r["number"], "bug" in r["labels"], bool(r["excluded_by"]))
                        for r in page["reports"]
                    ],
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Also run two public Ollama searches and save the capture.",
    )
    asyncio.run(run(parser.parse_args().live))
