"""HMAC request signing for the watcher's internal endpoints (ADR 0006).

The watcher signs ``timestamp + "\\n" + method + "\\n" + path + "\\n" + sha256_hex(body)``
with a shared secret and sends ``X-Watcher-Timestamp`` / ``X-Watcher-Signature``.
Two secrets may be active at once so the secret can be rotated without downtime:
the current secret and, during rotation, the previous one.
"""

import hashlib
import hmac
from collections.abc import Mapping, Sequence
from datetime import datetime

TIMESTAMP_HEADER = "x-watcher-timestamp"
SIGNATURE_HEADER = "x-watcher-signature"
MAX_CLOCK_SKEW_SECONDS = 300


class WatcherAuthError(Exception):
    """The internal request is not authentically from the watcher (HTTP 401)."""


def sign(secret: str, *, timestamp: int, method: str, path: str, body: bytes) -> str:
    """The signature the watcher computes; exposed for tests and local tooling."""
    message = f"{timestamp}\n{method.upper()}\n{path}\n{hashlib.sha256(body).hexdigest()}"
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify_watcher_request(
    *,
    headers: Mapping[str, str],
    method: str,
    path: str,
    body: bytes,
    secrets: Sequence[str],
    now: datetime,
) -> None:
    """Raise ``WatcherAuthError`` unless the request carries a valid, fresh signature.

    User bearer tokens are not accepted here: only the HMAC headers count, so a
    signed-in user's token presented to an internal endpoint is simply missing
    credentials. When no secret is configured the endpoints fail closed.
    """
    active = [secret for secret in secrets if secret]
    if not active:
        raise WatcherAuthError("Internal endpoints are not configured on this server.")
    timestamp_raw = headers.get(TIMESTAMP_HEADER, "").strip()
    signature = headers.get(SIGNATURE_HEADER, "").strip().lower()
    if not timestamp_raw or not signature:
        raise WatcherAuthError("Missing watcher signature headers.")
    try:
        timestamp = int(timestamp_raw)
    except ValueError:
        raise WatcherAuthError("Invalid watcher timestamp.") from None
    if abs(int(now.timestamp()) - timestamp) > MAX_CLOCK_SKEW_SECONDS:
        raise WatcherAuthError("Watcher timestamp is outside the accepted window.")
    expected = [sign(secret, timestamp=timestamp, method=method, path=path, body=body) for secret in active]
    if not any(hmac.compare_digest(signature, candidate) for candidate in expected):
        raise WatcherAuthError("Invalid watcher signature.")
