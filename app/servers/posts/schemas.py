"""The formats of posts and the values that the post tools accept."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

# The limits are the same as in the blog API.
PageNumber = Annotated[int, Field(ge=1, le=100_000)]
PageSize = Annotated[int, Field(ge=1, le=100)]
TagSlug = Annotated[str, Field(max_length=180)]
SearchText = Annotated[str, Field(min_length=1, max_length=100, pattern=r"\S")]
# Only these characters, so a slug can't lead to another address of the API.
PostSlug = Annotated[str, Field(max_length=180, pattern=r"^[a-z0-9-]+$")]


class Tag(BaseModel):
    """A tag of a post."""

    name: str
    slug: str


class PostSummary(BaseModel):
    """A post in a list, without its content."""

    id: int
    title: str
    slug: str
    summary: str
    cover_image: str | None
    status: str
    author_name: str | None
    tags: list[Tag]
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class Post(PostSummary):
    """A complete post. The content is Markdown."""

    content: str


class PostList(BaseModel):
    """One page of posts and the total number of matches."""

    data: list[PostSummary]
    total: int
    page: int
    page_size: int
