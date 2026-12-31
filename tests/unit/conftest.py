"""Stand-ins for the blog API and for Okta's keys, so unit tests need neither."""

import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import httpx
import httpx2
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server.auth.providers.jwt import JWTVerifier, RSAKeyPair
from starlette.applications import Starlette

from app.auth.okta import okta_session
from app.clients import blog_api
from app.core.config import get_settings
from app.gateway import web

CREATED_AT = "2026-12-30T12:00:00Z"
SUMMARY = {
    "id": 1,
    "title": "First post",
    "slug": "first-post",
    "summary": "A summary",
    "cover_image": None,
    "status": "published",
    "author_name": "Dana",
    "tags": [{"name": "Python", "slug": "python"}],
    "published_at": CREATED_AT,
    "created_at": CREATED_AT,
    "updated_at": CREATED_AT,
}
POST = {**SUMMARY, "content": "Hello **world**"}
COMMENT = {
    "id": 1,
    "body": "Great post",
    "created_at": CREATED_AT,
    "account": {"id": 1, "display_name": "Sam", "role": "user"},
    "is_hidden": False,
}
ANSWER = {
    "session_id": "abc",
    "question": "How long do refunds take?",
    "answer": "Refunds take 5 days.",
    "sources": [
        {"filename": "faq.pdf", "page": 1, "title": None, "url": None},
        {"filename": "faq.pdf", "page": 2, "title": None, "url": None},
        {
            "filename": None,
            "page": None,
            "title": "[Test] First post",
            "url": "https://blog.example/posts/first-post",
        },
    ],
}
NOT_FOUND = {"error": {"message": "This post doesn't exist or isn't published."}}


class FakeBlogApi:
    """Answers like the blog API and remembers every request."""

    def __init__(self) -> None:
        """Prepare the answers. A test can replace them."""
        self.requests: list[httpx.Request] = []
        post_list = {"data": [SUMMARY], "total": 1, "page": 1, "page_size": 10}
        self.answers = {
            "/api/v1/posts": httpx.Response(200, json=post_list),
            "/api/v1/posts/first-post": httpx.Response(200, json=POST),
            "/api/v1/posts/first-post/comments": httpx.Response(200, json=[COMMENT]),
            "/api/v1/me/posts": httpx.Response(200, json=post_list),
            "/api/v1/me/posts/1": httpx.Response(200, json=POST),
            "/api/v1/chat": httpx.Response(200, json=ANSWER),
        }

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Answer one request.

        Args:
            request: The request.

        Returns:
            The prepared answer, or a 404 answer.
        """
        self.requests.append(request)
        path = request.url.path
        # A test can prepare a different answer for a change, such as "DELETE /path".
        not_found = httpx.Response(404, json=NOT_FOUND)
        answer = self.answers.get(path, not_found)
        return self.answers.get(f"{request.method} {path}", answer)


@pytest.fixture(autouse=True)
def fake_blog(monkeypatch: pytest.MonkeyPatch) -> FakeBlogApi:
    """Replace the blog API in every unit test.

    Args:
        monkeypatch: Pytest's patching helper.

    Returns:
        The stand-in.
    """
    fake = FakeBlogApi()

    def open_fake_client() -> httpx.AsyncClient:
        """Open a client that talks to the stand-in."""
        return httpx.AsyncClient(
            base_url="http://blog.test/api/v1/",
            transport=httpx.MockTransport(fake.handle_request),
        )

    monkeypatch.setattr(blog_api, "open_http_client", open_fake_client)
    return fake


@pytest.fixture
def signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend that a person has signed in with Okta.

    Args:
        monkeypatch: Pytest's patching helper.
    """
    monkeypatch.setattr(okta_session, "access_token", "test-token")
    monkeypatch.setattr(okta_session, "expires_at", time.time() + 3600)


ISSUER = "https://okta.test/oauth2/blog"
OKTA_KEYS = RSAKeyPair.generate()


def create_token(person: str, **changes: object) -> str:
    """Create an access token like Okta's.

    Args:
        person: Who the token belongs to.
        **changes: Values that replace the right ones.

    Returns:
        The token.
    """
    values = {"issuer": ISSUER, "audience": "api://blog", **changes}
    return OKTA_KEYS.create_token(subject=person, **values)


@pytest.fixture
def web_app(monkeypatch: pytest.MonkeyPatch) -> Starlette:
    """Build the web app, with our own key in place of Okta's.

    Args:
        monkeypatch: Pytest's patching helper.

    Returns:
        The app. Each test starts it with run().
    """

    def create_test_check() -> JWTVerifier:
        """Check tokens like the real one, without downloading Okta's keys."""
        return JWTVerifier(
            public_key=OKTA_KEYS.public_key, issuer=ISSUER, audience="api://blog"
        )

    monkeypatch.setattr(get_settings(), "okta_issuer", ISSUER)
    monkeypatch.setattr(web, "create_token_check", create_test_check)
    return web.create_web_app()


def run(app: Starlette) -> AbstractAsyncContextManager:
    """Start the app like a server does, for as long as the block runs.

    Args:
        app: The web app.

    Returns:
        The running app's context.
    """
    return app.router.lifespan_context(app)


@pytest.fixture
def connect(web_app: Starlette) -> Callable[..., Client]:
    """Give a test a way to connect to the web app without a network.

    Args:
        web_app: The running app.

    Returns:
        A function that takes the path and the token.
    """

    def open_web_client(**options: object) -> httpx2.AsyncClient:
        """Open an HTTP client that talks to the app directly."""
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(web_app), **options)

    def create_client(path: str, token: str | None = None) -> Client:
        """Create an MCP client for one address."""
        transport = StreamableHttpTransport(
            f"http://localhost{path}", auth=token, httpx_client_factory=open_web_client
        )
        return Client(transport)

    return create_client
