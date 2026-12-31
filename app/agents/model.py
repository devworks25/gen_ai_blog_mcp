"""The calls to the AI model that all agents use."""

from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.errors import GatewayError

# This limit keeps the cost of one call small.
MAX_ANSWER_TOKENS = 4000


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
