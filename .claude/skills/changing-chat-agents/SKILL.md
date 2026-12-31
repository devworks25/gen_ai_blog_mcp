---
name: changing-chat-agents
description: Changes the LangGraph agents behind the website's chat in genai_blog_mcp. Use when the user wants the chat to do something new, answer differently or use another prompt, asks for a new agent, or mentions the supervisor, reader, writer, reviewer or manager. For the look of the chat window, use changing-chat-window instead.
---

# Change the chat agents

Follow the rules in the `following-mcp-rules` skill. [Chat agents](../../../docs/chat-agents.md) shows the team, the graph and the safety rules.

## Give an agent a new ability

1. The agent needs an MCP tool. If there is none, start with the `adding-mcp-tools` skill.
2. Add the tool's name to the agent in `SPECIALISTS` in `app/agents/prompts.py`, and describe the task there.
3. If the tool changes something, it must wait for the person's click:
   - Add it to `SUCCESS_MESSAGES` in `app/agents/tools.py`.
   - Add it to `action` of `Proposal` in `app/agents/schemas.py`.
   - If it is about an existing post, let `read_post_title` in `tools.py` look up the title.
   - Add its question and button to the website: `ProposalCard.tsx` and `chatAgent.types.ts` in `genai_blog_ui`.
4. If the supervisor should now choose this agent for more tasks, say so in `SUPERVISOR_PROMPT`.

## Add an agent

First check whether an existing agent can do the task with one more tool. If not:

1. Describe it in `SPECIALISTS`, and tell the supervisor in `SUPERVISOR_PROMPT` when to choose it.
2. Add its name to `agent` of `Assignment` in `app/agents/team.py`. The graph connects every agent in `SPECIALISTS` by itself.

## Afterwards

- Add a test in `tests/unit/test_agents.py`, which uses a stand-in for the AI model.
- Update the tables in `docs/chat-agents.md`.
- Build again, and try the chat on the website signed out and signed in. A restart ends all open chats.
