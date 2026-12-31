"""Questions without a sign-in, in every way the gateway can be reached."""

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from app.agents.limits import VisitorLimitError, VisitorLimits
from app.auth.okta import okta_session
from app.core.config import get_settings

from .conftest import ANSWER, create_token, run

QUESTION = {"question": "How long do refunds take?"}


async def test_claude_desktop_asks_without_sign_in(client: Client, fake_blog) -> None:
    """Asking never leads to a sign-in link, but writing still does."""
    assert (await client.call_tool("ask_blog", QUESTION)).structured_content == ANSWER
    assert "Authorization" not in fake_blog.requests[0].headers
    with pytest.raises(ToolError):
        await client.call_tool("list_my_posts", {})
    assert len(fake_blog.requests) == 1


@pytest.mark.usefixtures("signed_in")
async def test_public_address_passes_on_the_visitor(
    web_app, connect, fake_blog
) -> None:
    """The API learns the visitor's address, and never Claude Desktop's token."""
    async with run(web_app), connect("/mcp") as client:
        await client.call_tool("ask_blog", QUESTION)
    headers = fake_blog.requests[0].headers
    assert headers["X-Forwarded-For"] == "127.0.0.1"
    assert "Authorization" not in headers
    assert okta_session.access_token == "test-token"


async def test_personal_address_asks_as_the_person(web_app, connect, fake_blog) -> None:
    """A signed-in person asks with their own token, so no visitor limit applies."""
    token = create_token("dana")
    async with run(web_app), connect("/me/mcp", token) as client:
        await client.call_tool("ask_blog", QUESTION)
    assert fake_blog.requests[0].headers["Authorization"] == f"Bearer {token}"


async def test_limit_of_the_blog_is_explained(client: Client, fake_blog) -> None:
    """The visitor reads why there is no answer."""
    refusal = {"error": {"message": "Try again in an hour."}}
    fake_blog.answers["/api/v1/chat"] = httpx.Response(429, json=refusal)
    with pytest.raises(ToolError, match="Try again in an hour"):
        await client.call_tool("ask_blog", QUESTION)


def test_visitor_limits(monkeypatch) -> None:
    """Each visitor and all together have a limit, which ends with the hour or day."""
    settings = get_settings()
    monkeypatch.setattr(settings, "visitor_question_length", 5)
    monkeypatch.setattr(settings, "visitor_questions_per_hour", 2)
    monkeypatch.setattr(settings, "visitor_questions_per_day", 3)
    limits = VisitorLimits()
    with pytest.raises(VisitorLimitError, match="5 characters"):
        limits.count_message("a", "123456")
    limits.count_message("a", "Hi")
    limits.count_message("a", "Hi")
    with pytest.raises(VisitorLimitError, match="in an hour"):
        limits.count_message("a", "Hi")
    limits.count_message("b", "Hi")
    with pytest.raises(VisitorLimitError, match="tomorrow"):
        limits.count_message("c", "Hi")
    limits.hour -= 1
    limits.day -= 1
    limits.count_message("a", "Hi")
