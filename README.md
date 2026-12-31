# Blog MCP

An MCP gateway for the blog. It lets AI assistants such as Claude read the blog, write drafts and comments, and delete own posts. It also holds the AI agents behind the chat window of the website. It only calls the blog's API and never touches the database.

| Tool | What it does | Sign-in |
|---|---|---|
| `list_posts` | Lists the latest published posts, all or with one tag | No |
| `search_posts` | Finds published posts that contain a word or phrase | No |
| `get_post` | Reads one full post | No |
| `list_comments` | Reads the approved comments on a post | No |
| `ask_blog` | Answers questions from the policies and published posts, if `CHAT_ENABLED` is on in the blog | No |
| `list_my_posts` | Lists your own posts, drafts included | Yes |
| `get_my_post` | Reads one of your own posts, drafts included | Yes |
| `create_post` | Writes a new post, which waits for approval | Yes |
| `update_post` | Changes your own post, which then waits for approval again | Yes |
| `delete_post` | Deletes your own post and its comments for good | Yes |
| `add_comment` | Comments on a post | Yes |

| Resource | What it is |
|---|---|
| `blog://posts` | The 10 newest posts, without their content |
| `blog://posts/{slug}` | One post as Markdown |

There are three ways to reach the gateway:

| Way | For | Tools |
|---|---|---|
| Claude Desktop starts the gateway program itself | The person at this computer | All, after a sign-in by link |
| `http://localhost:8100/mcp` | Every program on this computer, and website visitors who aren't signed in | Only reading and asking |
| `http://localhost:8100/me/mcp` | The chat agents, for signed-in people | All, with the token of the website's user in every request |

## The chat agents

Five AI agents answer the website's chat, connected with LangGraph: a supervisor, a reader, a writer, a reviewer and a manager. The website reaches them at `http://localhost:8100/agents`. They use the same tools as every other AI app, and change something only after the person approves it. See [Chat agents](docs/chat-agents.md).

## Start it

You need Docker and the running blog API. Copy `.env.example` to `.env`, fill in the [Okta values](docs/okta-setup.md) and, for the chat agents, `OPENAI_API_KEY`. Then run this in this folder:

```bash
docker compose up -d --build
```

Every address, port and limit is in `.env`, and `.env.example` explains each one. If a required one is missing, the start stops with a message that names it. Run the same command after every change to the code or to `.env`. Then [connect Claude](docs/connect-claude.md).

To stop the gateway:

```bash
docker compose down
```

Otherwise it starts again by itself whenever Docker starts. Nothing is installed on your computer outside Docker.

## Find your way around

```text
app/
  main.py              Starts the gateway. Start reading here.
  agents/              The AI agents of the website's chat
    team.py            The agents and the LangGraph graph that connects them
    model.py           The calls to the AI model
    conversation.py    Shortens and describes the chat history
    prompts.py         Each agent's task and tools
    tools.py           How the agents use the gateway's tools
    chat.py            Conversations, and the changes that the person approves
    routes.py          The two web addresses for the chat window
    schemas.py         The JSON formats
  auth/
    okta.py            Signs a person in with Okta, for Claude Desktop
    web.py             Checks the tokens sent to the web addresses
  gateway/
    app.py             Builds the gateway and sets the rate limit
    web.py             Puts the web addresses together
    registry.py        Lists the servers, and which need a sign-in
    audit.py           Logs which tool or resource was used
  servers/             One folder per area. server.py holds the tools, api.py the API calls.
    posts/             server.py, api.py, schemas.py
    comments/          server.py, api.py, schemas.py
    writing/           server.py, api.py
    assistant/         server.py, api.py
  clients/
    blog_api.py        Sends all requests to the blog API
  core/
    config.py          Settings, which Docker Compose takes from .env
    errors.py          The error whose message the AI assistant may see
    logging.py         The log format
tests/
  unit/                Each tool, with a stand-in for the blog API
  integration/         Through the gateway to the real blog API
docs/                  Guides
Dockerfile             How the image is built
docker-compose.yml     How the containers run
```

## Check the code

```bash
docker compose run --rm --build tests
```

This runs all tests, and Ruff, which checks PEP 8 and the docstrings. The integration tests only read from the blog, and are skipped when it isn't running.

## Guides

- [Skills](.claude/skills) for Claude Code: the rules and the common tasks of this project
- [Connect Claude](docs/connect-claude.md)
- [Okta sign-in](docs/okta-setup.md)
- [Chat agents](docs/chat-agents.md)
- [Add a tool or a server](docs/add-a-server.md)
- [Architecture](docs/architecture.md)
