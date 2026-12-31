"""The JSON formats between the chat window and the agents."""

from typing import Literal

from pydantic import BaseModel, Field

SESSION_PATTERN = r"^[A-Za-z0-9_-]{1,100}$"


class MessageInput(BaseModel):
    """What the person wrote, optionally as part of an earlier conversation."""

    text: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    session_id: str | None = Field(default=None, pattern=SESSION_PATTERN)


class DecisionInput(BaseModel):
    """The person's answer to a proposal."""

    session_id: str = Field(pattern=SESSION_PATTERN)
    proposal_id: str = Field(max_length=200)
    is_approved: bool


class Proposal(BaseModel):
    """A change that waits for the person's approval. It shows all that is sent."""

    id: str
    action: Literal["create_post", "add_comment", "delete_post"]
    post_title: str
    text: str = Field(default="", description="The new post, or the comment")
    summary: str = ""
    tags: list[str] = []


class Outcome(BaseModel):
    """What really happened after an approval, from the program and not from the AI."""

    is_successful: bool
    message: str


class ChatAnswer(BaseModel):
    """The agents' answer to a message or a decision."""

    session_id: str
    reply: str = Field(default="", description="Markdown. Can be empty.")
    proposal: Proposal | None = None
    outcome: Outcome | None = None
    needs_sign_in: bool = Field(
        default=False, description="The visitor wants something that needs a sign-in."
    )
