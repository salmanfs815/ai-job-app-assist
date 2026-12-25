import httpx
import pytest

from app.domain.watchlist import Platform, Region
from app.integrations.boards import BoardResolutionError, BoardResolver, detect_board, stub_board_resolver


def resolver(handler) -> BoardResolver:  # type: ignore[no-untyped-def]
    return BoardResolver(lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize(
    ("value", "platform", "token", "region"),
    [
        ("https://boards.greenhouse.io/acme", Platform.GREENHOUSE, "acme", Region.GLOBAL),
        ("https://job-boards.greenhouse.io/acme/jobs/123", Platform.GREENHOUSE, "acme", Region.GLOBAL),
        ("jobs.lever.co/acme", Platform.LEVER, "acme", Region.GLOBAL),
        ("https://jobs.eu.lever.co/acme/abc", Platform.LEVER, "acme", Region.EU),
        ("https://jobs.ashbyhq.com/acme", Platform.ASHBY, "acme", Region.GLOBAL),
    ],
)
def test_detect_board_patterns(value: str, platform: Platform, token: str, region: Region) -> None:
    board = detect_board(value)
    assert board is not None
    assert (board.platform, board.token, board.region) == (platform, token, region)


def test_detect_board_rejects_unknown_hosts_and_bare_tokens() -> None:
    assert detect_board("https://example.com/careers") is None
    assert detect_board("acme") is None


async def test_resolve_greenhouse_url_reports_company_and_roles() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "boards-api.greenhouse.io"
        return httpx.Response(200, json={"jobs": [{"company_name": "Acme Inc"}, {"company_name": "Acme Inc"}]})

    resolved = await resolver(handler).resolve("https://boards.greenhouse.io/acme")
    assert resolved.company_name == "Acme Inc"
    assert resolved.open_roles == 2
    assert resolved.board.company_name == "Acme Inc"


async def test_resolve_lever_eu_url_uses_eu_api() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.eu.lever.co"
        return httpx.Response(200, json=[{"id": "1"}])

    resolved = await resolver(handler).resolve("https://jobs.eu.lever.co/acme")
    assert resolved.board.region is Region.EU
    assert resolved.open_roles == 1


async def test_resolve_ashby_counts_listed_roles_only() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jobs": [{"isListed": True}, {"isListed": False}, {}]})

    resolved = await resolver(handler).resolve("https://jobs.ashbyhq.com/acme")
    assert resolved.open_roles == 2


async def test_resolve_bare_token_tries_platforms_in_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "boards-api.greenhouse.io":
            return httpx.Response(404, json={})
        return httpx.Response(200, json=[{"id": "1"}, {"id": "2"}])

    resolved = await resolver(handler).resolve("acme")
    assert resolved.board.platform is Platform.LEVER
    assert resolved.open_roles == 2


async def test_resolve_unknown_board_is_a_clean_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={})

    with pytest.raises(BoardResolutionError, match="No greenhouse board"):
        await resolver(handler).resolve("https://boards.greenhouse.io/nope")
    with pytest.raises(BoardResolutionError, match="No Greenhouse, Lever or Ashby board"):
        await resolver(handler).resolve("nope")


async def test_stub_resolver_answers_every_platform_without_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_network(*_args: object, **_kwargs: object) -> httpx.Response:
        raise AssertionError("the stub resolver must not open a connection")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    stub = stub_board_resolver()

    for url in ("https://boards.greenhouse.io/acme", "https://jobs.lever.co/acme", "https://jobs.ashbyhq.com/acme"):
        assert (await stub.resolve(url)).open_roles == 2
    with pytest.raises(BoardResolutionError):
        await stub.resolve("missing")
