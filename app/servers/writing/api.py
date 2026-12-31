"""The blog API calls for the signed-in person's posts and comments."""

from typing import Any
from urllib.parse import quote

from app.clients.blog_api import send_signed_in


async def fetch_my_posts(page: int, page_size: int) -> dict[str, Any]:
    """Read one page of the signed-in person's own posts, last edited first.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page.

    Returns:
        The page of posts and the total number of posts.
    """
    parameters = {"page": page, "page_size": page_size}
    return await send_signed_in("GET", "me/posts", params=parameters)


async def fetch_my_post(post_id: int) -> dict[str, Any]:
    """Read one of the signed-in person's own posts, published or not.

    Args:
        post_id: The post ID.

    Returns:
        The complete post.
    """
    return await send_signed_in("GET", f"me/posts/{post_id}")


async def send_new_post(post: dict[str, Any]) -> dict[str, Any]:
    """Create a post for the signed-in person.

    Args:
        post: The title, content and optional values.

    Returns:
        The stored post.
    """
    return await send_signed_in("POST", "me/posts", json=post)


async def send_changed_post(post_id: int, post: dict[str, Any]) -> dict[str, Any]:
    """Replace one of the signed-in person's own posts.

    Args:
        post_id: The post ID.
        post: Every value of the post. The API resets those that are missing.

    Returns:
        The stored post.
    """
    return await send_signed_in("PUT", f"me/posts/{post_id}", json=post)


async def delete_my_post(post_id: int) -> None:
    """Delete one of the signed-in person's own posts and its comments for good.

    Args:
        post_id: The post ID.
    """
    await send_signed_in("DELETE", f"me/posts/{post_id}")


async def send_comment(slug: str, body: str) -> dict[str, Any]:
    """Add a comment by the signed-in person to a published post.

    Args:
        slug: The post's web address part.
        body: The comment text.

    Returns:
        The stored comment.
    """
    path = f"posts/{quote(slug, safe='')}/comments"
    return await send_signed_in("POST", path, json={"body": body})
