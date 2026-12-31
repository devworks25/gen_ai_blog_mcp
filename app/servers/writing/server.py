"""The MCP server for writing posts and comments as the signed-in person."""

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from app.clients import blog_api
from app.servers.comments.schemas import Comment
from app.servers.posts.schemas import (
    PageNumber,
    PageSize,
    Post,
    PostList,
    PostSlug,
)

# The limits are the same as in the blog API.
PostId = Annotated[int, Field(ge=1, le=2**31 - 1)]
Title = Annotated[str, Field(min_length=1, max_length=300)]
Content = Annotated[str, Field(min_length=1, max_length=200_000)]
Summary = Annotated[str, Field(max_length=400)]
TagNames = Annotated[list[str], Field(max_length=10)]
CommentText = Annotated[str, Field(min_length=1, max_length=2000)]

# These tell AI apps what a tool does, so they can ask the person before a change.
READS = {"readOnlyHint": True, "openWorldHint": False}
ADDS = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}
# "Destructive" means that something is lost, by replacing or by deleting it.
DESTROYS = {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False}

# mask_error_details hides the text of unexpected errors from the AI assistant.
server = FastMCP("Blog writing", mask_error_details=True)


@server.tool(annotations=READS)
async def list_my_posts(page: PageNumber = 1, page_size: PageSize = 10) -> PostList:
    """List the signed-in person's own posts, last edited first.

    Includes drafts, which wait for a moderator's approval.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page, at most 100.

    Returns:
        One page of posts with their status, and the total number of posts.
    """
    return PostList.model_validate(await blog_api.fetch_my_posts(page, page_size))


@server.tool(annotations=READS)
async def get_my_post(post_id: PostId) -> Post:
    """Read one of the signed-in person's own posts in full, published or not.

    Args:
        post_id: The post's ID from list_my_posts or create_post.

    Returns:
        The complete post, with its content in Markdown.
    """
    return Post.model_validate(await blog_api.fetch_my_post(post_id))


@server.tool(annotations=ADDS)
async def create_post(
    title: Title, content: Content, summary: Summary = "", tags: TagNames | None = None
) -> Post:
    """Write a new post for the signed-in person.

    The post is saved as a draft. Readers see it only after a moderator approves it.

    Args:
        title: The title.
        content: The full text in Markdown, without the title.
        summary: One or two sentences for the list of posts.
        tags: Up to 10 tag names, such as "FastAPI".

    Returns:
        The stored draft. Its ID is needed to change it with update_post.
    """
    post = {"title": title, "content": content, "summary": summary, "tags": tags or []}
    return Post.model_validate(await blog_api.send_new_post(post))


@server.tool(annotations=DESTROYS)
async def update_post(
    post_id: PostId,
    title: Title | None = None,
    content: Content | None = None,
    summary: Summary | None = None,
    tags: TagNames | None = None,
) -> Post:
    """Change one of the signed-in person's own posts. Other values stay as they are.

    A published post becomes a draft again, and readers can't see it until a
    moderator approves the change. Tell the person before changing a published post.

    Args:
        post_id: The post's ID from list_my_posts or create_post.
        title: The new title.
        content: The complete new text in Markdown. It replaces the old text.
        summary: The new summary.
        tags: All tag names the post should have. They replace the old tags.

    Returns:
        The changed post.
    """
    old_post = await blog_api.fetch_my_post(post_id)
    # The API replaces the whole post, so the old values must be sent too.
    post = {
        "title": old_post["title"],
        "content": old_post["content"],
        "summary": old_post["summary"],
        "slug": old_post["slug"],
        "cover_image": old_post["cover_image"],
        "tags": [tag["name"] for tag in old_post["tags"]],
    }
    changes = {"title": title, "content": content, "summary": summary, "tags": tags}
    for name, value in changes.items():
        if value is not None:
            post[name] = value
    return Post.model_validate(await blog_api.send_changed_post(post_id, post))


@server.tool(annotations=DESTROYS)
async def delete_post(post_id: PostId) -> str:
    """Delete one of the signed-in person's own posts and its comments for good.

    This can't be undone. Always tell the person the post's title first, and call
    this only after they have confirmed that this post should be deleted.

    Args:
        post_id: The post's ID from list_my_posts or create_post.

    Returns:
        A confirmation.
    """
    await blog_api.delete_my_post(post_id)
    return "The post was deleted."


@server.tool(annotations=ADDS)
async def add_comment(slug: PostSlug, body: CommentText) -> Comment:
    """Comment on a published post as the signed-in person.

    Args:
        slug: The post's slug from list_posts or search_posts.
        body: The comment as plain text.

    Returns:
        The stored comment. While is_hidden is true, it waits for approval.
    """
    return Comment.model_validate(await blog_api.send_comment(slug, body))
