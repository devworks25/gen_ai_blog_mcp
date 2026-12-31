# Chat agents

The chat window of the website talks to a small team of AI agents, built with LangGraph and LangChain. The team can answer questions about the policies and posts, find and read posts, write a new post, comment on a published post, and delete the person's own posts. It can't change a post or approve anything.

## The agents

| Agent | Task | Tools |
|---|---|---|
| Supervisor | Chooses who answers a message | none |
| Reader | Answers every search and question with `ask_blog`. Lists the newest posts, and summarizes a named post or its comments | `ask_blog`, reading without `search_posts` |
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

## Searches and questions

The reader passes every search and every question to the tool `ask_blog`. It doesn't have the normal search, `search_posts`. The writer and the manager use that only to find the post that a change is about. The blog's own assistant answers it from the policies and the published posts, and the program adds a line with links to the posts that the answer uses. The names of the policy files are internal, so neither the agents nor `ask_blog` get them. This answer goes to the person as it is, because letting the reader write it again would cost time and money. If the person asked for something else in the same message, the reader finishes the rest, and the program puts the assistant's answer unchanged above it.

`ask_blog` needs `CHAT_ENABLED=true` in the blog's `.env`. While it is off, the chat can't answer searches or questions.

## Without a sign-in

Visitors can ask and read. For them, the agents use the public address `/mcp`, which has no tool that writes or that shows someone's own posts. A visitor who wants to write, comment or delete gets `needs_sign_in` in the answer, and the website shows a login button.

| File in `app/agents/` | Content |
|---|---|
| `team.py` | The agents and the graph that connects them |
| `model.py` | The calls to the AI model |
| `conversation.py` | Shortens and describes the chat history |
| `prompts.py` | Each agent's task and tools |
| `tools.py` | How the agents use the gateway |
| `chat.py` | Conversations and approvals |
| `limits.py` | How much visitors without a sign-in can write |
| `routes.py` | The two web addresses |
| `schemas.py` | The JSON formats |

To give an agent a new ability, [add a tool](add-a-server.md) first. Then add its name to the agent in `prompts.py`. A tool that changes something also belongs in `SUCCESS_MESSAGES` in `tools.py`, which makes it wait for an approval, and in `Proposal` in `schemas.py`.

## Safety

- **Own posts only.** The gateway and the API get the person's own token. The API answers "This post doesn't exist." for a post that someone else wrote.
- **No change without a click.** A post or comment can contain text that gives the AI orders. It could still influence an answer, but it can't create, comment or delete.
- **Own tools only.** The program refuses a tool that belongs to another agent.
- **The title is looked up.** Before a deletion, the program reads the title through the gateway instead of trusting the AI.
- **Conversations are private** to each account. A visitor's conversation is private through its long random ID, which the program chooses. They are kept in memory only, for 30 minutes after the last message, so a restart of the container ends them. OpenAI receives the messages and every post that the agents read, drafts included.
- **Limited cost.** One message leads to at most 8 calls of the AI model, all agents together. A visitor without a sign-in also has the `VISITOR_` limits below.

## Set it up

1. Put your OpenAI key into this project's `.env` as `OPENAI_API_KEY`. It stays in the container's settings and never gets into the image or the website.
2. Run `docker compose up -d --build`.

| Setting in `.env` | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | empty | Without it, the chat says that it isn't set up. |
| `OPENAI_CHAT_MODEL` | required | The AI model of all agents. It must support tools and structured outputs. |
| `WEBSITE_URL` | required | The website's address, for the links to posts. |
| `VISITOR_QUESTIONS_PER_HOUR` | required | Messages of one visitor per hour, without a sign-in. |
| `VISITOR_QUESTIONS_PER_DAY` | required | Messages of all visitors together per day (UTC). A restart begins at 0 again. The blog API's own limit for `ask_blog` survives a restart. |
| `VISITOR_QUESTION_LENGTH` | required | Longest message of a visitor, in characters. |
| `FORWARDED_ALLOW_IPS` | required | Programs that may pass on a visitor's address. |

## Web addresses

The website's web server passes `/agents` on to the gateway, so the browser needs no other address. A message works with or without the token of a blog user or agent, a decision only with it. The blog API checks a token before the AI gets anything.

| Address | Purpose |
|---|---|
| `POST /agents/messages` | Send `text`, and the returned `session_id` again for follow-ups |
| `POST /agents/decision` | Approve or cancel: `session_id`, `proposal_id` and `is_approved` |
