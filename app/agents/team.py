"""The team of AI agents behind the chat, connected with LangGraph.

The supervisor gives each message to one specialist: the reader, the writer or the
manager. The reviewer checks every new post before the person sees it. A specialist can
read by itself, but the work stops at every change, because only the person can approve
one.
"""

import operator
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from fastmcp import Client
from fastmcp.exceptions import ToolError
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    InvalidToolCall,
    SystemMessage,
    ToolCall,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field, ValidationError

from app.agents.prompts import (
    REVIEWER_PROMPT,
    SHARED_RULES,
    SPECIALISTS,
    SUPERVISOR_PROMPT,
    VISITOR_RULE,
)
from app.agents.schemas import Proposal
from app.agents.tools import (
    SUCCESS_MESSAGES,
    ask_assistant,
    create_proposal,
    run_tool,
)
from app.core.config import get_settings
from app.core.errors import GatewayError

# These limits keep the cost of one message small.
MAX_AI_CALLS = 8
MAX_MESSAGES = 30
MAX_ANSWER_TOKENS = 4000
# The supervisor and the reviewer see only the start of each recent message.
OVERVIEW_MESSAGES = 10
OVERVIEW_TEXT_LENGTH = 500

SIGN_IN_REPLY = (
    "You can ask me anything about the blog without signing in. To write a post, "
    "comment, or delete your own post, please sign in first."
)
SHOWN_ANSWER_NOTE = "The person sees the answer in the next message."
NOTHING_MISSING = "NOTHING"
KEPT_ANSWER_NOTE = (
    "The website shows the person the answer below, word for word, above your text. So "
    "don't repeat or summarize it. Go on with the other things that the person asked "
    f"for. If nothing else is missing, write only {NOTHING_MISSING}."
)


class Assignment(BaseModel):
    """The supervisor's choice."""

    # The model fills in the fields in this order, so it thinks before it chooses.
    missing_parts: list[str] = Field(
        description="What the person asked for and is still missing."
    )
    agent: Literal["reader", "writer", "manager", "nobody"]
    language: str = Field(
        description="The language in which the person writes their messages."
    )


class Review(BaseModel):
    """The reviewer's opinion about a new post."""

    is_ready: bool
    problems: str = Field(
        description="What the writer must fix. Empty if the post is ready."
    )


class TeamState(TypedDict):
    """What the agents share while they work on one message."""

    messages: Annotated[list[AnyMessage], operator.add]
    agent: str
    language: str
    # Whether one answer of the blog's assistant is all that the person asked for.
    has_one_part: bool
    # Its answers to the parts so far. The program adds them to the reader's last text.
    rag_answers: Annotated[list[str], operator.add]
    needs_sign_in: bool
    ai_calls: Annotated[int, operator.add]
    is_reviewed: bool
    proposal: Proposal | None


@dataclass(frozen=True)
class TeamContext:
    """What the agents need for one person. It is never stored."""

    gateway: Client
    tools: dict[str, dict[str, Any]]
    is_signed_in: bool


def open_model() -> ChatOpenAI:
    """Connect to the AI model that all agents use.

    Returns:
        The model.

    Raises:
        GatewayError: If there is no API key.
    """
    settings = get_settings()
    if settings.openai_api_key.get_secret_value() == "":
        raise GatewayError("The chat isn't set up yet. OPENAI_API_KEY is missing.")
    return ChatOpenAI(
        model=settings.openai_chat_model,
        api_key=settings.openai_api_key,
        timeout=60,
        max_completion_tokens=MAX_ANSWER_TOKENS,
    )


async def ask_specialist(
    messages: list[AnyMessage], tools: list[dict[str, Any]]
) -> AIMessage:
    """Ask a specialist for the next step.

    Args:
        messages: The specialist's task and the conversation.
        tools: The tools that the specialist may ask for.

    Returns:
        A text, or a call of one tool.
    """
    # One tool at a time, so that the person approves each change separately.
    return (
        await open_model()
        .bind_tools(tools, parallel_tool_calls=False)
        .ainvoke(messages)
    )


async def ask_for_choice[Choice: BaseModel](
    prompt: str, text: str, choice_type: type[Choice]
) -> Choice:
    """Ask the supervisor or the reviewer to fill in a small form.

    Args:
        prompt: The agent's task.
        text: What the agent decides about.
        choice_type: The form.

    Returns:
        The filled-in form.
    """
    model = open_model().with_structured_output(
        choice_type, method="json_schema", strict=True
    )
    return await model.ainvoke([SystemMessage(prompt), HumanMessage(text)])


def find_open_call(messages: list[AnyMessage]) -> ToolCall | InvalidToolCall | None:
    """Find the tool call that has no result yet.

    Args:
        messages: The conversation.

    Returns:
        The AI's call, or None if nothing is open.
    """
    if not messages or not isinstance(messages[-1], AIMessage):
        return None
    # LangChain keeps calls with broken values in a separate list.
    tool_calls = [*messages[-1].tool_calls, *messages[-1].invalid_tool_calls]
    return tool_calls[0] if tool_calls else None


def shorten_conversation(messages: list[AnyMessage]) -> list[AnyMessage]:
    """Forget the oldest parts of a long conversation.

    Args:
        messages: The conversation.

    Returns:
        The newest part. It starts with a message of the person, because a tool's
        result is only valid together with the call before it.
    """
    for index, message in enumerate(messages):
        if isinstance(message, HumanMessage) and len(messages) - index <= MAX_MESSAGES:
            return messages[index:]
    return messages


def shorten(text: str, length: int) -> str:
    """Cut a long text, and say so. Otherwise the AI believes that the rest is missing.

    Args:
        text: The text.
        length: How many characters to keep.

    Returns:
        The text or its start.
    """
    return text if len(text) <= length else f"{text[:length]} [shortened]"


def describe_call(tool_call: ToolCall | InvalidToolCall) -> str:
    """Say in one line what a specialist wanted to do.

    Args:
        tool_call: The specialist's call.

    Returns:
        The tool and the start of each value.
    """
    if not isinstance(tool_call["args"], dict):
        return f"calls {tool_call['name']}"
    values = [
        f"{name}: {shorten(str(value), 80)}"
        for name, value in tool_call["args"].items()
    ]
    return f"calls {tool_call['name']} with {', '.join(values)}"


def describe_conversation(messages: list[AnyMessage]) -> str:
    """Give the supervisor and the reviewer a short overview of the conversation.

    Args:
        messages: The conversation.

    Returns:
        One paragraph for each recent message.
    """
    speakers = {"human": "Person", "ai": "Assistant", "tool": "Tool result"}
    paragraphs = []
    for message in messages[-OVERVIEW_MESSAGES:]:
        tool_call = find_open_call([message])
        text = message.text if tool_call is None else describe_call(tool_call)
        paragraphs.append(
            f"{speakers[message.type]}: {shorten(text, OVERVIEW_TEXT_LENGTH)}"
        )
    return "\n\n".join(paragraphs)


async def supervise_team(
    state: TeamState, runtime: Runtime[TeamContext]
) -> dict[str, Any]:
    """Choose the specialist for the next step.

    Args:
        state: The team's work so far.
        runtime: Knows whether the person is signed in.

    Returns:
        The chosen agent. For a visitor who wants a change, a request to sign in.
    """
    messages = state["messages"]
    assignment = await ask_for_choice(
        SUPERVISOR_PROMPT, describe_conversation(messages), Assignment
    )
    agent = assignment.agent
    is_new_message = isinstance(messages[-1], HumanMessage)
    if is_new_message and agent == "nobody":
        # A new message always gets an answer, even if it is only "thanks".
        agent = "reader"
    if not is_new_message and not assignment.missing_parts:
        agent = "nobody"
    choice = {
        "agent": agent,
        "language": assignment.language,
        "has_one_part": len(assignment.missing_parts) <= 1,
        "ai_calls": 1,
    }
    if agent in ("writer", "manager") and not runtime.context.is_signed_in:
        choice |= {"needs_sign_in": True, "messages": [AIMessage(SIGN_IN_REPLY)]}
    return choice


async def work_as_specialist(
    state: TeamState, runtime: Runtime[TeamContext]
) -> dict[str, Any]:
    """Let the chosen specialist answer or ask for a tool.

    Args:
        state: The team's work so far.
        runtime: Holds the tools.

    Returns:
        The specialist's message.
    """
    specialist = SPECIALISTS[state["agent"]]
    offered_tools = runtime.context.tools
    tools = [
        offered_tools[name] for name in specialist.tool_names if name in offered_tools
    ]
    # Without this, the titles of posts can lead the AI into another language.
    language_rule = f"- Talk to the person in this language: {state['language']}"
    visitor_rule = "" if runtime.context.is_signed_in else VISITOR_RULE
    prompt = SystemMessage(
        f"{specialist.task}\n{SHARED_RULES}{language_rule}{visitor_rule}"
    )
    message = await ask_specialist(
        [prompt, *shorten_conversation(state["messages"])], tools
    )
    if state["rag_answers"] and find_open_call([message]) is None:
        message = add_answers(state["rag_answers"], message.text)
    return {"messages": [message], "ai_calls": 1}


def add_answers(answers: list[str], text: str) -> AIMessage:
    """Put the answers of the blog's assistant above the reader's own text.

    The reader can't be trusted to pass them on: sometimes it only repeats the question.

    Args:
        answers: The answers.
        text: What the reader wrote about the other parts.

    Returns:
        The complete reply.
    """
    is_empty = text.strip(" .\n") in ("", NOTHING_MISSING)
    return AIMessage("\n\n".join(answers if is_empty else [*answers, text]))


def check_permission(
    agent: str, tool_name: str, offered_tools: dict[str, dict[str, Any]]
) -> None:
    """Make sure that a specialist uses only its own tools.

    Args:
        agent: The specialist.
        tool_name: The tool that it asked for.
        offered_tools: What the gateway offers this person. Visitors get less.

    Raises:
        ToolError: If the specialist or the person doesn't have this tool.
    """
    if tool_name not in SPECIALISTS[agent].tool_names or tool_name not in offered_tools:
        raise ToolError("There is no such tool.")


async def use_tool(state: TeamState, runtime: Runtime[TeamContext]) -> dict[str, Any]:
    """Read something for the specialist, or turn a change into a proposal.

    Args:
        state: The team's work so far.
        runtime: Holds the connection to the MCP gateway.

    Returns:
        The tool's result, or the proposal.
    """
    tool_call = find_open_call(state["messages"])
    gateway = runtime.context.gateway
    try:
        check_permission(state["agent"], tool_call["name"], runtime.context.tools)
        if tool_call["name"] in SUCCESS_MESSAGES:
            return {"proposal": await create_proposal(gateway, tool_call)}
        if tool_call["name"] == "ask_blog":
            answer = await ask_assistant(gateway, tool_call)
            return pass_on_answer(answer, tool_call["id"], state["has_one_part"])
        result_text = await run_tool(gateway, tool_call)
    except ToolError as error:
        result_text = str(error)
    except (ValueError, ValidationError):
        result_text = "These values are not valid."
    return {"messages": [ToolMessage(result_text, tool_call_id=tool_call["id"])]}


def pass_on_answer(answer: str, call_id: str, is_complete: bool) -> dict[str, Any]:
    """Show the answer of the blog's assistant, or let the reader finish the rest.

    Another AI wrote this answer already. Showing it directly saves the time and the
    cost of letting the reader write it again.

    Args:
        answer: The answer with its related posts.
        call_id: The reader's call.
        is_complete: Whether the person asked for nothing else.

    Returns:
        The new messages. An answer at the end goes to the person.
    """
    if not is_complete:
        note = f"{KEPT_ANSWER_NOTE}\n\n{answer}"
        message = ToolMessage(note, tool_call_id=call_id)
        return {"ai_calls": 1, "messages": [message], "rag_answers": [answer]}
    note = ToolMessage(SHOWN_ANSWER_NOTE, tool_call_id=call_id)
    return {"ai_calls": 1, "messages": [note, AIMessage(answer)]}


async def review_post(state: TeamState) -> dict[str, Any]:
    """Check a new post, and send it back to the writer if it has a real problem.

    Args:
        state: The team's work so far.

    Returns:
        Nothing new if the post is ready. Otherwise the problems, without the proposal.
    """
    proposal = state["proposal"]
    word_count = len(proposal.text.split())
    text = (
        f"The conversation:\n{describe_conversation(state['messages'][:-1])}\n\n"
        f"The new post, with {word_count} words:\n"
        f"# {proposal.post_title}\n{proposal.text}\n\n"
        f"Summary: {proposal.summary}\n_tags: {', '.join(proposal.tags)}"
    )
    review = await ask_for_choice(REVIEWER_PROMPT, text, Review)
    if review.is_ready:
        return {"is_reviewed": True, "ai_calls": 1}
    answer = (
        "Not saved yet. The person hasn't seen this post. The reviewer found problems. "
        "Fix them and call create_post again with the complete post."
        f"\n\n{review.problems}"
    )
    message = ToolMessage(answer, tool_call_id=proposal.id)
    return {"is_reviewed": True, "ai_calls": 1, "proposal": None, "messages": [message]}


def choose_specialist(state: TeamState) -> str:
    """Follow the supervisor's choice.

    Args:
        state: The team's work so far.

    Returns:
        The next step.
    """
    is_finished = state["agent"] == "nobody" or state["needs_sign_in"]
    return END if is_finished else state["agent"]


def continue_after_specialist(state: TeamState) -> str:
    """Use a tool if the specialist asked for one.

    Args:
        state: The team's work so far.

    Returns:
        The next step.
    """
    return END if find_open_call(state["messages"]) is None else "tools"


def continue_after_tool(state: TeamState) -> str:
    """Go back to the specialist, or show an answer or a proposal.

    New posts are reviewed once.

    Args:
        state: The team's work so far.

    Returns:
        The next step.
    """
    remaining_calls = MAX_AI_CALLS - state["ai_calls"]
    proposal = state["proposal"]
    if isinstance(state["messages"][-1], AIMessage) and proposal is None:
        return END
    if proposal is None:
        return state["agent"] if remaining_calls > 0 else END
    # A review can lead to one more call of the writer.
    needs_review = (
        proposal.action == "create_post"
        and not state["is_reviewed"]
        and remaining_calls >= 2
    )
    return "reviewer" if needs_review else END


def continue_after_review(state: TeamState) -> str:
    """Show the post to the person, or let the writer improve it.

    Args:
        state: The team's work so far.

    Returns:
        The next step.
    """
    return "writer" if state["proposal"] is None else END


def build_team() -> Any:
    """Connect the agents.

    Returns:
        The team, ready for messages.
    """
    graph = StateGraph(TeamState, context_schema=TeamContext)
    graph.add_node("supervisor", supervise_team)
    graph.add_node("tools", use_tool)
    graph.add_node("reviewer", review_post)
    for name in SPECIALISTS:
        graph.add_node(name, work_as_specialist)
        graph.add_conditional_edges(name, continue_after_specialist, ["tools", END])
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", choose_specialist, [*SPECIALISTS, END])
    graph.add_conditional_edges(
        "tools", continue_after_tool, [*SPECIALISTS, "reviewer", END]
    )
    graph.add_conditional_edges("reviewer", continue_after_review, ["writer", END])
    return graph.compile()


TEAM = build_team()


async def run_team(messages: list[AnyMessage], context: TeamContext) -> TeamState:
    """Let the agents work until there is an answer or a change to approve.

    Args:
        messages: The conversation so far.
        context: The person's connection to the gateway, and its tools.

    Returns:
        The finished work. Its messages include the new ones.
    """
    start = TeamState(
        messages=messages,
        agent="",
        language="",
        has_one_part=False,
        rag_answers=[],
        needs_sign_in=False,
        ai_calls=0,
        is_reviewed=False,
        proposal=None,
    )
    return await TEAM.ainvoke(start, context=context)
