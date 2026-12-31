"""What the chat agents can do on the blog. They use this gateway like any AI app.

Every use needs the person's own token, so the blog API decides what they may do.
"""

import json
from typing import Any

from fastmcp import Client
from langchain_core.messages import InvalidToolCall, ToolCall

from app.agents.schemas import Proposal
from app.core.config import get_settings

MAX_TOOL_TEXT_LENGTH = 12_000
# The tools that need an approval, and what the person reads after each one.
SUCCESS_MESSAGES = {
    "create_post": "Your post is saved. Readers see it once a moderator approves it.",
    "add_comment": "Your comment is sent. It appears once a moderator approves it.",
    "delete_post": "The post was deleted.",
}
# The tools tell AI apps to ask before deleting. Here, the website asks with a button.
APPROVAL_NOTE = (
    "In this chat, the website itself asks the person to approve this call. "
    "So call the tool right away, and never ask for confirmation in your text first."
)


def open_gateway(access_token: str) -> Client:
    """Prepare a connection to the gateway's own web address for one person.

    Args:
        access_token: The person's own token. The gateway and the API both check it.

    Returns:
        The MCP client. It connects when it is used with "async with".
    """
    address = f"{get_settings().gateway_url.rstrip('/')}/me/mcp"
    return Client(address, auth=access_token, timeout=30)


async def list_tools(gateway: Client) -> dict[str, dict[str, Any]]:
    """Describe the gateway's tools in the format of the AI model.

    Args:
        gateway: The connected MCP client.

    Returns:
        The description of each tool, by its name.
    """
    tools = {}
    for tool in await gateway.list_tools():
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
    return json.dumps(result.structured_content, ensure_ascii=False)[
        :MAX_TOOL_TEXT_LENGTH
    ]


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
