"""API key introspection tool."""

from __future__ import annotations

from typing import Any

from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import READ_ONLY


@mcp.tool(annotations=READ_ONLY)
async def get_api_key_info() -> dict[str, Any]:
    """Describe the configured API key: its type, owner, scopes, and what it can reach.

    Returns data.key (id, expiresAt, and type: "SITE_MANAGER", "ORG", "MOBILITY", or
    "ISP"), data.principal (orgId, userId), data.grants (scope, appScope, how many hosts
    and subscriber groups the key covers), data.keyGrants, and data.reach (each API
    surface - site-manager, connector, ... - with allowed, writes, and a reason).
    Call this first when another tool returns 401/403, or to check whether the key is
    scoped to the consoles you expect.
    """
    return await get_client().get("/v1/whoami")
