"""The error whose message the AI assistant may see."""

from fastmcp.exceptions import FastMCPError


class GatewayError(FastMCPError):
    """An expected problem, such as a missing post or a sign-in that isn't finished."""


class RefusedError(GatewayError):
    """The blog API answered, but refused the request."""
