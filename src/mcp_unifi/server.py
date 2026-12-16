"""FastMCP server for the UniFi Site Manager API and, through its connector, UniFi Network."""

from __future__ import annotations

import os

from fastmcp import FastMCP

from mcp_unifi import __version__
from mcp_unifi.client import API_KEY_ENV, MAX_PAGES, UniFiClient

mcp = FastMCP(
    "UniFi",
    version=__version__,
    instructions=(
        "You are connected to the UniFi Site Manager API (api.ui.com), a cloud view of every "
        "UniFi console (host), Network site, and device on the account.\n\n"
        "HOW THE PIECES FIT:\n"
        "- A host is a UniFi OS console (e.g. a UDM Pro). Host IDs look like '<hex>:<digits>'.\n"
        "- A site is a UniFi Network site on a host. get_sites returns both siteId and hostId.\n"
        "- get_devices groups devices under the host that manages them.\n"
        "- For ISP metrics on specific sites, get the hostId/siteId pairs from get_sites first.\n"
        "- network_* tools read one console's UniFi Network app through the connector. They "
        "take host_id, and a Network site UUID from network_get_sites (not get_sites' siteId).\n"
        "- For which port a device or client is plugged into, use network_get_topology.\n"
        "- If a call returns 401 or 403, run get_api_key_info to see what the key can reach.\n\n"
        "GUIDELINES:\n"
        "- Every tool here is read-only; nothing changes UniFi configuration.\n"
        "- List tools return one page by default. When a result includes next_token or "
        "next_offset, more results exist: say so, and pass it back (or fetch_all=True, capped "
        f"at {MAX_PAGES} pages) to get more.\n"
        "- When summarizing a list, state how many items it covers and whether it is complete.\n"
    ),
)

_client: UniFiClient | None = None


def get_client() -> UniFiClient:
    """Return the shared client, creating it from UNIFI_API_KEY on first use."""
    global _client
    if _client is None:
        api_key = os.environ.get(API_KEY_ENV)
        if not api_key:
            raise RuntimeError(
                f"{API_KEY_ENV} is not set. Create a Site Manager API key at unifi.ui.com "
                "(Settings > API Keys) and set it in the MCP server's environment."
            )
        _client = UniFiClient(api_key)
    return _client


# Tool modules register themselves on `mcp` when imported.
from mcp_unifi.tools import (  # noqa: E402, F401
    account,
    hosts,
    isp_metrics,
    network,
    network_topology,
    sdwan,
)
