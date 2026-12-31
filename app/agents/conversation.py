"""Reads, shortens and describes the messages of a chat."""

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    InvalidToolCall,
    ToolCall,
)

# These limits keep the cost of one message small.
MAX_MESSAGES = 30
# The supervisor and the reviewer see only the start of each recent message.
OVERVIEW_MESSAGES = 10
OVERVIEW_TEXT_LENGTH = 500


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
