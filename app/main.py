"""Starts the gateway."""

import sys

import uvicorn

from app.core.config import get_settings
from app.core.logging import set_up_logging
from app.gateway.app import create_gateway


def main() -> None:
    """Start the gateway at a web address, or with --stdio for Claude Desktop."""
    set_up_logging()
    if "--stdio" in sys.argv:
        # Only the person who started the AI app can reach the gateway this way.
        gateway = create_gateway(has_sign_in=True)
        gateway.run(transport="stdio", show_banner=False)
    else:
        # Loaded only here, because the agents' packages would slow down Claude Desktop.
        from app.gateway.web import create_web_app

        settings = get_settings()
        uvicorn.run(create_web_app(), host=settings.listen_host, port=settings.mcp_port)


if __name__ == "__main__":
    main()
