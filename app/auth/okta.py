"""Signs a person in with Okta.

The gateway runs only for the person whose AI app started it, so it keeps one
access token. The token stays in memory and is never written to a file or the log.
"""

import asyncio
import base64
import hashlib
import logging
import secrets
import time
from urllib.parse import parse_qs, urlencode

import httpx

from app.core.config import get_settings
from app.core.errors import GatewayError

logger = logging.getLogger(__name__)

# The same scopes as the blog's user login. The blog refuses the token otherwise.
SCOPES = "openid profile email"
SIGN_IN_SECONDS = 300
# Renew the token a little early, so it can't expire during a call.
EXPIRY_MARGIN_SECONDS = 60

SIGNED_IN_MESSAGE = "You are signed in. Go back to your AI app and ask again."


class OktaSession:
    """Signs one person in and holds their access token."""

    def __init__(self) -> None:
        """Start without a signed-in person."""
        self.access_token = ""
        self.expires_at = 0.0
        # These belong to the sign-in that is going on, if there is one.
        self.sign_in_url = ""
        self.state = ""
        self.code_verifier = ""
        self.callback_server: asyncio.Server | None = None

    async def get_access_token(self) -> str:
        """Return a valid access token, or ask the person to sign in.

        Returns:
            The access token for the blog API.

        Raises:
            GatewayError: If nobody is signed in. The message has the sign-in link.
        """
        if self.is_signed_in():
            return self.access_token
        if self.callback_server is None:
            await self.start_sign_in()
        raise GatewayError(
            "The person has to sign in first. Show them this complete link, and try "
            f"again when they have signed in: {self.sign_in_url}",
            log_level=logging.WARNING,
        )

    def is_signed_in(self) -> bool:
        """Tell whether there is a token that is still valid for a while."""
        return time.time() < self.expires_at - EXPIRY_MARGIN_SECONDS

    async def start_sign_in(self) -> None:
        """Create a sign-in link and wait in the background for Okta's answer.

        Raises:
            GatewayError: If Okta isn't set up or another sign-in is still open.
        """
        settings = get_settings()
        if not settings.okta_client_secret.get_secret_value():
            raise GatewayError("Sign-in isn't set up yet. See docs/okta-setup.md.")

        # "state" proves that an answer belongs to this sign-in, and the code
        # verifier (PKCE) that the code is used by the program that asked for it.
        self.state = secrets.token_urlsafe(32)
        self.code_verifier = secrets.token_urlsafe(64)
        self.sign_in_url = build_sign_in_url(self.state, self.code_verifier)
        try:
            self.callback_server = await asyncio.start_server(
                self.handle_callback, settings.listen_host, settings.okta_callback_port
            )
        except OSError as error:
            raise GatewayError(
                "Another sign-in is still open. Finish it or wait 5 minutes."
            ) from error
        asyncio.get_running_loop().call_later(
            SIGN_IN_SECONDS, self.end_sign_in, self.callback_server
        )

    def end_sign_in(self, callback_server: asyncio.Server) -> None:
        """Stop waiting for Okta's answer.

        Args:
            callback_server: The server of the sign-in to end.
        """
        callback_server.close()
        # A newer sign-in may already have its own server.
        if self.callback_server is callback_server:
            self.callback_server = None

    async def handle_callback(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Receive the browser that Okta sends back, and finish the sign-in.

        Args:
            reader: The browser's request, such as "GET /auth/callback?code=1".
            writer: Where the answer for the person goes.
        """
        request_line = (await reader.readline()).decode(errors="replace")
        query = request_line.partition("?")[2].partition(" ")[0]
        parameters = parse_qs(query)
        # Requests without the right state don't come from this sign-in.
        if self.callback_server is None or parameters.get("state") != [self.state]:
            writer.close()
            return

        self.end_sign_in(self.callback_server)
        message = SIGNED_IN_MESSAGE
        try:
            await self.exchange_code(parameters.get("code", [""])[0])
        except GatewayError as error:
            message = str(error)
        writer.write(build_page(message))
        await writer.drain()
        writer.close()

    async def exchange_code(self, code: str) -> None:
        """Trade Okta's one-time code for an access token and keep it.

        Args:
            code: The code from the callback. Empty if Okta refused the person.

        Raises:
            GatewayError: If Okta refused the person or can't be reached.
        """
        if code == "":
            raise GatewayError("Okta refused the sign-in. You may have no access.")
        settings = get_settings()
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.okta_callback_url,
            "code_verifier": self.code_verifier,
        }
        client_secret = settings.okta_client_secret.get_secret_value()
        try:
            async with open_http_client() as client:
                response = await client.post(
                    f"{settings.okta_issuer}/v1/token",
                    data=form,
                    auth=(settings.okta_client_id, client_secret),
                )
            response.raise_for_status()
            answer = response.json()
            self.expires_at = time.time() + answer["expires_in"]
            self.access_token = answer["access_token"]
        except (httpx.HTTPError, ValueError, KeyError) as error:
            logger.error("The Okta sign-in failed: %s", type(error).__name__)
            raise GatewayError(
                "Okta didn't complete the sign-in. Ask your AI app for a new link."
            ) from error
        logger.info("Signed in with Okta")

    def forget_token(self) -> None:
        """Forget the token, so the next call starts a new sign-in."""
        self.access_token = ""
        self.expires_at = 0.0


okta_session = OktaSession()


def open_http_client() -> httpx.AsyncClient:
    """Open an HTTP client for Okta.

    Returns:
        A client with a short timeout.
    """
    return httpx.AsyncClient(timeout=10)


def build_page(message: str) -> bytes:
    """Build the simple page that the person sees after the sign-in.

    Args:
        message: One of our own texts.

    Returns:
        The complete HTTP answer.
    """
    header = "HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
    return f"{header}Connection: close\r\n\r\n{message}".encode()


def build_sign_in_url(state: str, code_verifier: str) -> str:
    """Build the Okta address where the person signs in.

    Args:
        state: Proves that Okta's answer belongs to this sign-in.
        code_verifier: The secret whose hash Okta gets now.

    Returns:
        The address to open in the browser.
    """
    settings = get_settings()
    verifier_hash = hashlib.sha256(code_verifier.encode()).digest()
    code_challenge = base64.urlsafe_b64encode(verifier_hash).decode().rstrip("=")
    parameters = {
        "client_id": settings.okta_client_id,
        "response_type": "code",
        "scope": SCOPES,
        "redirect_uri": settings.okta_callback_url,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{settings.okta_issuer}/v1/authorize?{urlencode(parameters)}"
