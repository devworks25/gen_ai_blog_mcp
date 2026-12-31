"""The tools and resources of the servers."""

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp import MCPError


async def test_list_posts_sends_page_and_tag(client: Client, fake_blog) -> None:
    """The page and tag reach the API, and the list has no content."""
    values = {"page": 2, "page_size": 5, "tag": "python"}
    result = await client.call_tool("list_posts", values)
    sent = dict(fake_blog.requests[0].url.params)
    assert sent == {"page": "2", "page_size": "5", "tag": "python", "search": ""}
    post = result.structured_content["data"][0]
    assert post["slug"] == "first-post"
    assert "content" not in post


async def test_search_posts_sends_the_words(client: Client, fake_blog) -> None:
    """Special characters in the search reach the API unchanged."""
    await client.call_tool("search_posts", {"search": "100% R&D"})
    assert fake_blog.requests[0].url.params["search"] == "100% R&D"


async def test_get_post_returns_the_content(client: Client) -> None:
    """A single post includes its content."""
    result = await client.call_tool("get_post", {"slug": "first-post"})
    assert result.structured_content["content"] == "Hello **world**"


async def test_list_comments_shows_the_writer(client: Client) -> None:
    """A comment includes its text and who wrote it."""
    result = await client.call_tool("list_comments", {"slug": "first-post"})
    comment = result.structured_content["result"][0]
    assert comment["body"] == "Great post"
    assert comment["account"]["display_name"] == "Sam"


async def test_post_resources(client: Client) -> None:
    """The latest posts and a single post can be read as resources."""
    latest = await client.read_resource("blog://posts")
    assert "first-post" in latest[0].text
    post = await client.read_resource("blog://posts/first-post")
    assert post[0].text == "# First post\n\nHello **world**"


async def test_missing_post_is_explained(client: Client) -> None:
    """The assistant sees the API's own message."""
    for tool in ("get_post", "list_comments"):
        with pytest.raises(ToolError, match="doesn't exist or isn't published"):
            await client.call_tool(tool, {"slug": "missing"})
    with pytest.raises(MCPError, match="doesn't exist or isn't published"):
        await client.read_resource("blog://posts/missing")


@pytest.mark.parametrize("slug", ["", "..", "../admin/posts", "a/b", "a?b", "%2e%2e"])
async def test_slug_cannot_leave_the_posts(
    client: Client, fake_blog, slug: str
) -> None:
    """A slug can't be used to reach another address of the API."""
    for tool in ("get_post", "list_comments"):
        with pytest.raises(ToolError):
            await client.call_tool(tool, {"slug": slug})
    assert fake_blog.requests == []


@pytest.mark.parametrize("slug", ["..", "%2e%2e%2fadmin", "a%3fb"])
async def test_resource_cannot_leave_the_posts(
    client: Client, fake_blog, slug: str
) -> None:
    """The address of a resource can't be used for that either."""
    with pytest.raises(MCPError):
        await client.read_resource(f"blog://posts/{slug}")
    assert fake_blog.requests == []


@pytest.mark.parametrize("values", [{"page": 0}, {"page_size": 101}])
async def test_invalid_pages_are_refused(client: Client, fake_blog, values) -> None:
    """Values outside the API's limits never reach it."""
    with pytest.raises(ToolError):
        await client.call_tool("list_posts", values)
    assert fake_blog.requests == []


async def test_outage_is_explained(client: Client, fake_blog) -> None:
    """The assistant learns that the blog is down when the answer isn't JSON."""
    fake_blog.answers["/api/v1/posts"] = httpx.Response(502, text="<html>")
    with pytest.raises(ToolError, match="can't be reached right now"):
        await client.call_tool("list_posts", {})
