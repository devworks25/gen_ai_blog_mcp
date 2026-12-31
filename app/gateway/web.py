"""Puts the gateway's web addresses together."""

from fastmcp.utilities.lifespan import combine_lifespans
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.routing import Mount

from app.agents.routes import AGENT_ROUTES, show_error
from app.auth.web import create_token_check
from app.core.config import get_settings
from app.gateway.app import create_gateway


def create_web_app() -> Starlette:
    """Build the web app with one address for everyone and one for signed-in people.

    /mcp offers only reading. /me/mcp offers all tools, but every request needs the
    access token of the person it is for. /agents answers the website's chat window.

    Returns:
        The app. Without the Okta settings, it has only the first address.
    """
    settings = get_settings()
    # Stops websites in the browser from reaching the gateway.
    protection = {
        "host_origin_protection": True,
        "allowed_hosts": settings.allowed_hosts,
    }
    public_app = create_gateway(has_sign_in=False).http_app(path="/mcp", **protection)
    if not settings.okta_issuer:
        return public_app

    # stateless_http keeps nothing between requests, so people can't share anything.
    personal_app = create_gateway(has_sign_in=True).http_app(
        path="/mcp", auth=create_token_check(), stateless_http=True, **protection
    )
    return Starlette(
        routes=[
            *AGENT_ROUTES,
            Mount("/me", personal_app),
            Mount("/", public_app),
        ],
        exception_handlers={HTTPException: show_error},
        lifespan=combine_lifespans(public_app.lifespan, personal_app.lifespan),
    )
