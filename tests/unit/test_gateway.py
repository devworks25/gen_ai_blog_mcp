"""What the gateway itself does: offering tools, logging and limiting calls."""

import logging

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp import MCPError

from app.core.config import get_settings
from app.gateway.app import create_gateway

READING_TOOLS = ["get_post", "list_comments", "list_posts", "search_posts"]
SIGNED_IN_TOOLS = [
    "add_comment",
    "ask_blog",
    "create_post",
    "delete_post",
    "get_my_post",
    "list_my_posts",
    "update_post",
]


async def test_every_tool_is_offered_and_described(client: Client) -> None:
    """Claude Desktop gets all tools. A second tool with the same name would be lost."""
    tools = await client.list_tools()
    names = [tool.name for tool in tools]
    assert sorted(names) == sorted(READING_TOOLS + SIGNED_IN_TOOLS)
    for tool in tools:
        assert tool.description


async def test_web_address_offers_only_reading() -> None:
    """Other programs can't write in the name of the signed-in person."""
    async with Client(create_gateway(has_sign_in=False)) as client:
        tools = await client.list_tools()
    assert sorted(tool.name for tool in tools) == READING_TOOLS
    for tool in tools:
        assert tool.annotations.read_only_hint is True


async def test_log_has_no_private_values(client: Client, caplog) -> None:
    """The log shows the tool and the outcome, but not the search words."""
    with caplog.at_level(logging.INFO, logger="app"):
        await client.call_tool("search_posts", {"search": "private words"})
        with pytest.raises(ToolError):
            await client.call_tool("get_post", {"slug": "missing"})
    assert "Tool search_posts succeeded in" in caplog.text
    assert "Tool get_post failed in" in caplog.text
    assert "private words" not in caplog.text


async def test_too_many_requests_are_refused(fake_blog, monkeypatch) -> None:
    """Requests above the limit never reach the blog."""
    monkeypatch.setattr(get_settings(), "rate_limit_per_second", 0.001)
    monkeypatch.setattr(get_settings(), "rate_limit_burst", 5)
    async with Client(create_gateway(has_sign_in=False)) as client:
        with pytest.raises((MCPError, ToolError), match="(?i)rate limit"):
            for _ in range(10):
                await client.call_tool("list_posts", {})
    assert 0 < len(fake_blog.requests) <= 5
