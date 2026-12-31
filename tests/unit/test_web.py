"""The web addresses: reading for everyone, and all tools with a person's own token."""

import httpx2
import pytest
from fastmcp.server.auth.providers.jwt import RSAKeyPair

from app.auth.okta import okta_session
from app.core.config import get_settings
from app.gateway import web

from .conftest import ISSUER, create_token, run
from .test_gateway import READING_TOOLS, SIGNED_IN_TOOLS


async def test_public_address_offers_only_reading(web_app, connect) -> None:
    """The address for everyone has no tool that writes, with or without a token."""
    async with run(web_app):
        for token in (None, create_token("dana")):
            async with connect("/mcp", token) as client:
                tools = await client.list_tools()
            assert sorted(tool.name for tool in tools) == READING_TOOLS


async def test_personal_address_offers_everything(web_app, connect) -> None:
    """A signed-in person gets the reading and the writing tools."""
    async with run(web_app):
        async with connect("/me/mcp", create_token("dana")) as client:
            tools = await client.list_tools()
        assert sorted(tool.name for tool in tools) == sorted(
            READING_TOOLS + SIGNED_IN_TOOLS
        )


@pytest.mark.usefixtures("signed_in")
async def test_each_person_uses_their_own_token(web_app, connect, fake_blog) -> None:
    """Two people at the same time never act for each other or for Claude Desktop."""
    tokens = [create_token("dana"), create_token("sam")]
    async with run(web_app):
        async with (
            connect("/me/mcp", tokens[0]) as dana,
            connect("/me/mcp", tokens[1]) as sam,
        ):
            for client in (dana, sam, dana):
                await client.call_tool("list_my_posts", {})
        sent = [request.headers["Authorization"] for request in fake_blog.requests]
        assert sent == [f"Bearer {tokens[index]}" for index in (0, 1, 0)]


@pytest.mark.usefixtures("signed_in")
@pytest.mark.parametrize(
    "token",
    [
        None,
        "not-a-token",
        create_token("dana", audience="api://other"),
        create_token("dana", issuer="https://other.test"),
        create_token("dana", expires_in_seconds=-3600),
        RSAKeyPair.generate().create_token(issuer=ISSUER, audience="api://blog"),
    ],
    ids=["missing", "broken", "audience", "issuer", "expired", "forged"],
)
async def test_bad_tokens_are_refused(web_app, fake_blog, token) -> None:
    """Without a valid token there is no answer, even while Claude Desktop is used."""
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "list_my_posts", "arguments": {}},
    }
    async with run(web_app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(web_app)
        ) as browser:
            address = "http://localhost/me/mcp"
            response = await browser.post(address, json=call, headers=headers)
        assert response.status_code == 401
        assert fake_blog.requests == []
        assert okta_session.access_token == "test-token"


async def test_other_websites_are_refused(web_app) -> None:
    """A page in the browser can't use either address."""
    headers = {"Origin": "https://evil.test"}
    async with run(web_app):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(web_app)
        ) as browser:
            for path in ("/mcp", "/me/mcp"):
                address = f"http://localhost{path}"
                response = await browser.post(address, json={}, headers=headers)
                assert response.status_code == 403


async def test_without_okta_there_is_no_personal_address(monkeypatch) -> None:
    """Missing settings never lead to an address without a token check."""
    monkeypatch.setattr(get_settings(), "okta_issuer", "")
    app = web.create_web_app()
    assert [route.path for route in app.routes] == ["/mcp"]
