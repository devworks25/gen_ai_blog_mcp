---
name: running-and-testing-mcp
description: Starts, checks and tests genai_blog_mcp, the MCP gateway and chat agents, in Docker. Use when the user asks to run or restart the MCP, run its tests or Ruff, or connect Claude Desktop, or when the blog tools are missing or the chat gives an error.
---

# Run and test the gateway and the agents

Run these in the `genai_blog_mcp` folder:

```bash
docker compose up -d --build                  # start, or apply any change to code or .env
docker compose logs -f gateway                # read the log
docker compose run --rm --build tests         # Ruff and all tests
```

- Code isn't reloaded by itself, so build again after every change.
- The blog API must be running, and `ask_blog` also needs `CHAT_ENABLED=true` in the `.env` of `genai_blog`.
- The integration tests only read from the blog, and are skipped when it isn't running.
- Run the tests before every commit. If one fails, fix the cause and run them again until all pass.

If Ruff complains about the format, let it fix the files:

```bash
docker compose run --rm --build -v "$PWD:/work" -w /work --entrypoint ruff tests format --no-cache app tests
```

| Problem | Solution |
|---|---|
| Claude Desktop doesn't show the tools | Check with `docker ps` that the container runs, then quit and reopen Claude Desktop |
| The chat says that it isn't set up | `OPENAI_API_KEY` is missing in `.env` |
| The start stops and names a setting | Add it to `.env`, as in `.env.example` |

More are in [Connect Claude](../../../docs/connect-claude.md#if-something-doesnt-work).
