"""Reads the running blog through the gateway. Nothing is changed."""

import httpx
import pytest
from fastmcp import Client

from app.core.config import get_settings

API_URL = f"{get_settings().blog_api_url.rstrip('/')}/api/v1"


@pytest.fixture
def newest_post() -> dict:
    """Read the newest post directly from the API, or skip the test.

    Returns:
        The complete post.
    """
    try:
        posts = httpx.get(f"{API_URL}/posts").json()["data"]
    except httpx.TransportError:
        pytest.skip("The blog API isn't running")
    if not posts:
        pytest.skip("The blog has no published posts")
    return httpx.get(f"{API_URL}/posts/{posts[0]['slug']}").json()


async def test_posts_match_the_api(client: Client, newest_post: dict) -> None:
    """Every way to read a post gives what the API gives."""
    slug = newest_post["slug"]
    post = await client.call_tool("get_post", {"slug": slug})
    assert post.structured_content == newest_post

    listed = await client.call_tool("list_posts", {})
    assert listed.structured_content["data"][0]["slug"] == slug

    words = {"search": newest_post["title"][:100]}
    found = await client.call_tool("search_posts", words)
    assert slug in [match["slug"] for match in found.structured_content["data"]]

    resource = await client.read_resource(f"blog://posts/{slug}")
    assert newest_post["content"] in resource[0].text


async def test_comments_match_the_api(client: Client, newest_post: dict) -> None:
    """The comments are the ones that the API returns."""
    slug = newest_post["slug"]
    result = await client.call_tool("list_comments", {"slug": slug})
    comments = httpx.get(f"{API_URL}/posts/{slug}/comments").json()
    assert result.structured_content["result"] == comments
