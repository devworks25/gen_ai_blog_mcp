"""The format of comments."""

from datetime import datetime

from pydantic import BaseModel


class CommentAuthor(BaseModel):
    """The person who wrote a comment."""

    id: int
    display_name: str
    # "admin" marks answers by an administrator.
    role: str


class Comment(BaseModel):
    """An approved comment."""

    id: int
    body: str
    created_at: datetime
    account: CommentAuthor
    is_hidden: bool
