"""The MCP server for published posts. No sign-in needed."""

from fastmcp import FastMCP

from app.clients import blog_api
from app.servers.posts.schemas import (
    PageNumber,
    PageSize,
    Post,
    PostList,
    PostSlug,
    SearchText,
    TagSlug,
)

# Tells AI apps that these tools change nothing and stay inside the blog.
READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}

# mask_error_details hides the text of unexpected errors from the AI assistant.
server = FastMCP("Blog posts", mask_error_details=True)


# Tools: the AI assistant decides when to use them.


@server.tool(annotations=READ_ONLY)
async def list_posts(
    page: PageNumber = 1, page_size: PageSize = 10, tag: TagSlug = ""
) -> PostList:
    """List the blog's published posts, newest first, without their content.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page, at most 100.
        tag: Only posts with this tag slug, such as "fastapi". Empty for all.

    Returns:
        One page of posts and the total number of posts.
    """
    return PostList.model_validate(await blog_api.fetch_posts(page, page_size, tag))


@server.tool(annotations=READ_ONLY)
async def search_posts(
    search: SearchText,
    page: PageNumber = 1,
    page_size: PageSize = 10,
    tag: TagSlug = "",
) -> PostList:
    """Find published posts by a word or exact phrase, newest first.

    Looks in the title, summary and content. Upper and lower case don't matter.
    If a phrase finds nothing, try one short word.

    Args:
        search: The word or phrase to look for.
        page: The page number, starting at 1.
        page_size: Posts per page, at most 100.
        tag: Only posts with this tag slug, such as "fastapi". Empty for all.

    Returns:
        One page of matching posts and the total number of matches.
    """
    answer = await blog_api.fetch_posts(page, page_size, tag, search)
    return PostList.model_validate(answer)


@server.tool(annotations=READ_ONLY)
async def get_post(slug: PostSlug) -> Post:
    """Read one published post with its full content.

    Args:
        slug: The post's slug from list_posts or search_posts.

    Returns:
        The complete post, with its content in Markdown.
    """
    return Post.model_validate(await blog_api.fetch_post(slug))


# Resources: a person can attach them to a chat in their AI app.


@server.resource("blog://posts", mime_type="application/json")
async def read_latest_posts() -> str:
    """The 10 newest published posts as JSON, without their content.

    Returns:
        The posts and the total number of posts.
    """
    answer = await blog_api.fetch_posts(page=1, page_size=10)
    return PostList.model_validate(answer).model_dump_json()


@server.resource("blog://posts/{slug}", mime_type="text/markdown")
async def read_post(slug: PostSlug) -> str:
    """One published post as Markdown, starting with its title.

    Args:
        slug: The post's web address part, such as "my-first-post".

    Returns:
        The title and the content.
    """
    post = await blog_api.fetch_post(slug)
    return f"# {post['title']}\n\n{post['content']}"
