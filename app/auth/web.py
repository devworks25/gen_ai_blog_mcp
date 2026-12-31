"""Checks the tokens that programs send to the gateway's web address."""

from dataclasses import dataclass

from fastmcp.server.auth.providers.jwt import JWTVerifier
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.clients import blog_api
from app.core.config import get_settings
from app.core.errors import GatewayError, RefusedError


@dataclass(frozen=True)
class Person:
    """A blog user who is signed in on the website."""

    account_id: int
    access_token: str


def create_token_check() -> JWTVerifier:
    """Accept only tokens that Okta issued for the blog and that haven't expired.

    The blog API checks each token again and decides what the person may do.

    Returns:
        The check, which refuses requests without a valid token.
    """
    settings = get_settings()
    return JWTVerifier(
        jwks_uri=f"{settings.okta_issuer}/v1/keys",
        issuer=settings.okta_issuer,
        audience=settings.okta_audience,
        algorithm="RS256",
    )


async def find_person(request: Request) -> Person | None:
    """Find out who uses the chat. The blog API checks the token.

    Args:
        request: The request from the website.

    Returns:
        The blog user, or None for a visitor who isn't signed in.

    Raises:
        HTTPException: If the token isn't valid, or the blog can't be reached.
    """
    if "Authorization" not in request.headers:
        return None
    scheme, _, access_token = request.headers["Authorization"].partition(" ")
    if scheme.lower() != "bearer" or not access_token:
        raise HTTPException(401, "Sign in first.")
    try:
        account = await blog_api.fetch_account(access_token)
    except RefusedError as error:
        raise HTTPException(401, str(error)) from error
    except GatewayError as error:
        raise HTTPException(503, str(error)) from error
    return Person(account["id"], access_token)
