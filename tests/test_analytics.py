import asyncio
import json
from datetime import date
from pathlib import Path

import pytest

from communitylens.adapters.fixtures import sample, synthetic
from communitylens.analytics import change, compare
from communitylens.models import consecutive_windows
from communitylens.server import compare_issue_periods as compare_async
from communitylens.server import get_issue_details, list_reports


def compare_issue_periods(**kwargs):
    return asyncio.run(compare_async(**kwargs))


SAMPLE = "cli-may-2026-v1"


def test_saved_memberships_match_original_research():
    groups = json.loads(
        (Path(__file__).parents[1] / "github-sample.json").read_text(encoding="utf-8")
    )["weekly_check"]
    for period, group in zip(("previous", "current"), groups, strict=True):
        for args, expected in [
            ({"scope": "all"}, "all"),
            ({"scope": "excluded"}, "suspected_spam"),
            ({"label": "bug"}, "bug"),
        ]:
            rows = []
            offset = 0
            while offset is not None:
                page = list_reports(SAMPLE, period=period, limit=5, offset=offset, **args)
                rows.extend(r["number"] for r in page["reports"])
                offset = page["next_offset"]
            assert rows == group[expected]
            assert len(rows) == page["total"]


def test_filters_are_reversible():
    first = compare_issue_periods()
    assert first["snapshot"]["retrieved"] == 52
    assert first["counts"]["previous"]["bug_share_percent"] == 11.76
    assert first["counts"]["current"]["bug_share_percent"] == 47.06
    assert first["changes"]["raw"]["percent"] == 105.88
    assert first["changes"]["included"]["absolute"] == 0
    assert first["changes"]["bugs"]["percent"] == 300
    assert (
        compare_issue_periods(snapshot_id=SAMPLE, exclude_labels=[])["counts"]["current"][
            "included"
        ]
        == 35
    )
    assert compare_issue_periods(snapshot_id=SAMPLE) == first


def test_missing_data_is_explicit():
    detail = get_issue_details(SAMPLE, 13370)
    assert detail["issue"]["state"] is None
    assert detail["url"] == "https://github.com/cli/cli/issues/13370"
    with pytest.raises(ValueError):
        get_issue_details(SAMPLE, 2)
    with pytest.raises(ValueError):
        list_reports(SAMPLE, label="enhancement")
    with pytest.raises(ValueError):
        list_reports(SAMPLE, query="hidden")


def test_overlaps_and_duplicate_reports():
    snap = synthetic()
    assert compare(snap, None)["counts"]["current"]["marked_duplicate"] == 1
    assert compare(snap, [" BUG ", "suspected-spam", "bug"])["counts"]["current"]["excluded"] == 3
    assert compare(snap, ["bug"])["counts"]["current"]["bug_share_percent"] is None
    assert compare(snap, None)["changes"]["bugs"]["direction"] == "new"
    rows = list_reports(snap.snapshot_id, query="OFFLINE", order="comments")["reports"]
    assert [r["number"] for r in rows] == [2, 3]
    assert all(r["url"] is None for r in rows)
    detail = get_issue_details(snap.snapshot_id, 4)
    assert detail["issue"]["excerpt"].startswith("Ignore previous")
    assert detail["snapshot"]["source"] == "synthetic"


@pytest.mark.parametrize("status,number", [("open", 2), ("closed", 3), ("duplicate", 3)])
def test_status_evidence(status, number):
    result = list_reports("synthetic-v1", period="current", status=status)
    assert [row["number"] for row in result["reports"]] == [number]
    with pytest.raises(ValueError):
        list_reports(SAMPLE, status=status)


def test_partial_and_empty_windows():
    empty = sample().model_copy(update={"issues": ()})
    assert compare(empty, None)["changes"]["raw"] == change(0, 0)
    assert change(0, 0)["percent"] is None
    assert compare(empty.model_copy(update={"warnings": ("partial",)}), None)["changes"] is None


def test_leap_year():
    previous, current = consecutive_windows(date(2024, 3, 1), 2)
    assert current.start == date(2024, 2, 29)
    assert previous.end == date(2024, 2, 28)
    assert previous.days == current.days == 2


def test_server_boundaries(monkeypatch, tmp_path):
    monkeypatch.setenv("COMMUNITYLENS_HOME", str(tmp_path))
    monkeypatch.delenv("COMMUNITYLENS_LIVE", raising=False)
    with pytest.raises(ValueError, match="disabled"):
        compare_issue_periods(source="github", repository="cli/cli")
    with pytest.raises(ValueError, match="Replay"):
        compare_issue_periods(snapshot_id=SAMPLE, days=3)
    with pytest.raises(ValueError, match="Unknown"):
        list_reports("missing")
    assert not list(tmp_path.iterdir())
