---
name: adding-mcp-tools
description: Adds or changes an MCP tool, resource, prompt or server in genai_blog_mcp, the blog's MCP gateway. Use when the user asks for a new MCP tool, or wants Claude Desktop or another AI app to do something new with the blog.
---

# Add an MCP tool

Follow the rules in the `following-mcp-rules` skill. The blog API must already have a fitting endpoint. If not, add it in `genai_blog` first.

1. Add the API call to the area's `api.py` in `app/servers/<area>/`. Use `send_signed_in` if it acts for a person, and `send_request` if not.
2. Add the function to the area's `server.py`, with `@server.tool(annotations=...)` above it. The annotations must say honestly whether it reads, adds or destroys, because AI apps use them to decide when to ask the person.
3. Write the docstring for the AI: it reads it to choose the tool and fill in the values. Say what the tool does, when not to use it, and where each value comes from.
4. Add a test in `tests/unit` with the stand-in `fake_blog`, and the tool's name to the list in `tests/unit/test_gateway.py`.
5. Add the tool to the table in the [README](../../../README.md).
6. Build again and run the tests, see the `running-and-testing-mcp` skill. Then quit and reopen Claude Desktop.

`app/servers/comments/server.py` is the smallest example that reads, and `app/servers/writing/server.py` shows changes.

For a new area with its own server, and for the difference between public and signed-in servers, see [Add a tool or a server](../../../docs/add-a-server.md).

The website's agents don't get a new tool by themselves. See the `changing-chat-agents` skill.
