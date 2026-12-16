"""Tools for SD-WAN and site-to-site VPN configurations."""

from __future__ import annotations

from typing import Any

from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import READ_ONLY, path_id


@mcp.tool(annotations=READ_ONLY)
async def get_sdwan_configs() -> dict[str, Any]:
    """List SD-WAN configurations: id, name, and type.

    type is "sdwan-hbsp" (SD-WAN hub and spoke) or "s2s-vpn" (site-to-site VPN mesh).
    Use get_sdwan_config for the full definition and get_sdwan_config_status for
    deployment progress. This endpoint is not paginated.
    """
    return await get_client().get("/v1/sd-wan-configs")


@mcp.tool(annotations=READ_ONLY)
async def get_sdwan_config(config_id: str) -> dict[str, Any]:
    """Get one SD-WAN configuration by ID: its settings, hubs, and spokes.

    Returns id, name, type, variant ("distributed", "failover", "single"), settings
    (spokeToHubRouting, spokeToHubTunnelsMode, spokesIsolate, ...), and hubs / spokes,
    each with hostId, siteId, networkIds, routes, primaryWan, and wanFailover.

    Args:
        config_id: Configuration ID (a UUID) from get_sdwan_configs.
    """
    return await get_client().get(f"/v1/sd-wan-configs/{path_id(config_id)}")


@mcp.tool(annotations=READ_ONLY)
async def get_sdwan_config_status(config_id: str) -> dict[str, Any]:
    """Get the deployment status of one SD-WAN configuration: progress, errors, and hubs.

    Deployment is asynchronous, so this is where per-hub and per-spoke success or failure
    shows up. Returns generateStatus ("OK", "GENERATING", "GENERATE_FAILED"),
    lastGeneratedAt, errors, warnings, and hubs / spokes, each with name, applyStatus ("ok",
    "creating", "updating", "removing", "createFailed", "updateFailed", "removeFailed"),
    primary/secondary WAN status (ip, latency, internetIssues), per-network and per-route
    errors and warnings, and (for spokes) the tunnels to each hub.

    Args:
        config_id: Configuration ID (a UUID) from get_sdwan_configs.
    """
    return await get_client().get(f"/v1/sd-wan-configs/{path_id(config_id)}/status")
