"""Immutable records shared by the adapters, storage and tools."""

from datetime import date, datetime, timedelta
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Period = Literal["previous", "current"]
Source = Literal["sample", "synthetic", "github"]


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Window(Record):
    """Inclusive UTC calendar days."""

    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @model_validator(mode="after")
    def check_length(self) -> Self:
        if not 1 <= self.days <= 31:
            raise ValueError("Select between 1 and 31 days per window.")
        return self


class Issue(Record):
    number: int = Field(gt=0)
    period: Period
    labels: tuple[str, ...]
    title: str | None = None
    excerpt: str | None = None
    created_at: datetime | None = None
    state: Literal["open", "closed"] | None = None
    state_reason: str | None = None
    comments: int | None = Field(default=None, ge=0)


class Coverage(Record):
    status: Literal["complete", "partial", "unavailable", "unattempted"]
    expected: int | None = Field(default=None, ge=0)
    fetched: int = Field(ge=0)
    skipped: int = Field(default=0, ge=0)
    pages: int = 0
    requests: int = 0
    query: str | None = None
    reasons: tuple[str, ...] = ()
    retry_after_seconds: int | None = None


class Snapshot(Record):
    snapshot_id: str
    source: Source
    repository: str
    observed_at: str
    started_at: AwareDatetime | None = None
    api_version: str | None = None
    coverage: dict[Period, Coverage] | None = None
    previous: Window
    current: Window
    issues: tuple[Issue, ...]
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def check_snapshot(self) -> Self:
        if self.previous.days != self.current.days or self.previous.end >= self.current.start:
            raise ValueError("Expected two ordered, non-overlapping windows of equal length.")
        if len({row.number for row in self.issues}) != len(self.issues):
            raise ValueError("Issue numbers must be unique across the snapshot.")
        if self.coverage is not None:
            for period in ("previous", "current"):
                part = self.coverage.get(period)
                if not part or part.fetched != sum(r.period == period for r in self.issues):
                    raise ValueError("Coverage disagrees with stored issues.")
                if part.status == "complete" and (
                    part.skipped or part.expected != part.fetched or part.reasons
                ):
                    raise ValueError("Complete coverage must reconcile.")
                if part.status in {"unavailable", "unattempted"} and part.fetched:
                    raise ValueError("Unavailable windows cannot contain issues.")
        for row in self.issues:
            window = getattr(self, row.period)
            if row.created_at and not window.start <= row.created_at.date() <= window.end:
                raise ValueError("Issue outside its window.")
        return self

    def window_coverage(self, period: Period) -> Coverage:
        if self.coverage is not None:
            return self.coverage[period]
        n = sum(row.period == period for row in self.issues)
        if self.warnings:
            return Coverage(
                status="partial" if n else "unavailable",
                fetched=n,
                reasons=("Legacy capture lacks full window metadata.",),
            )
        return Coverage(status="complete", expected=n, fetched=n)

    def metadata(self) -> dict:
        coverage = {key: self.window_coverage(key) for key in ("previous", "current")}
        return {
            **self.model_dump(mode="json", exclude={"issues"}),
            "coverage": {key: part.model_dump(mode="json") for key, part in coverage.items()},
            "complete": not self.warnings
            and all(part.status == "complete" for part in coverage.values()),
            "timezone": "UTC",
            "rules_version": 1,
            "retrieved": len(self.issues),
        }

    def url(self, issue: Issue) -> str | None:
        if self.source == "synthetic":
            return None
        return f"https://github.com/{self.repository}/issues/{issue.number}"


def consecutive_windows(end: date, days: int) -> tuple[Window, Window]:
    current = Window(start=end - timedelta(days=days - 1), end=end)
    previous = Window(
        start=current.start - timedelta(days=days), end=current.start - timedelta(days=1)
    )
    return previous, current
