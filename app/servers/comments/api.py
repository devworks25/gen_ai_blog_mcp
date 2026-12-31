"""The blog API calls for approved comments."""

from typing import Any
from urllib.parse import quote

from app.clients.blog_api import send_request


async def fetch_comments(slug: str) -> list[dict[str, Any]]:
    """Read the approved comments on a published post, oldest first.

    Args:
        slug: The post's web address part.

    Returns:
        The comments.
    """
    return await send_request("GET", f"posts/{quote(slug, safe='')}/comments")
