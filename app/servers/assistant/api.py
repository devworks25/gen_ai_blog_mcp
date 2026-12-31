"""The blog API calls for the blog's own assistant."""

from typing import Any

from app.clients.blog_api import identify_caller, send_request

# The blog's assistant asks a language model, which can take a while.
QUESTION_TIMEOUT_SECONDS = 60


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
