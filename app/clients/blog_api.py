"""The only code that calls the blog API."""

import logging
from typing import Any
from urllib.parse import quote

import httpx
from fastmcp.server.dependencies import get_access_token, get_http_request

from app.auth.okta import okta_session
from app.core.config import get_settings
from app.core.errors import GatewayError, RefusedError

logger = logging.getLogger(__name__)

# The blog's assistant asks a language model, which can take a while.
QUESTION_TIMEOUT_SECONDS = 60


def open_http_client() -> httpx.AsyncClient:
    """Open an HTTP client for the blog API.

    Returns:
        A client with a short timeout.
    """
    base_url = f"{get_settings().blog_api_url.rstrip('/')}/api/v1/"
    return httpx.AsyncClient(base_url=base_url, timeout=10)


async def send_request(method: str, path: str, **options: Any) -> Any:
    """Send one request to the blog API.

    Args:
        method: The HTTP method, such as "GET".
        path: The address below /api/v1/.
        **options: Further values for httpx, such as "params" or "json".

    Returns:
        The JSON answer.

    Raises:
        GatewayError: If the API can't be reached or has a problem of its own.
        RefusedError: If the API refuses the request.
    """
    try:
        async with open_http_client() as client:
            response = await client.request(method, path, **options)
        # 204 means "done, nothing to return", for example after deleting a post.
        has_answer = response.status_code != httpx.codes.NO_CONTENT
        answer = response.json() if has_answer else None
    except httpx.TimeoutException as error:
        logger.error("The blog API took too long")
        raise GatewayError(
            "The blog took too long to answer. Try again in a moment."
        ) from error
    except (httpx.HTTPError, ValueError) as error:
        # Only the kind of error is logged. Its text can hold search words.
        logger.error("The blog API failed: %s", type(error).__name__)
        raise GatewayError(
            "The blog can't be reached right now. Check that its API is running."
        ) from error

    if response.status_code == httpx.codes.UNAUTHORIZED:
        okta_session.forget_token()
    if path == "chat" and response.status_code == httpx.codes.NOT_FOUND:
        raise GatewayError(
            "The blog's assistant is switched off. CHAT_ENABLED in the blog's .env "
            "switches it on.",
            log_level=logging.WARNING,
        )
    if not response.is_success:
        error_type = RefusedError if response.is_client_error else GatewayError
        raise error_type(read_error_message(answer), log_level=logging.WARNING)
    return answer


async def find_access_token() -> str:
    """Find the token of the person who is using the gateway.

    At the web address, every request brings its own token, so people never share
    one. Only Claude Desktop's private gateway program uses the sign-in session.

    Returns:
        The access token for the blog API.
    """
    request_token = get_access_token()
    if request_token is not None:
        return request_token.token
    return await okta_session.get_access_token()


async def send_signed_in(method: str, path: str, **options: Any) -> Any:
    """Send one request as the signed-in person, so the API applies their rights.

    Args:
        method: The HTTP method, such as "POST".
        path: The address below /api/v1/.
        **options: Further values for httpx, such as "params" or "json".

    Returns:
        The JSON answer.
    """
    access_token = await find_access_token()
    headers = {"Authorization": f"Bearer {access_token}"}
    return await send_request(method, path, headers=headers, **options)


def read_error_message(answer: dict[str, Any]) -> str:
    """Read the message of an API error. The API makes sure it is safe to show.

    Args:
        answer: The JSON answer of the refused request.

    Returns:
        The message, followed by the reason for each invalid value.
    """
    error = answer["error"]
    messages = [error["message"]]
    for detail in error.get("details") or []:
        messages.append(f"{detail['field']}: {detail['message']}")
    return " ".join(messages)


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


async def fetch_comments(slug: str) -> list[dict[str, Any]]:
    """Read the approved comments on a published post, oldest first.

    Args:
        slug: The post's web address part.

    Returns:
        The comments.
    """
    return await send_request("GET", f"posts/{quote(slug, safe='')}/comments")


async def fetch_account(access_token: str) -> dict[str, Any]:
    """Read the account of a blog user. The API refuses everyone else.

    Args:
        access_token: The token that the website sent.

    Returns:
        The account.
    """
    headers = {"Authorization": f"Bearer {access_token}"}
    return await send_request("GET", "me", headers=headers)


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


async def send_question(question: str, session_id: str | None) -> dict[str, Any]:
    """Ask the blog's own assistant, with or without a sign-in.

    Args:
        question: The question.
        session_id: The earlier conversation to continue, or None.

    Returns:
        The answer, its related posts and the session ID.
    """
    body = {"question": question, "session_id": session_id}
    return await send_request(
        "POST",
        "chat",
        json=body,
        headers=identify_caller(),
        timeout=QUESTION_TIMEOUT_SECONDS,
    )


def identify_caller() -> dict[str, str]:
    """Tell the API who asks, without asking anyone to sign in.

    Returns:
        The token of a signed-in person. Otherwise the visitor's address, if it is
        known, because the API limits the questions of each visitor.
    """
    request_token = get_access_token()
    if request_token is not None:
        return {"Authorization": f"Bearer {request_token.token}"}
    try:
        request = get_http_request()
    except RuntimeError:
        # Claude Desktop starts its own gateway program and sends no web requests.
        if okta_session.is_signed_in():
            return {"Authorization": f"Bearer {okta_session.access_token}"}
        return {}
    return {"X-Forwarded-For": request.client.host} if request.client else {}
