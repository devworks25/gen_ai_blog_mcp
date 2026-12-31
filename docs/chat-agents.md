# Chat agents

The chat window of the website talks to a small team of AI agents, built with LangGraph and LangChain. The team can find and read posts, write a new post, comment on a published post, and delete the person's own posts. It can't change a post or approve anything.

## The agents

| Agent | Task | Tools |
|---|---|---|
| Supervisor | Chooses who answers a message | none |
| Reader | Finds, explains and summarizes posts and comments | reading |
| Writer | Writes a new post | reading, `create_post` |
| Reviewer | Checks a new post once, before the person sees it | none |
| Manager | Comments, and deletes the person's own posts | reading, `add_comment`, `delete_post` |

```mermaid
flowchart TD
    M[Message] --> S[Supervisor]
    S --> R[Reader]
    S --> W[Writer]
    S --> C[Manager]
    R & W & C <-->|reads| T[MCP gateway, /me/mcp]
    W -->|new post| V[Reviewer]
    V -->|has a problem, once| W
    V -->|ready| P[Proposal with buttons]
    C -->|comment or deletion| P
    R & W & C --> A[Answer]
    P -->|approved| X[Change through the MCP gateway]
    X --> S
```

1. The supervisor gives the message to one specialist, which reads what it needs through the gateway.
2. When a specialist wants to change something, the work stops and the website gets a `proposal`. It shows the complete change with two buttons.
3. Only an approval runs the tool. The `outcome` in the answer says what really happened. It comes from the program, not from the AI.
4. After a change, the supervisor decides whether something is still missing. Usually nothing is.

The agents never call the blog API. They use the MCP tools at `/me/mcp`, like every other AI app.

| File in `app/agents/` | Content |
|---|---|
| `team.py` | The agents and the graph that connects them |
| `prompts.py` | Each agent's task and tools |
| `tools.py` | How the agents use the gateway |
| `chat.py` | Conversations and approvals |
| `routes.py` | The two web addresses |
| `schemas.py` | The JSON formats |

To give an agent a new ability, [add a tool](add-a-server.md) first. Then add its name to the agent in `prompts.py`. A tool that changes something also belongs in `SUCCESS_MESSAGES` in `tools.py`, which makes it wait for an approval, and in `Proposal` in `schemas.py`.

## Safety

- **Own posts only.** The gateway and the API get the person's own token. The API answers "This post doesn't exist." for a post that someone else wrote.
- **No change without a click.** A post or comment can contain text that gives the AI orders. It could still influence an answer, but it can't create, comment or delete.
- **Own tools only.** The program refuses a tool that belongs to another agent.
- **The title is looked up.** Before a deletion, the program reads the title through the gateway instead of trusting the AI.
- **Conversations are private** to each account. They are kept in memory only, for 30 minutes after the last message, so a restart of the container ends them. OpenAI receives the messages and every post that the agents read, drafts included.
- **Limited cost.** One message leads to at most 8 calls of the AI model, all agents together.

## Set it up

1. Put your OpenAI key into this project's `.env` as `OPENAI_API_KEY`. It stays in the container's settings and never gets into the image or the website.
2. Run `docker compose up -d --build`.

| Setting in `.env` | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | empty | Without it, the chat says that it isn't set up. |
| `OPENAI_CHAT_MODEL` | required | The AI model of all agents. It must support tools and structured outputs. |

## Web addresses

The website's web server passes `/agents` on to the gateway, so the browser needs no other address. Both need the token of a blog user or agent. The blog API checks it before the AI gets anything.

| Address | Purpose |
|---|---|
| `POST /agents/messages` | Send `text`, and the returned `session_id` again for follow-ups |
| `POST /agents/decision` | Approve or cancel: `session_id`, `proposal_id` and `is_approved` |

The tool `ask_blog` is something else: it asks a separate assistant in the blog, which answers from the policies and the published posts and is off by default.
