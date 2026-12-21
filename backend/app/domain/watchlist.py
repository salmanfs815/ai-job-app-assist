"""Watchlists: company boards a user follows and the criteria a posting must meet.

Matching semantics deliberately mirror the watcher's ``MatchCriteria`` so a posting
matches here exactly when it would have matched in the standalone digest:

- include keywords: at least one must appear as a whole word (title only, or title
  or description). Empty means "everything".
- exclude keywords: none may appear as a whole word in the *title*.
- locations: at least one posting location must contain one of these, ignoring
  case and punctuation. Empty means "anywhere".
- remote: ``any``, or the exact workplace type required.
"""

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.domain.postings import Posting

MAX_COMPANIES_PER_USER = 50
MAX_KEYWORDS = 50
MAX_KEYWORD_CHARS = 80
MAX_LOCATIONS = 50

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


class WatchlistValidationError(ValueError):
    """The watchlist change breaks a business rule (as opposed to a malformed request)."""


class Platform(StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"


class Region(StrEnum):
    GLOBAL = "global"
    EU = "eu"


class RemoteType(StrEnum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"
    UNKNOWN = "unknown"


class RemotePreference(StrEnum):
    ANY = "any"
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"

    def accepts(self, remote: RemoteType) -> bool:
        return self is RemotePreference.ANY or self.value == remote.value


@dataclass(frozen=True, slots=True)
class CompanyBoard:
    """One company's job board on one platform. ``target_key`` excludes the region,
    matching the watcher's board identity (``platform:token``)."""

    platform: Platform
    token: str
    region: Region = Region.GLOBAL
    company_name: str | None = None

    def __post_init__(self) -> None:
        if not _TOKEN.match(self.token):
            raise WatchlistValidationError(
                f"Invalid board token '{self.token}' (letters, digits, '.', '_' and '-' only)."
            )
        if self.region is not Region.GLOBAL and self.platform is not Platform.LEVER:
            raise WatchlistValidationError(f"Region '{self.region.value}' is only supported for lever boards.")

    @property
    def target_key(self) -> str:
        return f"{self.platform.value}:{self.token}"


@dataclass(frozen=True, slots=True)
class MatchCriteria:
    include_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()
    title_only: bool = False
    locations: tuple[str, ...] = ()
    remote: RemotePreference = RemotePreference.ANY

    def __post_init__(self) -> None:
        object.__setattr__(self, "include_keywords", _clean(self.include_keywords, "include keywords"))
        object.__setattr__(self, "exclude_keywords", _clean(self.exclude_keywords, "exclude keywords"))
        object.__setattr__(self, "locations", _clean(self.locations, "locations", limit=MAX_LOCATIONS))

    def matches(self, posting: "Posting") -> bool:
        return (
            self.remote.accepts(posting.remote)
            and self._matches_location(posting)
            and not _contains_any(posting.title, self.exclude_keywords)
            and self._matches_include(posting)
        )

    def _matches_include(self, posting: "Posting") -> bool:
        if not self.include_keywords:
            return True
        return _contains_any(posting.title, self.include_keywords) or (
            not self.title_only and _contains_any(posting.description_text, self.include_keywords)
        )

    def _matches_location(self, posting: "Posting") -> bool:
        if not self.locations:
            return True
        wanted = [_normalize_location(location) for location in self.locations]
        return any(any(want in _normalize_location(actual) for want in wanted) for actual in posting.locations)


def _clean(values: tuple[str, ...], label: str, *, limit: int = MAX_KEYWORDS) -> tuple[str, ...]:
    cleaned = tuple(dict.fromkeys(value.strip() for value in values if value and value.strip()))
    if len(cleaned) > limit:
        raise WatchlistValidationError(f"At most {limit} {label} are allowed.")
    if any(len(value) > MAX_KEYWORD_CHARS for value in cleaned):
        raise WatchlistValidationError(f"Each of the {label} can be at most {MAX_KEYWORD_CHARS} characters.")
    return cleaned


def _contains_any(text: str | None, keywords: tuple[str, ...]) -> bool:
    if not text:
        return False
    return any(
        re.search(rf"(?<![\w]){re.escape(keyword)}(?![\w])", text, flags=re.IGNORECASE | re.UNICODE)
        for keyword in keywords
    )


def _normalize_location(location: str) -> str:
    return re.sub(r"[^\w]+", " ", location.lower(), flags=re.UNICODE).strip()


@dataclass(frozen=True, slots=True)
class Watchlist:
    user_id: str
    companies: tuple[CompanyBoard, ...] = ()
    criteria: MatchCriteria = MatchCriteria()
    updated_at: datetime | None = None

    def with_company(self, board: CompanyBoard, now: datetime) -> "Watchlist":
        companies = (*(c for c in self.companies if c.target_key != board.target_key), board)
        if len(companies) > MAX_COMPANIES_PER_USER:
            raise WatchlistValidationError(f"You can watch at most {MAX_COMPANIES_PER_USER} companies.")
        return replace(self, companies=companies, updated_at=now)

    def without_company(self, target_key: str, now: datetime) -> "Watchlist":
        return replace(
            self,
            companies=tuple(c for c in self.companies if c.target_key != target_key),
            updated_at=now,
        )

    def with_criteria(self, criteria: MatchCriteria, now: datetime) -> "Watchlist":
        return replace(self, criteria=criteria, updated_at=now)


@dataclass(frozen=True, slots=True)
class WatchTarget:
    """A board plus the users subscribed to it (the ``targets`` container document)."""

    board: CompanyBoard
    user_ids: tuple[str, ...] = ()

    @property
    def target_key(self) -> str:
        return self.board.target_key
