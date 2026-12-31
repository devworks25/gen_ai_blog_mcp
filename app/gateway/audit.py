"""Logs which tool or resource was used."""

import logging
import time
from typing import Any

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

logger = logging.getLogger(__name__)


async def run_and_log(
    label: str, context: MiddlewareContext, call_next: CallNext
) -> Any:
    """Run a request and log its result and duration.

    Args:
        label: What is being used, for the log.
        context: The request.
        call_next: Runs the rest of the gateway.

    Returns:
        The unchanged result.
    """
    start_time = time.perf_counter()
    outcome = "failed"
    try:
        result = await call_next(context)
        outcome = "succeeded"
        return result
    finally:
        milliseconds = (time.perf_counter() - start_time) * 1000
        logger.info("%s %s in %.0f ms", label, outcome, milliseconds)


class AuditMiddleware(Middleware):
    """Writes one log entry for every tool call and resource read.

    FastMCP finds these methods by their names. The values that a tool receives
    are not logged, because they can be private.
    """

    async def on_call_tool(
        self, context: MiddlewareContext, call_next: CallNext
    ) -> Any:
        """Log one tool call.

        Args:
            context: The tool call.
            call_next: Runs the tool.

        Returns:
            The tool's result.
        """
        return await run_and_log(f"Tool {context.message.name}", context, call_next)

    async def on_read_resource(
        self, context: MiddlewareContext, call_next: CallNext
    ) -> Any:
        """Log one resource read.

        Args:
            context: The request for the resource.
            call_next: Reads the resource.

        Returns:
            The resource.
        """
        return await run_and_log(f"Resource {context.message.uri}", context, call_next)
