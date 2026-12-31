# Connect Claude

The blog API and the gateway must be running. Start the gateway with `docker compose up -d --build` in its folder.

## Claude Desktop

Open Settings, Developer, Edit Config, and add `blog` inside `mcpServers`, next to any servers that are already there:

```json
"blog": {
  "command": "/Users/dk/.local/bin/docker",
  "args": ["exec", "-i", "genai_blog_mcp", "python", "-m", "app.main", "--stdio"]
}
```

Claude then starts a private gateway program inside the running container, just for you. The full path to `docker` is needed, because Claude Desktop doesn't look in every folder. `which docker` shows yours.

Quit Claude completely and open it again. Then ask: "Find my blog posts about FastAPI." To write, ask: "Write a short draft about RAG and save it to my blog." The first time, Claude shows you a link for the [Okta sign-in](okta-setup.md).

## Claude Code and other apps

Claude Code can use the same command, which gives it all tools:

```bash
claude mcp add blog -- docker exec -i genai_blog_mcp python -m app.main --stdio
```

Other apps can connect to `http://localhost:8100/mcp`, which offers only reading and `ask_blog`. The website's chat uses `http://localhost:8100/me/mcp`, which needs a user's token in every request. Only this computer can reach it.

## If something doesn't work

| What you see | What to do |
|---|---|
| "The blog can't be reached right now" | Start the blog API and open http://localhost:8000/health |
| Claude doesn't show the tools | Run `docker ps`. If `genai_blog_mcp` is missing, start the gateway. Then quit and reopen Claude. |
| "The person has to sign in first" | Open the link, sign in, then ask again |
| "Another sign-in is still open" | Finish the other sign-in, or wait 5 minutes |
| "Okta refused the sign-in" | Check that the person is in `BlogUsers` or `BlogAdmins` |
| "The blog's assistant is switched off" | Set `CHAT_ENABLED=true` in the blog's `.env`, see its chat guide |
| "You have reached the limit for questions without signing in" | Sign in, wait an hour, or raise the `VISITOR_` limits in the blog's `.env` |
| "Rate limit exceeded" | Wait a second, or raise `RATE_LIMIT_BURST` in `.env` |
