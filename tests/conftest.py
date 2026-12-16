"""Shared fixtures for mcp_unifi tests."""

from __future__ import annotations

import pytest
import respx

import mcp_unifi.client as client_mod
import mcp_unifi.server as server_mod
from mcp_unifi.client import BASE_URL


@pytest.fixture(autouse=True)
def _api_key(monkeypatch):
    """Provide an API key and a fresh client singleton for every test."""
    monkeypatch.setenv("UNIFI_API_KEY", "test-key")
    monkeypatch.setattr(server_mod, "_client", None)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Skip real retry waits; record how long each retry would have slept."""
    recorded: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        recorded.append(seconds)

    monkeypatch.setattr(client_mod, "_sleep", fake_sleep)
    return recorded


@pytest.fixture
def mock_api():
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        yield router
