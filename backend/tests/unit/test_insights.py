from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.insights import (
    SkillDemand,
    applied_at,
    compare_skills,
    furthest_stage,
    status_funnel,
    time_to_apply,
    top_companies,
    weekly_matches,
)
from app.domain.postings import Match, MatchStatus, StatusChange

S = MatchStatus
START = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)  # a Monday


def match(*statuses: MatchStatus, created: datetime = START, company: str | None = "Acme") -> Match:
    """One status change per day after the match was created."""
    history = tuple(
        StatusChange(status, created + timedelta(days=day)) for day, status in enumerate((S.NEW, *statuses))
    )
    return Match(
        user_id="u1",
        posting_key="lever:acme-inc:1",
        target_key="lever:acme-inc",
        title="Engineer",
        company=company,
        locations=(),
        url=None,
        status=history[-1].status,
        history=history,
        created_at=created,
        updated_at=created,
    )


@pytest.mark.parametrize(
    ("history", "stage", "applied_after_days"),
    [
        ((), S.NEW, None),
        ((S.SAVED,), S.SAVED, None),
        ((S.SAVED, S.APPLIED), S.APPLIED, 2),
        ((S.APPLIED, S.INTERVIEWING, S.REJECTED), S.INTERVIEWING, 1),
        ((S.APPLIED, S.DISMISSED), S.APPLIED, 1),
        # Applied by mistake and taken back: it never happened.
        ((S.APPLIED, S.SAVED), S.SAVED, None),
        ((S.APPLIED, S.SAVED, S.APPLIED), S.APPLIED, 3),
        # Correcting a later stage keeps the original date.
        ((S.APPLIED, S.INTERVIEWING, S.APPLIED), S.APPLIED, 1),
    ],
)
def test_stage_and_applied_date_ignore_corrections_and_outcomes(
    history: tuple[MatchStatus, ...], stage: MatchStatus, applied_after_days: int | None
) -> None:
    subject = match(*history)

    assert furthest_stage(subject) is stage
    expected = None if applied_after_days is None else START + timedelta(days=applied_after_days)
    assert applied_at(subject) == expected


def test_funnel_counts_every_stage_passed() -> None:
    funnel = status_funnel([match(), match(S.SAVED), match(S.APPLIED), match(S.APPLIED, S.OFFER, S.REJECTED)])

    assert [(entry.stage, entry.count) for entry in funnel] == [
        (S.NEW, 4),
        (S.SAVED, 3),
        (S.APPLIED, 2),
        (S.INTERVIEWING, 1),
        (S.OFFER, 1),
    ]


def test_weeks_are_utc_mondays_with_gaps_filled() -> None:
    sunday_night = START - timedelta(hours=10)
    weeks = weekly_matches([match(), match(created=sunday_night), match(created=START - timedelta(weeks=30))], START)

    assert len(weeks) == 12
    assert weeks[-1].week_start == date(2026, 12, 7)
    assert [week.matches for week in weeks] == [0] * 10 + [1, 1]


def test_companies_fall_back_to_the_board_name() -> None:
    companies = top_companies([match(S.APPLIED), match(), match(company=None)])

    assert [(entry.company, entry.matches, entry.applied) for entry in companies] == [
        ("Acme", 2, 1),
        ("acme-inc", 1, 0),
    ]


def test_median_days_to_applied() -> None:
    assert time_to_apply([match()]).median_days is None

    result = time_to_apply([match(S.APPLIED), match(S.SAVED, S.APPLIED), match()])
    assert (result.median_days, result.applications) == (1.5, 2)


def test_skills_are_ranked_by_demand_and_split_by_the_resume() -> None:
    result = compare_skills(
        [frozenset({"Python", "Kafka"}), frozenset({"Python", "AWS"}), frozenset({"AWS"})], frozenset({"Python"})
    )

    assert result.covered == (SkillDemand("Python", 2),)
    assert result.missing == (SkillDemand("AWS", 2), SkillDemand("Kafka", 1))
