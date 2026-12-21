from datetime import UTC, datetime

import pytest

from app.auth.watcher import WatcherAuthError, sign, verify_watcher_request

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
BODY = b'{"events":[]}'


SECRET = "s3cret"


def headers(secret: str = SECRET, timestamp: int | None = None, body: bytes = BODY) -> dict[str, str]:
    ts = int(NOW.timestamp()) if timestamp is None else timestamp
    return {
        "x-watcher-timestamp": str(ts),
        "x-watcher-signature": sign(secret, timestamp=ts, method="POST", path="/internal/postings:batch", body=body),
    }


def verify(hdrs: dict[str, str], secrets: tuple[str, ...] = (SECRET,), body: bytes = BODY) -> None:
    verify_watcher_request(
        headers=hdrs, method="POST", path="/internal/postings:batch", body=body, secrets=secrets, now=NOW
    )


def test_valid_signature_passes() -> None:
    verify(headers())


def test_previous_secret_accepted_during_rotation() -> None:
    verify(headers(secret="old"), secrets=("new", "old"))


@pytest.mark.parametrize(
    "hdrs",
    [
        {},
        {"authorization": "Bearer <redacted>"},
        headers(secret="wrong"),
        headers(timestamp=int(NOW.timestamp()) - 301),
        headers(timestamp=int(NOW.timestamp()) + 301),
        {"x-watcher-timestamp": "soon", "x-watcher-signature": "ab" * 32},
    ],
)
def test_bad_credentials_rejected(hdrs: dict[str, str]) -> None:
    with pytest.raises(WatcherAuthError):
        verify(hdrs)


def test_tampered_body_rejected() -> None:
    with pytest.raises(WatcherAuthError):
        verify(headers(), body=b'{"events":[1]}')


def test_unconfigured_secret_fails_closed() -> None:
    with pytest.raises(WatcherAuthError, match="not configured"):
        verify(headers(), secrets=("", ""))
