"""The chat agents, with a stand-in for the AI model and the real gateway."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import httpx2
import pytest
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from pydantic import BaseModel, SecretStr

from app.agents import chat, team, tools
from app.core.config import get_settings

from .conftest import COMMENT, POST, FakeBlogApi, create_token, run

NEW_POST = {
    "title": "About RAG",
    "content": "RAG **helps**.",
    "summary": "Short",
    "tags": ["RAG"],
}
CHANGES = {"create_post", "update_post", "add_comment", "delete_post"}


class FakeModel:
    """Gives prepared answers and remembers what it was asked."""

    def __init__(self) -> None:
        """Start without answers. Without any left, a specialist says "Done"."""
        self.answers: list[AIMessage] = []
        self.conversations: list[list[AnyMessage]] = []
        self.tool_names: set[str] = set()
        self.agent = "manager"
        self.reviews: list[team.Review] = []
        self.overviews: list[str] = []
        self.is_broken = False

    def plan_call(self, name: str, arguments: dict[str, Any] | str) -> None:
        """Prepare a tool call as the next answer.

        Args:
            name: The tool's name.
            arguments: Its values, or a broken text.
        """
        call_id = f"call-{len(self.answers) + len(self.conversations)}"
        call = {"name": name, "args": arguments, "id": call_id}
        if isinstance(arguments, str):
            broken_calls = [{**call, "error": None}]
            self.answers.append(AIMessage("", invalid_tool_calls=broken_calls))
        else:
            self.answers.append(AIMessage("", tool_calls=[call]))

    async def ask_specialist(
        self, messages: list[AnyMessage], offered_tools: list[dict[str, Any]]
    ) -> AIMessage:
        """Give the next answer of a specialist.

        Args:
            messages: The task and the conversation.
            offered_tools: The offered tools.

        Returns:
            The answer.

        Raises:
            ConnectionError: If the test broke the model.
        """
        if self.is_broken:
            raise ConnectionError
        self.conversations.append(messages[1:])
        self.tool_names = {tool["function"]["name"] for tool in offered_tools}
        return self.answers.pop(0) if self.answers else AIMessage("Done")

    async def ask_for_choice(
        self, prompt: str, text: str, choice_type: type[BaseModel]
    ) -> BaseModel:
        """Decide like the supervisor or the reviewer.

        Args:
            prompt: The agent's task.
            text: What it decides about.
            choice_type: The form.

        Returns:
            The planned agent, or the next review. Without any left, posts are ready.

        Raises:
            ConnectionError: If the test broke the model.
        """
        if self.is_broken:
            raise ConnectionError
        self.overviews.append(text)
        if choice_type is team.Assignment:
            return team.Assignment(
                missing_parts=["A step"], agent=self.agent, language="English"
            )
        if self.reviews:
            return self.reviews.pop(0)
        return team.Review(is_ready=True, problems="")


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    """Replace the AI model.

    Args:
        monkeypatch: Pytest's patching helper.

    Returns:
        The stand-in.
    """
    fake = FakeModel()
    monkeypatch.setattr(team, "ask_specialist", fake.ask_specialist)
    monkeypatch.setattr(team, "ask_for_choice", fake.ask_for_choice)
    return fake


@pytest.fixture
def blog(fake_blog: FakeBlogApi) -> FakeBlogApi:
    """Let the blog API's stand-in accept changes. Only post 1 is the person's own.

    Args:
        fake_blog: The stand-in.

    Returns:
        The stand-in.
    """
    fake_blog.answers |= {
        "/api/v1/me": httpx.Response(200, json={"id": 1}),
        "POST /api/v1/me/posts": httpx.Response(201, json=POST),
        "DELETE /api/v1/me/posts/1": httpx.Response(204),
        "POST /api/v1/posts/first-post/comments": httpx.Response(201, json=COMMENT),
    }
    return fake_blog


class Website:
    """Sends requests like the chat window."""

    def __init__(self, browser: httpx2.AsyncClient) -> None:
        """Start as one signed-in person.

        Args:
            browser: The HTTP client.
        """
        self.browser = browser
        self.headers = {"Authorization": f"Bearer {create_token('dana')}"}

    async def post(self, path: str, body: Any) -> httpx2.Response:
        """Send any request to the agents.

        Args:
            path: "messages" or "decision".
            body: The JSON.

        Returns:
            The response.
        """
        address = f"http://localhost/agents/{path}"
        return await self.browser.post(address, json=body, headers=self.headers)

    async def say(self, text: str, session_id: str | None = None) -> dict[str, Any]:
        """Send a message that gets an answer.

        Args:
            text: The message.
            session_id: The conversation to continue.

        Returns:
            The answer.
        """
        response = await self.post("messages", {"text": text, "session_id": session_id})
        assert response.status_code == 200, response.text
        return response.json()

    async def decide(self, answer: dict, is_approved: bool = True) -> httpx2.Response:
        """Click one of the buttons.

        Args:
            answer: The answer with the proposal.
            is_approved: Which button.

        Returns:
            The response.
        """
        body = {
            "session_id": answer["session_id"],
            "proposal_id": answer["proposal"]["id"],
            "is_approved": is_approved,
        }
        return await self.post("decision", body)


@pytest.fixture
async def website(
    web_app, connect, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Website]:
    """Start the web app, and let the agents reach its /me/mcp without a network.

    Args:
        web_app: The web app.
        connect: Opens MCP connections to it.
        monkeypatch: Pytest's patching helper.

    Yields:
        The website.
    """
    monkeypatch.setattr(tools, "open_gateway", lambda token: connect("/me/mcp", token))
    monkeypatch.setattr(chat, "conversations", {})
    transport = httpx2.ASGITransport(web_app)
    is_started, is_finished = asyncio.Event(), asyncio.Event()

    async def keep_running() -> None:
        """Start and stop the app in the same task, as the MCP library requires."""
        async with run(web_app):
            is_started.set()
            await is_finished.wait()

    server = asyncio.create_task(keep_running())
    await is_started.wait()
    async with httpx2.AsyncClient(transport=transport) as browser:
        yield Website(browser)
    is_finished.set()
    await server


def list_changes(blog: FakeBlogApi) -> list[tuple[str, str]]:
    """List what was changed in the blog.

    Args:
        blog: The blog API's stand-in.

    Returns:
        The method and address of each change.
    """
    return [
        (request.method, request.url.path.removeprefix("/api/v1/"))
        for request in blog.requests
        if request.method != "GET"
    ]


async def test_needs_a_blog_user(website, blog, model) -> None:
    """Visitors, and tokens that the blog refuses, never reach the AI."""
    blog.answers["/api/v1/me"] = httpx.Response(
        401, json={"error": {"message": "Sign in as a blog user."}}
    )
    decision = {"session_id": "a", "proposal_id": "b", "is_approved": True}
    for headers in ({}, {"Authorization": "Basic x"}, website.headers):
        website.headers = headers
        for path, body in (("messages", {"text": "Hi"}), ("decision", decision)):
            response = await website.post(path, body)
            assert response.status_code == 401
            assert response.json()["error"]["message"]
    assert model.overviews == []


async def test_reads_with_own_token(website, blog, model) -> None:
    """Reading needs no approval, and the blog gets the caller's own token."""
    model.plan_call("list_my_posts", {})
    answer = await website.say("My posts?")
    assert answer["reply"] == "Done"
    assert (answer["proposal"], answer["outcome"]) == (None, None)
    assert "First post" in model.conversations[1][-1].content
    sent = {request.headers["Authorization"] for request in blog.requests}
    assert sent == {website.headers["Authorization"]}


@pytest.mark.parametrize(
    ("agent", "name", "arguments", "title", "text", "change"),
    [
        (
            "writer",
            "create_post",
            NEW_POST,
            "About RAG",
            "RAG **helps**.",
            ("POST", "me/posts"),
        ),
        (
            "manager",
            "add_comment",
            {"slug": "first-post", "body": "Nice"},
            "First post",
            "Nice",
            ("POST", "posts/first-post/comments"),
        ),
        (
            "manager",
            "delete_post",
            {"post_id": 1},
            "First post",
            "",
            ("DELETE", "me/posts/1"),
        ),
    ],
    ids=["create", "comment", "delete"],
)
async def test_changes_wait_for_approval(
    website, blog, model, agent, name, arguments, title, text, change
) -> None:
    """The person sees the whole change first. Approving twice makes it once."""
    model.agent = agent
    model.plan_call(name, arguments)
    answer = await website.say("Do it")
    proposal = answer["proposal"]
    assert (proposal["action"], proposal["post_title"]) == (name, title)
    assert proposal["text"] == text
    assert list_changes(blog) == []

    result = (await website.decide(answer)).json()
    assert result["outcome"]["is_successful"] is True
    assert list_changes(blog) == [change]
    assert (await website.decide(answer)).status_code == 409
    assert len(list_changes(blog)) == 1


@pytest.mark.parametrize("is_cancelled", [True, False], ids=["cancel", "write"])
async def test_cancelled_change_is_not_made(website, blog, model, is_cancelled) -> None:
    """Cancelling, or writing something else, drops the proposal."""
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")
    if is_cancelled:
        result = (await website.decide(answer, is_approved=False)).json()
        assert (result["reply"], result["outcome"]) == (chat.DECLINED_REPLY, None)
    else:
        await website.say("Wait", answer["session_id"])
    assert (await website.decide(answer)).status_code == 409
    assert list_changes(blog) == []


async def test_other_peoples_posts_cant_be_deleted(website, blog, model) -> None:
    """A post that isn't the person's own doesn't even get a button."""
    model.plan_call("delete_post", {"post_id": 2})
    answer = await website.say("Delete")
    assert answer["proposal"] is None
    assert "doesn't exist" in model.conversations[1][-1].content
    assert list_changes(blog) == []


async def test_conversations_are_private(website, blog, model) -> None:
    """Nobody can approve or continue someone else's conversation."""
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")
    blog.answers["/api/v1/me"] = httpx.Response(200, json={"id": 2})
    assert (await website.decide(answer)).status_code == 409
    await website.say("Hello", answer["session_id"])
    assert [message.text for message in model.conversations[-1]] == ["Hello"]
    blog.answers["/api/v1/me"] = httpx.Response(200, json={"id": 1})
    assert (await website.decide(answer)).status_code == 200


async def test_old_chats_are_forgotten(website, blog, model, monkeypatch) -> None:
    """A proposal can't be approved much later."""
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")
    monkeypatch.setattr(chat, "CONVERSATION_SECONDS", -1)
    assert (await website.decide(answer)).status_code == 409
    assert chat.conversations == {}


async def test_bad_tool_calls_are_explained(website, blog, model) -> None:
    """Broken values, unknown tools and long texts don't stop the agents."""
    long_post = {**POST, "content": "x" * 50_000}
    blog.answers["/api/v1/posts/first-post"] = httpx.Response(200, json=long_post)
    model.agent = "writer"
    model.plan_call("create_post", "{broken")
    model.plan_call("create_post", {"title": ["not a text"]})
    model.plan_call("update_post", {"post_id": 1})
    model.plan_call("get_post", {"slug": "first-post"})
    assert (await website.say("Go"))["reply"] == "Done"
    results = [
        message.text
        for message in model.conversations[-1]
        if isinstance(message, ToolMessage)
    ]
    invalid = "These values are not valid."
    assert results[:3] == [invalid, invalid, "There is no such tool."]
    assert len(results[3]) == tools.MAX_TOOL_TEXT_LENGTH
    assert list_changes(blog) == []


@pytest.mark.parametrize(
    ("agent", "allowed", "other"),
    [
        ("reader", set(), "delete_post"),
        ("writer", {"create_post"}, "delete_post"),
        ("manager", {"add_comment", "delete_post"}, "create_post"),
    ],
)
async def test_specialists_have_only_their_tools(
    website, blog, model, agent, allowed, other
) -> None:
    """An agent can't use another agent's tool, even if it tries."""
    model.agent = agent
    model.plan_call(other, {**NEW_POST, "post_id": 1})
    assert (await website.say("Go"))["proposal"] is None
    assert model.conversations[-1][-1].text == "There is no such tool."
    assert model.tool_names & CHANGES == allowed


async def test_agents_stop_after_some_steps(website, blog, model) -> None:
    """A confused model can't run up costs."""
    for _ in range(20):
        model.plan_call("list_my_posts", {})
    assert (await website.say("Go"))["reply"] == chat.UNFINISHED_REPLY
    assert len(model.conversations) + len(model.overviews) == team.MAX_AI_CALLS


async def test_reviewer_sends_post_back_once(website, blog, model) -> None:
    """The person sees only the improved post, and a strict reviewer can't loop."""
    model.agent = "writer"
    model.reviews = [team.Review(is_ready=False, problems="Explain RAG.")] * 2
    model.plan_call("create_post", NEW_POST)
    model.plan_call("create_post", {**NEW_POST, "content": "Better"})
    answer = await website.say("Write")
    assert answer["proposal"]["text"] == "Better"
    assert "Explain RAG." in model.conversations[-1][-1].text
    assert len(model.reviews) == 1
    assert "RAG **helps**." in model.overviews[-1]


async def test_supervisor_ends_after_change(website, blog, model) -> None:
    """After a change nobody adds a text, but a new message always gets an answer."""
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")
    model.agent = "nobody"
    result = (await website.decide(answer)).json()
    assert (result["reply"], result["outcome"]["is_successful"]) == ("", True)
    assert len(model.conversations) == 1
    assert (await website.say("Thanks", answer["session_id"]))["reply"] == "Done"


async def test_outages_are_reported(website, blog, model, monkeypatch) -> None:
    """The person learns whether a change was made, whichever part is down."""
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")
    model.is_broken = True
    message = {"text": "Hi", "session_id": answer["session_id"]}
    assert (await website.post("messages", message)).status_code == 503
    # The failed message changed nothing, so the proposal is still open.
    result = (await website.decide(answer)).json()
    assert (result["outcome"]["is_successful"], result["reply"]) == (True, "")

    model.is_broken = False
    model.plan_call("delete_post", {"post_id": 1})
    answer = await website.say("Delete")

    def fail(token: str) -> None:
        """Break the connection to the gateway."""
        raise ConnectionError

    monkeypatch.setattr(tools, "open_gateway", fail)
    outcome = (await website.decide(answer)).json()["outcome"]
    assert outcome == {"is_successful": False, "message": chat.UNKNOWN_RESULT_MESSAGE}


async def test_missing_key_is_explained(website, blog, monkeypatch) -> None:
    """Without an API key, the chat says what is missing."""
    monkeypatch.setattr(get_settings(), "openai_api_key", SecretStr(""))
    response = await website.post("messages", {"text": "Hi"})
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["error"]["message"]


async def test_wrong_input_is_refused(website, blog, model) -> None:
    """Empty, long and strange requests never reach the AI."""
    wrong_id = {"text": "Hi", "session_id": "../1"}
    for body in ({}, {"text": " "}, {"text": "x" * 4001}, wrong_id, ["text"]):
        assert (await website.post("messages", body)).status_code == 422
    assert model.overviews == []


def test_long_conversations_are_shortened() -> None:
    """The oldest messages go first, and a tool's result never loses its call."""
    call = AIMessage("", tool_calls=[{"name": "list_posts", "args": {}, "id": "a"}])
    result = ToolMessage(json.dumps([]), tool_call_id="a")
    turn = [HumanMessage("Hi"), call, result, AIMessage("Hello")]
    shortened = team.shorten_conversation(turn * 20)
    assert len(shortened) <= team.MAX_MESSAGES
    assert isinstance(shortened[0], HumanMessage)
