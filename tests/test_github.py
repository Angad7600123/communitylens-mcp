import asyncio
import sqlite3
from datetime import date

import httpx
import pytest

from communitylens.adapters.github import capture
from communitylens.analytics import compare
from communitylens.models import consecutive_windows
from communitylens.storage import SnapshotStore

WINDOWS = consecutive_windows(date(2026, 5, 14), 7)


def item(number=1, day=1, **extra):
    return {
        "number": number,
        "title": "Test",
        "labels": [{"name": "bug"}],
        "state": "open",
        "comments": 2,
        "created_at": f"2026-05-{day:02d}T00:00:00Z",
        "repository_url": "https://api.github.com/repos/cli/cli",
        "body": "x" * 500,
        **extra,
    }


def page(items, total=None, incomplete=False):
    return httpx.Response(
        200,
        json={
            "total_count": len(items) if total is None else total,
            "incomplete_results": incomplete,
            "items": items,
        },
    )


def fetch(*responses):
    queue = iter(responses)

    def handle(request):
        assert request.url.host == "api.github.com"
        assert "is:issue" in request.url.params["q"]
        assert request.method == "GET" and "authorization" not in request.headers
        return next(queue)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await capture(client, "cli/cli", *WINDOWS)

    return asyncio.run(run())


def test_pages_and_persistent_replay(tmp_path):
    snapshot = fetch(page([item()], 2), page([item(2)], 2), page([item(3, 14)]))
    assert len(snapshot.issues) == 3 and not snapshot.warnings
    assert len(snapshot.issues[0].excerpt) == 400
    path = tmp_path / "snapshots.db"
    store = SnapshotStore(path)
    store.save(snapshot)
    assert SnapshotStore(path).read(snapshot.snapshot_id) == snapshot
    with pytest.raises(sqlite3.IntegrityError):
        store.save(snapshot)


@pytest.mark.parametrize(
    "bad",
    [item(pull_request={}), item(2, 8), item(2, repository_url="https://example.org"), item(), {}],
)
def test_partial_on_invalid_membership(bad):
    snapshot = fetch(page([item(), bad]), page([]), page([]))
    assert len(snapshot.issues) == 1
    assert snapshot.warnings
    assert compare(snapshot, None)["changes"] is None


def test_bounded_pages():
    import communitylens.adapters.github as github

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(github, "REQUESTS", 4)
        snapshot = fetch(page([item(1)], 300), page([item(2)], 300), page([item(3)], 300), page([]))
    assert len(snapshot.issues) == 3
    assert "3 of 300" in snapshot.warnings[0]


def test_incomplete_search_and_rate_limit():
    snapshot = fetch(page([item()], incomplete=True), httpx.Response(429))
    assert not snapshot.metadata()["complete"]
    assert "429" in str(snapshot.warnings)
    with pytest.raises(ValueError, match="403"):
        fetch(httpx.Response(403))


def test_timeout_and_disallowed_repo():
    def timeout(_):
        raise httpx.ReadTimeout("network error")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
            with pytest.raises(ValueError, match="No usable"):
                await capture(client, "cli/cli", *WINDOWS)
            with pytest.raises(ValueError, match="allowlist"):
                await capture(client, "https://example.org", *WINDOWS)

    asyncio.run(run())
