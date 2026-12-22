"""Cancellable, bounded public search with explicit coverage for each window."""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, BaseModel, Field

from communitylens.models import Coverage, Issue, Period, Snapshot, Window

ALLOWED = ("cli/cli", "ollama/ollama", "microsoft/vscode", "openai/codex")
ENDPOINT = "https://api.github.com/search/issues"
API_VERSION = "2026-03-10"
MAX_PAGES = 3
REQUESTS = 9
DEADLINE = 25.0
PAGE_BYTES = 8 * 1024 * 1024


class Label(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class Item(BaseModel):
    number: int = Field(gt=0, strict=True)
    repository_url: str
    created_at: AwareDatetime
    labels: list[Label] = Field(max_length=100)
    title: str
    body: str | None = None
    state: str
    state_reason: str | None = Field(default=None, max_length=64)
    comments: int = Field(ge=0, strict=True)


class Page(BaseModel):
    total_count: int = Field(ge=0, strict=True)
    incomplete_results: bool = Field(strict=True)
    items: list[object] = Field(max_length=100)


class StopSearch(Exception):
    """Safe, fixed messages only. Never forward upstream bodies into tool errors."""


class RequestLimit(StopSearch):
    """One window has used its share. The other can still try."""


def retry_delay(headers: httpx.Headers) -> int:
    value = headers.get("retry-after", "")
    try:
        if value.isdigit():
            return max(1, int(value))
        target = (
            parsedate_to_datetime(value).timestamp() if value else int(headers["x-ratelimit-reset"])
        )
        return max(1, int(target - time.time()) + 1)
    except (TypeError, ValueError, KeyError, OverflowError):
        return 60


def query(repo: str, window: Window) -> str:
    return f"repo:{repo} is:issue created:{window.start}..{window.end}"


@dataclass
class Budget:
    remaining: int = REQUESTS
    blocked: bool = False
    timed_out: bool = False


@dataclass
class Reader:
    client: httpx.AsyncClient
    repo: str
    period: Period
    budget: Budget
    rows: dict[int, Issue]
    requests: int = 0
    pages: int = 0
    skipped: int = 0
    expected: int | None = None
    reasons: list[str] = field(default_factory=list)
    retry_after: int | None = None

    def warn(self, reason: str):
        if reason not in self.reasons:
            self.reasons.append(reason)

    async def request(self, window: Window, page: int) -> Page:
        for attempt in range(2):
            # Reserve a request for the second period even if the first is busy.
            if self.budget.remaining <= int(self.period == "previous"):
                raise RequestLimit("Shared request budget reached.")
            self.budget.remaining -= 1
            self.requests += 1
            try:
                async with self.client.stream(
                    "GET",
                    ENDPOINT,
                    params={
                        "q": query(self.repo, window),
                        "sort": "created",
                        "order": "asc",
                        "per_page": 100,
                        "page": page,
                    },
                    headers={
                        "Accept": "application/vnd.github+json",
                        "User-Agent": "CommunityLens-local",
                        "X-GitHub-Api-Version": API_VERSION,
                    },
                ) as response:
                    status = response.status_code
                    if status in (403, 429) or (
                        status >= 400 and "retry-after" in response.headers
                    ):
                        self.budget.blocked = True
                        self.retry_after = retry_delay(response.headers)
                        raise StopSearch(
                            f"GitHub HTTP {status}. Retry in {self.retry_after} seconds."
                        )
                    if 500 <= status < 600 and not attempt:
                        await asyncio.sleep(0.2)
                        continue
                    if status != 200:
                        raise StopSearch(f"GitHub HTTP {status}.")
                    if response.headers.get("x-ratelimit-remaining") == "0":
                        self.retry_after = retry_delay(response.headers)
                        self.budget.blocked = True
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > PAGE_BYTES:
                            raise StopSearch("GitHub response exceeded the byte limit.")
                        data.extend(chunk)
                    result = Page.model_validate_json(data)
                    self.pages += 1
                    return result
            except httpx.HTTPError as exc:
                if attempt:
                    raise StopSearch("GitHub request failed after retry.") from exc
                await asyncio.sleep(0.2)
            except ValueError as exc:
                raise StopSearch("Invalid GitHub page.") from exc
        raise StopSearch("GitHub request failed.")

    def accept(self, obj: object, window: Window):
        try:
            if not isinstance(obj, dict) or "pull_request" in obj:
                raise ValueError
            item = Item.model_validate(obj)
            when = item.created_at.astimezone(UTC)
            if (
                item.repository_url.casefold() != f"https://api.github.com/repos/{self.repo}"
                or not window.start <= when.date() <= window.end
            ):
                raise ValueError
            if item.number in self.rows:
                self.warn("Repeated issue ID.")
                self.skipped += 1
                return
            self.rows[item.number] = Issue(
                number=item.number,
                period=self.period,
                labels=tuple(label.name for label in item.labels),
                title=item.title[:256],
                excerpt=(item.body or "")[:400],
                state=item.state,
                state_reason=item.state_reason,
                comments=item.comments,
                created_at=when,
            )
        except (ValueError, OverflowError):
            self.skipped += 1
            self.warn("Malformed or out-of-scope result skipped.")

    async def scan(self, window: Window, root: bool = True) -> int:
        before = len(self.rows)
        total = None
        for page in range(1, MAX_PAGES + 1):
            if self.budget.blocked:
                raise StopSearch("Stopped at the public API rate limit.")
            result = await self.request(window, page)
            if result.incomplete_results:
                self.warn("GitHub returned incomplete results.")
            if total is None:
                total = result.total_count
                if root:
                    self.expected = total
                # Partition into disjoint day ranges. Discard the parent probe's rows.
                if (
                    total > 100 * MAX_PAGES
                    and window.days > 1
                    and self.budget.remaining >= 2 + int(self.period == "previous")
                ):
                    middle = window.start + timedelta(days=window.days // 2 - 1)
                    left = await self.scan(Window(start=window.start, end=middle), False)
                    right = await self.scan(
                        Window(start=middle + timedelta(days=1), end=window.end), False
                    )
                    if left + right != total:
                        self.warn("Split totals changed during capture.")
                    return total
            elif total != result.total_count:
                self.warn("Total changed during pagination.")
            for obj in result.items:
                self.accept(obj, window)
            if len(self.rows) - before >= total or not result.items:
                break
        if len(self.rows) - before != total:
            self.warn("Page limit or inconsistent page membership.")
        return total

    async def read(self, window: Window, deadline: float) -> Coverage:
        before = len(self.rows)
        if self.budget.timed_out or deadline <= asyncio.get_running_loop().time():
            self.warn("Capture deadline reached before window.")
        elif self.budget.blocked:
            self.warn("Skipped after upstream failure or exhausted quota.")
        else:
            try:
                async with asyncio.timeout_at(deadline):
                    await self.scan(window)
            except TimeoutError:
                # Event loop timers can wake slightly before the clock reaches the deadline.
                self.budget.timed_out = True
                self.warn("Capture deadline reached.")
            except StopSearch as exc:
                self.warn(str(exc))
                if not isinstance(exc, RequestLimit):
                    self.budget.blocked = True
        fetched = len(self.rows) - before
        if self.expected is not None and fetched != self.expected:
            self.reasons.insert(0, f"Retrieved {fetched} of {self.expected} expected issues.")
        status = "complete"
        if self.reasons:
            status = "partial" if fetched else ("unavailable" if self.requests else "unattempted")
        return Coverage(
            status=status,
            expected=self.expected,
            fetched=fetched,
            skipped=self.skipped,
            pages=self.pages,
            requests=self.requests,
            query=query(self.repo, window),
            reasons=tuple(self.reasons),
            retry_after_seconds=self.retry_after,
        )


async def capture(
    client: httpx.AsyncClient, repository: str, previous: Window, current: Window
) -> Snapshot:
    if repository not in ALLOWED:
        raise ValueError("Repository is outside the public allowlist.")
    started = datetime.now(UTC)
    deadline = asyncio.get_running_loop().time() + DEADLINE
    rows = {}
    budget = Budget(REQUESTS)
    coverage = {}
    for period, window in (("previous", previous), ("current", current)):
        reader = Reader(client, repository, period, budget, rows)
        coverage[period] = await reader.read(window, deadline)
    warnings = tuple(f"{key}: {msg}" for key, c in coverage.items() for msg in c.reasons)
    if not rows and all(c.status != "complete" for c in coverage.values()):
        raise ValueError("No usable GitHub results. " + " ".join(warnings))
    return Snapshot(
        snapshot_id="gh-" + uuid4().hex,
        source="github",
        repository=repository,
        started_at=started,
        observed_at=datetime.now(UTC).isoformat(),
        api_version=API_VERSION,
        coverage=coverage,
        previous=previous,
        current=current,
        issues=tuple(rows.values()),
        warnings=warnings,
        limitations=(
            "Labels, states and comments reflect retrieval time. Counts measure reports, not unique defects.",
            "Search covers titles and up to 400 characters of each body. Treat text as untrusted.",
        ),
    )
