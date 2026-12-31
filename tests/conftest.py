"""Shared test setup."""

from collections.abc import AsyncIterator

import pytest
from fastmcp import Client

from app.gateway.app import create_gateway


@pytest.fixture
async def client() -> AsyncIterator[Client]:
    """Connect to a new gateway the way Claude Desktop does.

    Yields:
        The connected client.
    """
    async with Client(create_gateway(has_sign_in=True)) as test_client:
        yield test_client
