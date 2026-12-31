"""What the chat agents can do on the blog. They use this gateway like any AI app.

A signed-in person's own token goes along, so the blog API decides what they may do.
Visitors without a token get only the public tools, which read and answer questions.
"""

import json
from dataclasses import dataclass
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain_core.messages import InvalidToolCall, ToolCall

from app.agents.schemas import Proposal
from app.core.config import get_settings

MAX_TOOL_TEXT_LENGTH = 12_000
# A little longer than the gateway itself waits for the blog's assistant.
GATEWAY_TIMEOUT_SECONDS = 70
# The tools that need an approval, and what the person reads after each one.
SUCCESS_MESSAGES = {
    "create_post": "Your post is saved. Readers see it once a moderator approves it.",
    "add_comment": "Your comment is sent. It appears once a moderator approves it.",
    "delete_post": "The post was deleted.",
}
# The AI gets a ready link for each of their posts, because it would invent addresses.
PUBLIC_POST_TOOLS = ("get_post", "list_posts", "search_posts")
# The tools tell AI apps to ask before deleting. Here, the website asks with a button.
APPROVAL_NOTE = (
    "In this chat, the website itself asks the person to approve this call. "
    "So call the tool right away, and never ask for confirmation in your text first."
)


@dataclass(frozen=True)
class Caller:
    """The person who writes in the chat."""

    account_id: int | None = None
    # The person's own token. The gateway and the API both check it.
    access_token: str | None = None
    # The network address of a visitor, whose questions the API limits.
    address: str = ""

    @property
    def is_signed_in(self) -> bool:
        """Tell whether the person may do more than read and ask."""
        return self.access_token is not None


def open_gateway(caller: Caller) -> Client:
    """Prepare a connection to the gateway's own web address for one person.

    Args:
        caller: The person.

    Returns:
        The MCP client. It connects when it is used with "async with".
    """
    address = get_settings().gateway_url.rstrip("/")
    if caller.is_signed_in:
        transport = StreamableHttpTransport(
            f"{address}/me/mcp", auth=caller.access_token
        )
    else:
        headers = {"X-Forwarded-For": caller.address}
        transport = StreamableHttpTransport(f"{address}/mcp", headers=headers)
    return Client(transport, timeout=GATEWAY_TIMEOUT_SECONDS)


async def list_tools(gateway: Client) -> dict[str, dict[str, Any]]:
    """Describe the gateway's tools in the format of the AI model.

    Args:
        gateway: The connected MCP client.

    Returns:
        The description of each tool, by its name.
    """
    tools = {}
    for tool in await gateway.list_tools():
        if tool.name == "list_posts":
            # Listing by tag would be a second search, which finds less than ask_blog.
            tool.input_schema["properties"].pop("tag", None)
        needs_approval = tool.name in SUCCESS_MESSAGES
        description = (
            f"{tool.description}\n\n{APPROVAL_NOTE}"
            if needs_approval
            else tool.description
        )
        function = {
            "name": tool.name,
            "description": description,
            "parameters": tool.input_schema,
        }
        tools[tool.name] = {"type": "function", "function": function}
    return tools


async def run_tool(gateway: Client, tool_call: ToolCall | InvalidToolCall) -> str:
    """Run one tool of the gateway.

    Args:
        gateway: The connected MCP client.
        tool_call: The AI's call.

    Returns:
        The result as text, shortened if it is very long.

    Raises:
        ToolError: If the gateway or the API refuses. The message is safe to show.
        ValueError: If the AI sent broken values.
    """
    result = await gateway.call_tool(tool_call["name"], read_arguments(tool_call))
    content = result.structured_content
    if tool_call["name"] in PUBLIC_POST_TOOLS:
        # A list of posts has them in "data", get_post returns the post itself.
        for post in content.get("data", [content]):
            address = f"{get_settings().website_url.rstrip('/')}/posts/{post['slug']}"
            # The link replaces the title. With both, the AI mixes them up.
            post["link"] = write_link(post.pop("title"), address)
    return json.dumps(content, ensure_ascii=False)[:MAX_TOOL_TEXT_LENGTH]


def write_link(title: str, address: str) -> str:
    """Write a link to a post in Markdown.

    Args:
        title: The post's title.
        address: The post's address.

    Returns:
        The link.
    """
    # A title is written by a user, so it must not end the link early.
    safe_title = title.replace("[", "(").replace("]", ")")
    return f"[{safe_title}]({address})"


async def ask_assistant(gateway: Client, tool_call: ToolCall | InvalidToolCall) -> str:
    """Ask the blog's own assistant, and write its answer for the person.

    Args:
        gateway: The connected MCP client.
        tool_call: The AI's call of ask_blog.

    Returns:
        The answer in Markdown, followed by links to the posts that it uses.

    Raises:
        ToolError: If the gateway or the API refuses. The message is safe to show.
        ValueError: If the AI sent broken values.
    """
    result = await gateway.call_tool("ask_blog", read_arguments(tool_call))
    answer = result.structured_content
    posts = describe_posts(answer["related_posts"])
    return f"{answer['answer']}\n\n{posts}" if posts else answer["answer"]


def describe_posts(posts: list[dict[str, str]]) -> str:
    """List the posts that an answer uses, in one line of Markdown.

    Args:
        posts: The posts with their titles and links.

    Returns:
        The line. Empty if the answer uses no post.
    """
    links = [write_link(post["title"], post["url"]) for post in posts]
    return f"**Related posts:** {', '.join(links)}" if links else ""


def read_arguments(tool_call: ToolCall | InvalidToolCall) -> dict[str, Any]:
    """Take the values out of the AI's call.

    Args:
        tool_call: The AI's call.

    Returns:
        The values for the tool.

    Raises:
        ValueError: If the AI wrote something that isn't valid JSON.
    """
    if not isinstance(tool_call["args"], dict):
        raise ValueError("The AI sent broken values.")
    return tool_call["args"]


async def create_proposal(
    gateway: Client, tool_call: ToolCall | InvalidToolCall
) -> Proposal:
    """Describe a change, so that the person can approve or cancel it.

    Args:
        gateway: The connected MCP client.
        tool_call: The AI's call of a tool that changes something.

    Returns:
        The proposal.

    Raises:
        ToolError: If the change isn't possible.
        ValueError: If the AI sent values of the wrong kind.
    """
    arguments = read_arguments(tool_call)
    return Proposal(
        id=tool_call["id"],
        action=tool_call["name"],
        post_title=await read_post_title(gateway, tool_call["name"], arguments),
        text=arguments.get("content") or arguments.get("body") or "",
        summary=arguments.get("summary") or "",
        tags=arguments.get("tags") or [],
    )


async def read_post_title(gateway: Client, name: str, arguments: dict[str, Any]) -> str:
    """Look up which post a change is about, instead of trusting the AI's words.

    Args:
        gateway: The connected MCP client.
        name: The tool that the AI wants to use.
        arguments: The values for that tool.

    Returns:
        The post's title.

    Raises:
        ToolError: If the post doesn't exist, or isn't theirs when deleting.
    """
    if name == "delete_post":
        post = await gateway.call_tool(
            "get_my_post", {"post_id": arguments.get("post_id")}
        )
    elif name == "add_comment":
        post = await gateway.call_tool("get_post", {"slug": arguments.get("slug")})
    else:
        return arguments.get("title", "")
    return post.structured_content["title"]
