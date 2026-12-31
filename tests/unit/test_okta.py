"""The sign-in with Okta, with a stand-in for Okta."""

import base64
import hashlib
from collections.abc import AsyncIterator
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import SecretStr

from app.auth import okta
from app.auth.okta import OktaSession
from app.core.config import get_settings
from app.core.errors import GatewayError


class FakeOkta:
    """Gives out a token and remembers the request for it."""

    def __init__(self) -> None:
        """Accept every code. A test can change the status."""
        self.status = 200
        self.token_form: dict[str, list[str]] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Answer the request for a token.

        Args:
            request: The request.

        Returns:
            The token.
        """
        self.token_form = parse_qs(request.content.decode())
        answer = {"access_token": "abc", "expires_in": 3600}
        return httpx.Response(self.status, json=answer)


@pytest.fixture
def fake_okta(monkeypatch: pytest.MonkeyPatch, unused_tcp_port: int) -> FakeOkta:
    """Replace Okta.

    Args:
        monkeypatch: Pytest's patching helper.
        unused_tcp_port: A free port for the callback.

    Returns:
        The stand-in.
    """
    fake = FakeOkta()
    settings = get_settings()
    monkeypatch.setattr(settings, "okta_issuer", "https://okta.test/oauth2/blog")
    monkeypatch.setattr(settings, "okta_client_id", "blog-client")
    monkeypatch.setattr(settings, "okta_client_secret", SecretStr("blog-secret"))
    monkeypatch.setattr(settings, "listen_host", "127.0.0.1")
    monkeypatch.setattr(settings, "okta_callback_port", unused_tcp_port)

    def open_fake_client() -> httpx.AsyncClient:
        """Open a client that talks to the stand-in."""
        return httpx.AsyncClient(transport=httpx.MockTransport(fake.handle_request))

    monkeypatch.setattr(okta, "open_http_client", open_fake_client)
    return fake


@pytest.fixture
async def session(fake_okta: FakeOkta) -> AsyncIterator[OktaSession]:
    """Give a test a session without a signed-in person.

    Args:
        fake_okta: Replaces Okta first.

    Yields:
        The session.
    """
    session = OktaSession()
    yield session
    if session.callback_server is not None:
        session.end_sign_in(session.callback_server)


async def ask_for_link(session: OktaSession) -> dict[str, list[str]]:
    """Ask for a token while nobody is signed in.

    Args:
        session: The session.

    Returns:
        The values in the sign-in link.
    """
    with pytest.raises(GatewayError, match="has to sign in first") as caught:
        await session.get_access_token()
    link = str(caught.value).rpartition(" ")[2]
    return parse_qs(urlsplit(link).query)


async def send_browser_back(**values: str) -> str:
    """Do what the browser does after Okta's page.

    Args:
        **values: The values that Okta adds to the callback address.

    Returns:
        The text that the person sees.
    """
    port = get_settings().okta_callback_port
    async with httpx.AsyncClient() as browser:
        address = f"http://127.0.0.1:{port}/auth/callback"
        return (await browser.get(address, params=values)).text


async def test_person_signs_in_once(session: OktaSession, fake_okta) -> None:
    """After the sign-in, every call gets the token."""
    link = await ask_for_link(session)
    page = await send_browser_back(state=link["state"][0], code="one-time-code")
    assert "You are signed in" in page
    assert await session.get_access_token() == "abc"
    assert fake_okta.token_form["code"] == ["one-time-code"]

    verifier = fake_okta.token_form["code_verifier"][0]
    verifier_hash = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(verifier_hash).decode().rstrip("=")
    assert link["code_challenge"] == [challenge]


async def test_link_stays_the_same_until_used(session: OktaSession) -> None:
    """Asking again before the sign-in is finished doesn't break the first link."""
    assert await ask_for_link(session) == await ask_for_link(session)


async def test_forged_answer_is_ignored(session: OktaSession, fake_okta) -> None:
    """An answer without the right state reaches neither Okta nor the session."""
    link = await ask_for_link(session)
    with pytest.raises(httpx.RemoteProtocolError):
        await send_browser_back(state="forged", code="bad")
    assert fake_okta.token_form == {}
    await send_browser_back(state=link["state"][0], code="good")
    assert await session.get_access_token() == "abc"


async def test_refused_person_gets_a_new_link(session: OktaSession, fake_okta) -> None:
    """A failed sign-in is explained in the browser, and can be repeated."""
    link = await ask_for_link(session)
    page = await send_browser_back(state=link["state"][0], error="access_denied")
    assert "Okta refused the sign-in" in page

    fake_okta.status = 400
    next_link = await ask_for_link(session)
    assert next_link["state"] != link["state"]
    page = await send_browser_back(state=next_link["state"][0], code="expired")
    assert "Okta didn't complete the sign-in" in page


async def test_only_one_sign_in_at_a_time(session: OktaSession) -> None:
    """A second gateway can't take the callback address of the first."""
    await ask_for_link(session)
    with pytest.raises(GatewayError, match="Another sign-in is still open"):
        await OktaSession().get_access_token()


async def test_missing_settings_are_explained(session, monkeypatch) -> None:
    """Without a client secret, there is no sign-in link."""
    monkeypatch.setattr(get_settings(), "okta_client_secret", SecretStr(""))
    with pytest.raises(GatewayError, match="isn't set up yet"):
        await session.get_access_token()
