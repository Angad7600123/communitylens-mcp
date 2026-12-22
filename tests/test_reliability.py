"""Failure, migration and pagination regression tests. No public requests."""

import asyncio
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest
from test_github import WINDOWS, fetch, item, page

from communitylens import analytics, server
from communitylens.adapters import github
from communitylens.adapters.fixtures import synthetic
from communitylens.storage import SnapshotStore


def test_unavailable_vs_empty():
    snap = fetch(page([]), httpx.Response(429, headers={"Retry-After": "17"}))
    result = analytics.compare(snap, None)
    assert result["counts"]["previous"]["raw"] == 0 and result["counts"]["current"] is None
    assert result["changes"] is None
    assert snap.coverage["current"].retry_after_seconds == 17
    assert snap.coverage["current"].status == "unavailable"


def test_skipped_after_failure_and_repeated_page():
    snap = fetch(page([item()], 3), httpx.Response(503), httpx.Response(503))
    assert snap.coverage["previous"].requests == 3
    assert snap.coverage["previous"].status == "partial"
    assert snap.coverage["current"].status == "unattempted"
    assert analytics.compare(snap, None)["counts"]["current"] is None
    with pytest.raises(ValueError, match="unavailable"):
        analytics.reports(snap, "current", "all", None, None, None, "number", 0, 20)


def test_retry_success_and_changed_totals():
    snap = fetch(httpx.Response(502), page([item()], 2), page([item(2)], 3), page([]))
    assert snap.coverage["previous"].requests == 3
    assert "Total changed" in str(snap.warnings)
    assert snap.started_at and snap.api_version == github.API_VERSION


def test_split_success():
    groups = [
        [item(n, 1 if n <= 200 else 6) for n in range(i, i + 100)] for i in (1, 101, 201, 301)
    ]
    snap = fetch(page(groups[0], 400), *(page(g, 200) for g in groups), page([]))
    assert len(snap.issues) == 400 and snap.metadata()["complete"]
    assert snap.coverage["previous"].pages == 5


def test_single_day_and_budget(monkeypatch):
    monkeypatch.setattr(github, "REQUESTS", 3)
    snap = fetch(page([item()], 5000), page([item(2)], 5000), page([item(3, 8)]))
    assert sum(p.requests for p in snap.coverage.values()) == 3
    assert snap.coverage["current"].status == "complete"
    assert not snap.metadata()["complete"]


def test_malformed_and_mismatched_ids():
    snap = fetch(
        page([item(), {}, item(), item(2, labels=[]), item(4, pull_request={})]), page([]), page([])
    )
    assert snap.coverage["previous"].skipped == 3
    assert len(snap.issues) == 2
    assert analytics.compare(snap, None)["counts"]["previous"]["unlabeled"] == 1


def test_deadline_and_client_cancellation(monkeypatch):
    async def slow(request):
        if request.url.params["page"] == "1":
            return page([item()], 2)
        await asyncio.sleep(5)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
            snap = await github.capture(client, "cli/cli", *WINDOWS)
            assert snap.coverage["previous"].status == "partial"
            assert snap.coverage["current"].status == "unattempted"
            assert snap.coverage["current"].requests == 0
            assert "deadline" in snap.coverage["current"].reasons[0]
            task = asyncio.create_task(github.capture(client, "cli/cli", *WINDOWS))
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    monkeypatch.setattr(github, "DEADLINE", 0.05)
    asyncio.run(run())


def test_mid_page_timeout():
    async def handler(request):
        if request.url.params["page"] == "1":
            return page([item()], 2)
        raise httpx.ReadTimeout("do not disclose response body")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            snap = await github.capture(client, "cli/cli", *WINDOWS)
            assert (
                snap.coverage["previous"].fetched == 1 and snap.coverage["previous"].requests == 3
            )
            assert "disclose" not in str(snap.warnings)
            assert not snap.metadata()["complete"]

    asyncio.run(run())


def test_view_paging_and_metric_reconciliation():
    result = asyncio.run(server.compare_issue_periods(source="synthetic", exclude_labels=[]))
    view = server.View.model_validate(result["view"])
    assert asyncio.run(server.compare_issue_periods(view=view)) == result
    for period, counts in result["counts"].items():
        for key, opts in (
            ("raw", {"scope": "all"}),
            ("included", {}),
            ("excluded", {"scope": "excluded"}),
            ("bugs", {"label": "bug"}),
            ("overlapping", {"label_group": "overlapping"}),
            ("unlabeled", {"label_group": "unlabeled"}),
            ("open_at_capture", {"status": "open"}),
            ("marked_duplicate", {"status": "duplicate"}),
        ):
            assert server.list_reports(view=view, period=period, **opts)["total"] == counts[key]
    with pytest.raises(ValueError):
        server.list_reports(view=view, exclude_labels=["bug"])
    with pytest.raises(ValueError):
        server.list_reports(snapshot_id="other", view=view)
    with pytest.raises(ValueError):
        server.View.model_validate({**result["view"], "rules_version": 2})


def test_byte_paging():
    template = synthetic()
    snap = template.model_copy(
        update={
            "issues": tuple(
                template.issues[0].model_copy(update={"number": n, "title": "字" * 256})
                for n in range(1, 51)
            )
        }
    )
    ids = []
    offset = 0
    while offset is not None:
        result = analytics.reports(snap, None, "all", None, None, None, "number", offset, 50)
        assert analytics.size(result) <= analytics.MAX_BYTES
        assert 0 < len(result["reports"]) < 50
        ids.extend(r["number"] for r in result["reports"])
        offset = result["next_offset"]
    assert ids == list(range(1, 51))


def test_invalid_input_no_request(monkeypatch, tmp_path):
    monkeypatch.setenv("COMMUNITYLENS_LIVE", "1")
    monkeypatch.setenv("COMMUNITYLENS_HOME", str(tmp_path))
    monkeypatch.setattr(
        server.httpx, "AsyncClient", lambda **kwargs: pytest.fail("network client created")
    )
    for args in (
        {"days": 32},
        {"days": 0},
        {"exclude_labels": ["   "]},
        {"exclude_labels": ["a" * 51]},
    ):
        with pytest.raises(ValueError):
            asyncio.run(server.compare_issue_periods(source="github", repository="cli/cli", **args))


def test_migration_rollback_expiry_and_concurrent_reads(tmp_path, monkeypatch):
    path = tmp_path / "snapshots.sqlite3"
    store = SnapshotStore(path, days=1)
    assert store.cleanup() == 0 and not path.exists()
    snap = fetch(page([item()]), page([]))
    legacy = snap.model_dump_json(exclude={"started_at", "coverage", "api_version"})
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL)")
        db.execute("INSERT INTO snapshots VALUES(?,?)", (snap.snapshot_id, legacy))
    assert store.read(snap.snapshot_id).coverage is None
    with pytest.raises(RuntimeError), store.connect(write=True) as (db, _):
        db.execute("INSERT INTO snapshots(id,payload) VALUES('oops','bad')")
        raise RuntimeError("interrupted")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 1
    fresh = snap.model_copy(update={"snapshot_id": "gh-fresh"})
    store.save(fresh)
    with ThreadPoolExecutor(6) as executor:
        assert all(s == fresh for s in executor.map(store.read, [fresh.snapshot_id] * 24))
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 90000)
    with pytest.raises(ValueError, match="expired"):
        store.read(fresh.snapshot_id)
    assert store.cleanup() == store.cleanup() == store.cleanup(apply=True) == 1
    assert store.cleanup() == 0
    assert store.read(snap.snapshot_id).issues == snap.issues


@pytest.mark.parametrize("corrupt", [False, True])
def test_preserve_unreadable_store(tmp_path, corrupt):
    path = tmp_path / "bad.db"
    if corrupt:
        path.write_bytes(b"not a database")
    else:
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA user_version=99")
    old = path.read_bytes()
    with pytest.raises(ValueError, match="Preserve"):
        SnapshotStore(path).read("gh-example")
    assert path.read_bytes() == old


def test_single_busy_day_is_never_complete():
    async def run():
        async def handle(request):
            if "2026-05-08" in request.url.params["q"]:
                return page([])
            return page([item(int(request.url.params["page"]), day=7)], 1200)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            first, second = WINDOWS
            snap = await github.capture(
                client,
                "cli/cli",
                github.Window(start=first.end, end=first.end),
                github.Window(start=second.start, end=second.start),
            )
            assert snap.coverage["previous"].status == "partial"
            assert snap.coverage["previous"].pages == 3
            assert snap.coverage["current"].status == "complete"
            assert analytics.compare(snap, None)["changes"] is None

    asyncio.run(run())


def test_quota_and_upstream_response_size(monkeypatch):
    response = page([item()])
    response.headers.update({"X-RateLimit-Remaining": "0", "Retry-After": "11"})
    snap = fetch(response)
    assert snap.coverage["previous"].retry_after_seconds == 11
    assert snap.coverage["current"].status == "unattempted"
    monkeypatch.setattr(github, "PAGE_BYTES", 10)
    with pytest.raises(ValueError, match="byte limit"):
        fetch(page([item()]))


def test_corrupted_record_does_not_expose_payload(tmp_path):
    store = SnapshotStore(tmp_path / "test.db")
    with store.connect(write=True) as (db, _):
        db.execute("INSERT INTO snapshots(id,payload) VALUES('gh-test','sensitive text')")
    with pytest.raises(ValueError, match="Preserve") as error:
        store.read("gh-test")
    assert "sensitive" not in str(error.value)


def test_offline_record_is_never_refreshed(tmp_path, monkeypatch):
    snap = fetch(page([item()]), page([]))
    monkeypatch.setenv("COMMUNITYLENS_HOME", str(tmp_path))
    monkeypatch.setenv("COMMUNITYLENS_LIVE", "0")
    monkeypatch.setattr(
        server.httpx, "AsyncClient", lambda **kwargs: pytest.fail("network client created")
    )
    server.store().save(snap)
    assert asyncio.run(server.compare_issue_periods(snapshot_id=snap.snapshot_id))["snapshot"][
        "complete"
    ]
