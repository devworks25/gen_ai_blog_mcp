"""The two web addresses that the website's chat window calls."""

import logging
from collections.abc import Awaitable
from uuid import uuid4

from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.agents.chat import Chat, ProposalClosedError
from app.agents.schemas import ChatAnswer, DecisionInput, MessageInput
from app.auth.web import find_person
from app.core.errors import GatewayError

logger = logging.getLogger(__name__)


async def show_error(request: Request, error: HTTPException) -> JSONResponse:
    """Send an error in the same format as the blog API.

    Args:
        request: The request. Starlette always passes it.
        error: The error.

    Returns:
        The message as JSON.
    """
    return JSONResponse({"error": {"message": error.detail}}, error.status_code)


async def read_input[Input: BaseModel](
    request: Request, input_type: type[Input]
) -> Input:
    """Read and check the JSON of a request.

    Args:
        request: The request.
        input_type: The expected format.

    Returns:
        The checked values.

    Raises:
        HTTPException: If something is missing or wrong.
    """
    try:
        return input_type.model_validate_json(await request.body())
    except ValidationError as error:
        message = "Write a message of up to 4000 characters."
        raise HTTPException(422, message) from error


async def wait_for_answer(answer: Awaitable[ChatAnswer]) -> JSONResponse:
    """Wait for the agents, and explain what went wrong if they fail.

    Args:
        answer: The agents' running work.

    Returns:
        The answer as JSON.

    Raises:
        HTTPException: If there is no answer.
    """
    try:
        return JSONResponse((await answer).model_dump())
    except ProposalClosedError as error:
        message = "This suggestion is no longer open. Ask the assistant again."
        raise HTTPException(409, message) from error
    except GatewayError as error:
        raise HTTPException(503, str(error)) from error
    except Exception as error:
        logger.exception("The agents failed")
        message = "The assistant is unavailable right now. Try again shortly."
        raise HTTPException(503, message) from error


async def send_message(request: Request) -> JSONResponse:
    """Answer a message of the signed-in person, or propose a change.

    Args:
        request: The request, with a MessageInput.

    Returns:
        A ChatAnswer, whose session_id continues the conversation.
    """
    person = await find_person(request)
    message = await read_input(request, MessageInput)
    session_id = message.session_id or str(uuid4())
    chat = Chat(person.account_id, person.access_token, session_id)
    return await wait_for_answer(chat.answer_message(message.text))


async def send_decision(request: Request) -> JSONResponse:
    """Make the proposed change, or cancel it.

    Args:
        request: The request, with a DecisionInput.

    Returns:
        A ChatAnswer with the outcome.
    """
    person = await find_person(request)
    decision = await read_input(request, DecisionInput)
    chat = Chat(person.account_id, person.access_token, decision.session_id)
    return await wait_for_answer(
        chat.decide(decision.proposal_id, decision.is_approved)
    )


AGENT_ROUTES = [
    Route("/agents/messages", send_message, methods=["POST"]),
    Route("/agents/decision", send_decision, methods=["POST"]),
]
