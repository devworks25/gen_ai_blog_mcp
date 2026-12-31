"""The blog API calls for published posts."""

from typing import Any
from urllib.parse import quote

from app.clients.blog_api import send_request


async def fetch_posts(
    page: int, page_size: int, tag: str = "", search: str = ""
) -> dict[str, Any]:
    """Read one page of published posts, newest first.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page.
        tag: Only posts with this tag slug. Empty for all.
        search: Words to look for. Empty for all.

    Returns:
        The page of posts and the total number of matches.
    """
    parameters = {"page": page, "page_size": page_size, "tag": tag, "search": search}
    return await send_request("GET", "posts", params=parameters)


async def fetch_post(slug: str) -> dict[str, Any]:
    """Read one published post.

    Args:
        slug: The post's web address part.

    Returns:
        The complete post.
    """
    return await send_request("GET", f"posts/{quote(slug, safe='')}")
