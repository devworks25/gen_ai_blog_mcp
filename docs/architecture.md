# Architecture

```mermaid
flowchart TD
    A[Claude or another AI app] -->|MCP| G
    subgraph G[Gateway, in the genai_blog_mcp container]
        L[Log: audit.py] --> R[Rate limit: app.py] --> V[List of servers: registry.py]
        V --> P[Posts server]
        V --> C[Comments server]
        V --> W[Writing server]
        V --> S[Assistant server]
        P --> B[blog_api.py]
        C --> B
        W --> B
        S --> B
        B --> O[Sign-in: okta.py]
    end
    O -->|link for the person| OK[Okta]
    B -->|HTTP| API[Blog API, genai_blog]
    API --> D[(PostgreSQL)]
```

The AI app connects to one address. The gateway logs and limits each call, then passes it to the server that has the tool. The servers know nothing about logs, limits or sign-in. `blog_api.py` adds the person's token where the API needs one.

## One process

All servers run inside the gateway's process. For a blog, separate processes would only add things to start and watch. Each server is still a complete MCP server, so one can move out later: run it at its own address, and put FastMCP's `create_proxy("http://its-address/mcp")` in the list in `registry.py` instead.

## Safety

- The blog API decides what each person may read and change, because it gets that person's own token. New posts and comments wait for approval.
- Inputs are checked before the API is called. A slug can't contain slashes or dots, so it can't lead to another address of the API.
- The log has the name, result and duration of a tool call, but not what someone searched for.
- Posts and comments could contain text that tries to give the AI orders. The gateway tells the AI to treat them as content. That lowers the risk but can't remove it, which matters most once tools can write.

## The chat agents

The agents in `agents/` run in the same container, but they are a client of the gateway like any other: they connect to `/me/mcp` with the person's token. So the log, the rate limit and the rights are the same for them. [Chat agents](chat-agents.md) explains how they work together.

## Docker

The `genai_blog_mcp` container runs the gateway's web address all the time. For Claude Desktop, `docker exec` starts a second gateway program in the same container, which ends when Claude closes. Both reach the blog API through `host.docker.internal`, Docker's name for the Mac. The blog's own containers don't need a change.

## Why the sign-in works like this

Claude Desktop talks to its gateway program directly (stdio). The [MCP rules](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) say that such a gateway shouldn't use MCP's own web sign-in. So the gateway signs the person in itself, with Okta's normal browser sign-in (authorization code with PKCE). A container can't open the browser, so the person gets a link.

This is safe because each gateway program serves one person and keeps their token to itself. The web address is different: every program on the computer can reach it, and would write in that person's name. There, `/mcp` offers only the public servers: posts, comments and the assistant.

## Questions without a sign-in

Everything that comes from the policies and the published posts can be asked without a sign-in, at every address. `ask_blog` sends the person's token along if there is one, and never asks for a sign-in.

Each question costs OpenAI credit, so the blog API limits the questions of visitors. It needs the visitor's address for that. The website's web server, the agents and the gateway pass it on in the `X-Forwarded-For` header, and each one believes only the addresses in `FORWARDED_ALLOW_IPS`. Before going online, set this to exactly your own servers.

## The web address for the website's chat

The website has many users. `/me/mcp` therefore needs the access token of the person in every request. The gateway checks that Okta issued it for the blog (signature, issuer, audience and expiry), and passes exactly this token to the blog API, which checks it again. Nothing is kept between requests, and Claude Desktop's sign-in lives in another program, so nobody can act for someone else. Without the Okta settings, this address doesn't exist.

**A known shortcut:** the token is issued for the blog API (`api://blog`), not for the gateway. The [MCP rules](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) ask for a separate token for each, so that a gateway can't misuse one. It is acceptable here, because the gateway belongs to the same blog, calls only this API, and can be reached only from this computer. Before the gateway goes online, exchange the token at Okta for one that is meant for the gateway.

To put the gateway online later, each caller needs a sign-in of their own. FastMCP's [OAuth proxy](https://gofastmcp.com/servers/auth/oauth-proxy) fits that. It would go into `auth/`, and the rate limit already counts per signed-in person.
