"""The tools that act as the signed-in person."""

import json

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from app.auth.okta import okta_session

from .conftest import COMMENT, POST

pytestmark = pytest.mark.usefixtures("signed_in")


async def test_calls_carry_the_token(client: Client, fake_blog) -> None:
    """The API sees the signed-in person, but only where that is needed."""
    await client.call_tool("list_my_posts", {})
    await client.call_tool("list_posts", {})
    mine, public = fake_blog.requests
    assert mine.headers["Authorization"] == "Bearer test-token"
    assert "Authorization" not in public.headers


async def test_create_post_sends_the_text(client: Client, fake_blog) -> None:
    """A new post reaches the API, which decides about its approval."""
    fake_blog.answers["/api/v1/me/posts"] = httpx.Response(201, json=POST)
    values = {"title": "New", "content": "Text", "tags": ["RAG"]}
    await client.call_tool("create_post", values)
    request = fake_blog.requests[0]
    assert (request.method, request.url.path) == ("POST", "/api/v1/me/posts")
    assert json.loads(request.content) == {**values, "summary": ""}


async def test_update_post_keeps_other_values(client: Client, fake_blog) -> None:
    """Changing the title doesn't lose the text, address, image or tags."""
    await client.call_tool("update_post", {"post_id": 1, "title": "Better"})
    request = fake_blog.requests[1]
    assert (request.method, request.url.path) == ("PUT", "/api/v1/me/posts/1")
    assert json.loads(request.content) == {
        "title": "Better",
        "content": "Hello **world**",
        "summary": "A summary",
        "slug": "first-post",
        "cover_image": None,
        "tags": ["Python"],
    }


async def test_get_my_post_reads_a_draft(client: Client, fake_blog) -> None:
    """The person's own address is used, because drafts aren't public."""
    result = await client.call_tool("get_my_post", {"post_id": 1})
    assert result.structured_content["content"] == "Hello **world**"
    assert fake_blog.requests[0].url.path == "/api/v1/me/posts/1"


async def test_delete_post_uses_the_own_posts(client: Client, fake_blog) -> None:
    """Only the address for own posts is used, so the API checks who wrote it."""
    fake_blog.answers["/api/v1/me/posts/1"] = httpx.Response(204)
    result = await client.call_tool("delete_post", {"post_id": 1})
    assert "deleted" in result.content[0].text
    request = fake_blog.requests[0]
    assert (request.method, request.url.path) == ("DELETE", "/api/v1/me/posts/1")

    with pytest.raises(ToolError, match="doesn't exist"):
        await client.call_tool("delete_post", {"post_id": 2})


async def test_add_comment_says_that_it_waits(client: Client, fake_blog) -> None:
    """The answer shows whether the comment still waits for approval."""
    waiting = {**COMMENT, "is_hidden": True}
    path = "/api/v1/posts/first-post/comments"
    fake_blog.answers[path] = httpx.Response(201, json=waiting)
    values = {"slug": "first-post", "body": "Nice"}
    result = await client.call_tool("add_comment", values)
    assert result.structured_content["is_hidden"] is True


async def test_ask_blog_returns_answer_and_sources(client: Client, fake_blog) -> None:
    """The assistant's answer names its documents and posts."""
    answer = {
        "session_id": "abc",
        "question": "Who approves posts?",
        "answer": "A moderator.",
        "sources": [
            {"filename": "faq.pdf", "page": 1, "title": None, "url": None},
            {
                "filename": None,
                "page": None,
                "title": "First post",
                "url": "https://blog.example/posts/first-post",
            },
        ],
    }
    fake_blog.answers["/api/v1/chat"] = httpx.Response(200, json=answer)
    result = await client.call_tool("ask_blog", {"question": "Who approves posts?"})
    assert result.structured_content == answer


async def test_switched_off_assistant_is_explained(client: Client) -> None:
    """The API has no chat address while CHAT_ENABLED is false."""
    with pytest.raises(ToolError, match="assistant is switched off"):
        await client.call_tool("ask_blog", {"question": "Hello?"})


async def test_refused_token_is_forgotten(client: Client, fake_blog) -> None:
    """After a 401 answer, the next call signs in again."""
    refusal = {"error": {"message": "The access token is not valid here."}}
    fake_blog.answers["/api/v1/me/posts"] = httpx.Response(401, json=refusal)
    with pytest.raises(ToolError, match="not valid here"):
        await client.call_tool("list_my_posts", {})
    assert okta_session.access_token == ""


async def test_invalid_values_are_explained(client: Client, fake_blog) -> None:
    """The assistant learns which value the API refused."""
    details = [{"field": "body.tags", "message": "Too short"}]
    error = {"message": "Validation failed", "details": details}
    fake_blog.answers["/api/v1/me/posts"] = httpx.Response(422, json={"error": error})
    with pytest.raises(ToolError, match="Validation failed body.tags: Too short"):
        await client.call_tool("create_post", {"title": "A", "content": "B"})
