from datetime import UTC, datetime, timedelta

import pytest

from app.domain.postings import InvalidStatusTransitionError, Match, MatchStatus, StatusChange

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
S = MatchStatus

ALLOWED = {
    S.NEW: {S.SAVED, S.APPLIED, S.DISMISSED},
    S.SAVED: {S.APPLIED, S.DISMISSED},
    S.APPLIED: {S.SAVED, S.INTERVIEWING, S.OFFER, S.REJECTED, S.DISMISSED},
    S.INTERVIEWING: {S.APPLIED, S.OFFER, S.REJECTED, S.DISMISSED},
    S.OFFER: {S.INTERVIEWING, S.REJECTED, S.DISMISSED},
    S.REJECTED: {S.APPLIED, S.INTERVIEWING, S.DISMISSED},
}


def match(*statuses: MatchStatus, closed: bool = False) -> Match:
    history = tuple(StatusChange(status, NOW) for status in (S.NEW, *statuses))
    return Match(
        user_id="u1",
        posting_key="greenhouse:acme:1",
        target_key="greenhouse:acme",
        title="Engineer",
        company="Acme",
        locations=(),
        url=None,
        status=history[-1].status,
        history=history,
        created_at=NOW,
        updated_at=NOW,
        posting_closed=closed,
    )


@pytest.mark.parametrize("target", list(S))
@pytest.mark.parametrize("current", list(ALLOWED))
def test_every_transition_is_either_recorded_or_refused(current: MatchStatus, target: MatchStatus) -> None:
    before = match() if current is S.NEW else match(current)
    later = NOW + timedelta(days=1)

    if target is current:
        assert before.with_status(target, later) is before
    elif target in ALLOWED[current]:
        after = before.with_status(target, later)
        assert after.status is target
        assert after.history == (*before.history, StatusChange(target, later))
        assert after.updated_at == later
    else:
        with pytest.raises(InvalidStatusTransitionError) as error:
            before.with_status(target, later)
        assert set(error.value.allowed) == ALLOWED[current]


def test_undoing_a_dismissal_returns_to_the_previous_status_only() -> None:
    dismissed = match(S.APPLIED, S.DISMISSED)

    assert dismissed.allowed_statuses == (S.APPLIED,)
    assert dismissed.with_status(S.APPLIED, NOW).status is S.APPLIED
    with pytest.raises(InvalidStatusTransitionError):
        dismissed.with_status(S.OFFER, NOW)
    assert match(S.DISMISSED).allowed_statuses == (S.NEW,)


def test_a_closed_posting_still_moves_along_the_pipeline() -> None:
    after = match(S.APPLIED, closed=True).with_status(S.INTERVIEWING, NOW)

    assert after.status is S.INTERVIEWING
    assert after.posting_closed
