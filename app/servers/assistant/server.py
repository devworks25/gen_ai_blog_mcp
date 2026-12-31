"""The MCP server for asking the blog's own assistant. It needs no sign-in."""

from typing import Annotated

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from app.servers.assistant import api

# mask_error_details hides the text of unexpected errors from the AI assistant.
server = FastMCP("Blog assistant", mask_error_details=True)

# The limits are the same as in the blog API.
Question = Annotated[str, Field(min_length=1, max_length=4000)]
SessionId = Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,64}$")]


class RelatedPost(BaseModel):
    """A published post that the answer uses."""

    title: str
    url: str


class Answer(BaseModel):
    """The assistant's answer."""

    session_id: str
    question: str
    answer: str
    related_posts: list[RelatedPost]


# The assistant can also search the web, so it isn't limited to the blog.
@server.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
async def ask_blog(question: Question, session_id: SessionId | None = None) -> Answer:
    """Ask the blog's own assistant about its policies and published posts.

    Use search_posts or get_post instead to list posts or to read a whole post.

    Args:
        question: The question in plain words.
        session_id: The session_id of an earlier answer, to ask a follow-up question.

    Returns:
        The answer, the published posts that it uses, and the session_id.
    """
    return Answer.model_validate(await api.send_question(question, session_id))
