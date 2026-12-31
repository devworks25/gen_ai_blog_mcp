"""The MCP server for approved comments. No sign-in needed."""

from fastmcp import FastMCP

from app.clients import blog_api
from app.servers.comments.schemas import Comment
from app.servers.posts.schemas import PostSlug

# mask_error_details hides the text of unexpected errors from the AI assistant.
server = FastMCP("Blog comments", mask_error_details=True)


# The annotations tell AI apps that the tool changes nothing and stays inside the blog.
@server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
async def list_comments(slug: PostSlug) -> list[Comment]:
    """List the approved comments on a published post, oldest first.

    Args:
        slug: The post's slug from list_posts or search_posts.

    Returns:
        The comments. Empty when nobody has commented.
    """
    comments = await blog_api.fetch_comments(slug)
    return [Comment.model_validate(comment) for comment in comments]
