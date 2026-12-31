"""Holds the conversations between people and the agents.

The agents only suggest changes. A change is made here, after the person approves it in
the chat. So a text in a post or comment can never make the agents change anything.
"""

import logging
import time
from uuid import uuid4

from fastmcp.exceptions import ToolError
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    InvalidToolCall,
    ToolCall,
    ToolMessage,
)

from app.agents import team, tools
from app.agents.conversation import find_open_call, shorten_conversation
from app.agents.schemas import ChatAnswer, Outcome
from app.agents.tools import Caller

logger = logging.getLogger(__name__)

CONVERSATION_SECONDS = 30 * 60
DECLINED_RESULT = "The person did not approve this."
DECLINED_REPLY = "Okay, I haven't changed anything."
UNFINISHED_REPLY = "I couldn't finish this. Please try again with a smaller step."
UNKNOWN_RESULT_MESSAGE = (
    "The blog didn't answer. Check whether the change was made before you try again."
)

# Each conversation with its last use. It is kept only in this program's memory. The key
# is the account, or None for a visitor, and the session ID.
conversations: dict[tuple[int | None, str], tuple[float, list[AnyMessage]]] = {}


class ProposalClosedError(Exception):
    """The person decided about a proposal that no longer waits for a decision."""


def forget_old_conversations() -> None:
    """Remove the conversations that nobody has used for a while."""
    oldest_time = time.monotonic() - CONVERSATION_SECONDS
    for key, (last_use, _) in list(conversations.items()):
        if last_use < oldest_time:
            del conversations[key]


def read_reply(state: team.TeamState) -> str:
    """Find what the person reads after the agents have finished.

    Args:
        state: The agents' finished work.

    Returns:
        The text. Empty if a proposal or an outcome already says everything.
    """
    # An agent may write "I'll delete it now", but nothing has happened yet.
    if state["proposal"] is not None or state["agent"] == "nobody":
        return ""
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage):
        return last_message.text
    # The agents used up their AI calls. The answers so far are still worth showing.
    return "\n\n".join(state["rag_answers"]) or UNFINISHED_REPLY


class Chat:
    """One person's conversation with the agents."""

    def __init__(self, caller: Caller, session_id: str) -> None:
        """Remember who is talking to the agents.

        Args:
            caller: The person. The account keeps the chats of signed-in people private.
            session_id: The conversation. A visitor can only continue one that exists,
                because nothing but its random ID keeps it private.
        """
        self.caller = caller
        if not caller.is_signed_in and (None, session_id) not in conversations:
            session_id = str(uuid4())
        self.key = (caller.account_id, session_id)
        self.session_id = session_id

    async def answer_message(self, text: str) -> ChatAnswer:
        """Answer a message, or propose a change.

        Args:
            text: What the person wrote.

        Returns:
            The answer.
        """
        earlier_messages = self.take_messages()
        messages = list(earlier_messages)
        open_call = find_open_call(messages)
        if open_call is not None:
            # Writing something else instead of approving counts as "no".
            messages.append(ToolMessage(DECLINED_RESULT, tool_call_id=open_call["id"]))
        messages.append(HumanMessage(text))
        try:
            return await self.continue_conversation(messages)
        except Exception:
            # The person can send the same message again.
            self.save_messages(earlier_messages)
            raise

    async def decide(self, proposal_id: str, is_approved: bool) -> ChatAnswer:
        """Make a proposed change, or drop it.

        Args:
            proposal_id: The proposal that the person saw.
            is_approved: Whether the person approved it.

        Returns:
            What happened, and the agents' next words.

        Raises:
            ProposalClosedError: If this proposal no longer waits for a decision.
        """
        # Taking the messages out stops a double click from acting twice.
        messages = self.take_messages()
        open_call = find_open_call(messages)
        if open_call is None or open_call["id"] != proposal_id:
            self.save_messages(messages)
            raise ProposalClosedError
        if not is_approved:
            messages.append(ToolMessage(DECLINED_RESULT, tool_call_id=proposal_id))
            messages.append(AIMessage(DECLINED_REPLY))
            self.save_messages(messages)
            return ChatAnswer(session_id=self.session_id, reply=DECLINED_REPLY)

        outcome = await self.make_change(open_call)
        messages.append(ToolMessage(outcome.message, tool_call_id=proposal_id))
        self.save_messages(messages)
        try:
            answer = await self.continue_conversation(messages)
        except Exception:
            # The change is made. The person must learn that, whatever fails now.
            logger.exception("The agents failed after a change")
            answer = ChatAnswer(session_id=self.session_id)
        answer.outcome = outcome
        return answer

    async def make_change(self, tool_call: ToolCall | InvalidToolCall) -> Outcome:
        """Run the tool that the person approved.

        Args:
            tool_call: The approved call.

        Returns:
            What happened. The person and the agents read the same text.
        """
        try:
            async with tools.open_gateway(self.caller) as gateway:
                await tools.run_tool(gateway, tool_call)
        except ToolError as error:
            return Outcome(is_successful=False, message=str(error))
        except Exception:
            logger.exception("The gateway failed during a change")
            return Outcome(is_successful=False, message=UNKNOWN_RESULT_MESSAGE)
        message = tools.SUCCESS_MESSAGES[tool_call["name"]]
        return Outcome(is_successful=True, message=message)

    async def continue_conversation(self, messages: list[AnyMessage]) -> ChatAnswer:
        """Let the agents work, and save the conversation.

        Args:
            messages: The conversation so far.

        Returns:
            The answer, with a proposal if the agents want to change something.
        """
        async with tools.open_gateway(self.caller) as gateway:
            context = team.TeamContext(
                gateway, await tools.list_tools(gateway), self.caller.is_signed_in
            )
            state = await team.run_team(messages, context)
        self.save_messages(shorten_conversation(state["messages"]))
        return ChatAnswer(
            session_id=self.session_id,
            reply=read_reply(state),
            proposal=state["proposal"],
            needs_sign_in=state["needs_sign_in"],
        )

    def take_messages(self) -> list[AnyMessage]:
        """Read the conversation and remove it until it is saved again.

        Returns:
            Its messages. Empty for a new or expired conversation.
        """
        forget_old_conversations()
        _, messages = conversations.pop(self.key, (0.0, []))
        return messages

    def save_messages(self, messages: list[AnyMessage]) -> None:
        """Keep the conversation for the next message.

        Args:
            messages: Its messages.
        """
        if messages:
            conversations[self.key] = (time.monotonic(), messages)
