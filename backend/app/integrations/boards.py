"""Board URL resolver: turn a careers URL or bare token into a validated company board.

Detection is by known URL patterns; validation fetches the board's public API once
(the same endpoints the watcher polls) and reports the company name where the API
provides one, plus the open-role count. A bare token has no platform to detect, so
each platform is tried in turn and the first board that answers wins.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from app.domain.watchlist import CompanyBoard, Platform, Region, WatchlistValidationError

USER_AGENT = "ai-job-app-assist/0.2 (+https://github.com/salmanfs815/ai-job-app-assist)"

# (host pattern, platform, region) — the first path segment is the board token.
_URL_PATTERNS: tuple[tuple[re.Pattern[str], Platform, Region], ...] = (
    (re.compile(r"(?:boards|job-boards)\.greenhouse\.io\Z"), Platform.GREENHOUSE, Region.GLOBAL),
    (re.compile(r"jobs\.lever\.co\Z"), Platform.LEVER, Region.GLOBAL),
    (re.compile(r"jobs\.eu\.lever\.co\Z"), Platform.LEVER, Region.EU),
    (re.compile(r"jobs\.ashbyhq\.com\Z"), Platform.ASHBY, Region.GLOBAL),
)

_API_URLS: dict[tuple[Platform, Region], str] = {
    (Platform.GREENHOUSE, Region.GLOBAL): "https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
    (Platform.LEVER, Region.GLOBAL): "https://api.lever.co/v0/postings/{token}?mode=json",
    (Platform.LEVER, Region.EU): "https://api.eu.lever.co/v0/postings/{token}?mode=json",
    (Platform.ASHBY, Region.GLOBAL): "https://api.ashbyhq.com/posting-api/job-board/{token}",
}


class BoardResolutionError(ValueError):
    """The input could not be resolved to a live board (HTTP 422)."""


@dataclass(frozen=True, slots=True)
class ResolvedBoard:
    board: CompanyBoard
    company_name: str | None
    open_roles: int


def detect_board(value: str) -> CompanyBoard | None:
    """The board a careers URL names, or ``None`` when the input is not a known URL."""
    candidate = value.strip()
    if "://" not in candidate and "/" in candidate:
        candidate = f"https://{candidate}"
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    segments = [segment for segment in parsed.path.split("/") if segment]
    if not host or not segments:
        return None
    for pattern, platform, region in _URL_PATTERNS:
        if pattern.match(host):
            return CompanyBoard(platform=platform, token=segments[0], region=region)
    return None


class BoardResolver:
    """Validates boards against the platforms' public APIs.

    ``client_factory`` is injectable so tests can supply an ``httpx.MockTransport``.
    """

    def __init__(self, client_factory: Callable[[], httpx.AsyncClient] | None = None) -> None:
        self._client_factory = client_factory or (
            lambda: httpx.AsyncClient(timeout=10.0, headers={"User-Agent": USER_AGENT})
        )

    async def resolve(self, value: str) -> ResolvedBoard:
        detected = detect_board(value)
        if detected is not None:
            return await self._validate(detected)
        token = value.strip()
        try:
            candidates = [CompanyBoard(platform=platform, token=token) for platform in Platform]
        except WatchlistValidationError as exc:
            raise BoardResolutionError("Enter a Greenhouse, Lever or Ashby careers URL, or a board token.") from exc
        for candidate in candidates:
            try:
                return await self._validate(candidate)
            except BoardResolutionError:
                continue
        raise BoardResolutionError(f"No Greenhouse, Lever or Ashby board named '{token}' was found.")

    async def _validate(self, board: CompanyBoard) -> ResolvedBoard:
        url = _API_URLS[(board.platform, board.region)].format(token=board.token)
        try:
            async with self._client_factory() as client:
                response = await client.get(url)
        except httpx.HTTPError as exc:
            raise BoardResolutionError(f"Could not reach the {board.platform.value} board API.") from exc
        if response.status_code == 404:
            raise BoardResolutionError(f"No {board.platform.value} board named '{board.token}' was found.")
        if response.status_code != 200:
            raise BoardResolutionError(f"The {board.platform.value} board API returned {response.status_code}.")
        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise BoardResolutionError(f"The {board.platform.value} board API returned invalid JSON.") from exc
        company_name, open_roles = _summarize(board.platform, payload)
        named = CompanyBoard(
            platform=board.platform,
            token=board.token,
            region=board.region,
            company_name=company_name,
        )
        return ResolvedBoard(board=named, company_name=company_name, open_roles=open_roles)


STUB_MISSING_TOKEN = "missing"  # noqa: S105  (a board token, not a credential)


def stub_board_resolver() -> BoardResolver:
    """A resolver that never leaves the process, for end-to-end tests.

    The real resolver runs against canned responses, so URL detection, parsing and errors
    behave as in production. Any token exists except ``missing``.
    """

    def respond(request: httpx.Request) -> httpx.Response:
        segments = request.url.path.split("/")
        if STUB_MISSING_TOKEN in segments:
            return httpx.Response(404)
        if "lever" in request.url.host:
            return httpx.Response(200, json=[{}, {}])
        return httpx.Response(200, json={"jobs": [{"company_name": "Stub Company"}, {"company_name": "Stub Company"}]})

    return BoardResolver(lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))


def _summarize(platform: Platform, payload: Any) -> tuple[str | None, int]:
    if platform is Platform.LEVER:
        postings = payload if isinstance(payload, list) else []
        return None, len(postings)
    jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    if platform is Platform.GREENHOUSE:
        # The jobs payload names the company on each posting, not at the top level.
        company = next((job.get("company_name") for job in jobs if isinstance(job, dict)), None)
        return (company if isinstance(company, str) and company else None), len(jobs)
    listed = [job for job in jobs if isinstance(job, dict) and job.get("isListed", True)]
    return None, len(listed)
