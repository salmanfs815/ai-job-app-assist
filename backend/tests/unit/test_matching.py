import pytest

from app.domain.postings import Posting
from app.domain.watchlist import MatchCriteria, Platform, RemotePreference, RemoteType


def posting(**overrides: object) -> Posting:
    values: dict[str, object] = {
        "key": "greenhouse:acme:1",
        "platform": Platform.GREENHOUSE,
        "token": "acme",
        "external_id": "1",
        "company": "Acme",
        "title": "Senior Backend Engineer",
        "locations": ("Vancouver, BC",),
        "remote": RemoteType.HYBRID,
        "description_text": "Build Java services and internal tools with our staff.",
    }
    values.update(overrides)
    return Posting(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("criteria", "candidate", "expected"),
    [
        (MatchCriteria(), posting(), True),
        (MatchCriteria(include_keywords=("backend",)), posting(), True),
        (MatchCriteria(include_keywords=("frontend",)), posting(), False),
        # Whole words only: java does not match JavaScript, intern does not match internal.
        (MatchCriteria(include_keywords=("java",)), posting(title="JavaScript Developer", description_text=""), False),
        (MatchCriteria(include_keywords=("java",)), posting(title="Engineer", description_text="Java services"), True),
        (MatchCriteria(include_keywords=("java",), title_only=True), posting(title="Engineer"), False),
        # Excludes apply to the title only, never the description.
        (MatchCriteria(exclude_keywords=("staff",)), posting(), True),
        (MatchCriteria(exclude_keywords=("senior",)), posting(), False),
        (MatchCriteria(exclude_keywords=("intern",)), posting(title="Internal Tools Engineer"), True),
        # Locations ignore case and punctuation; substring of a posting location.
        (MatchCriteria(locations=("vancouver",)), posting(), True),
        (MatchCriteria(locations=("Remote Canada",)), posting(locations=("Remote - Canada",)), True),
        (MatchCriteria(locations=("Toronto",)), posting(), False),
        (MatchCriteria(remote=RemotePreference.HYBRID), posting(), True),
        (MatchCriteria(remote=RemotePreference.REMOTE), posting(), False),
        (MatchCriteria(remote=RemotePreference.ANY), posting(remote=RemoteType.UNKNOWN), True),
    ],
)
def test_matching_table(criteria: MatchCriteria, candidate: Posting, expected: bool) -> None:
    assert criteria.matches(candidate) is expected


def test_criteria_cleaning_dedupes_and_strips() -> None:
    criteria = MatchCriteria(include_keywords=(" backend ", "backend", "", "java"))
    assert criteria.include_keywords == ("backend", "java")
