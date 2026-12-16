"""Tools for hosts (consoles), sites, and devices."""

from __future__ import annotations

from typing import Annotated, Any

from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import READ_ONLY, FetchAll, JsonCoerced, NextToken, PageSize, path_id


@mcp.tool(annotations=READ_ONLY)
async def get_hosts(
    page_size: PageSize = None,
    next_token: NextToken = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List the UniFi OS consoles (hosts) on the account: UDMs, Cloud Keys, UNVRs, etc.

    Each host has id (use it as host_id elsewhere), hardwareId, type (e.g. "ucore"),
    ipAddress, owner, isBlocked, registrationTime, lastConnectionStateChange,
    latestBackupTime, and userData / reportedState blocks whose structure varies by
    UniFi OS version. For one host's record, use get_host.

    Returns {"data": [...]} plus next_token when more pages remain.
    """
    return await get_client().paginate(
        "/v1/hosts", page_size=page_size, next_token=next_token, fetch_all=fetch_all
    )


@mcp.tool(annotations=READ_ONLY)
async def get_host(host_id: str) -> dict[str, Any]:
    """Get one host (console) by ID, including its reportedState and userData details.

    Args:
        host_id: Host ID from get_hosts, get_sites, or get_devices, e.g.
            "900A6F00301100000000074A6BA90000000007A3387E0000000063EC9853:123456789".
    """
    return await get_client().get(f"/v1/hosts/{path_id(host_id)}")


@mcp.tool(annotations=READ_ONLY)
async def get_sites(
    page_size: PageSize = None,
    next_token: NextToken = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List UniFi Network sites across all hosts, with health statistics.

    Each site has siteId, hostId, permission (e.g. "admin"), isOwner, meta (name, desc,
    timezone, gatewayMac) and statistics: counts (totalDevice, offlineDevice,
    offlineGatewayDevice, offlineWifiDevice, offlineWiredDevice, pendingUpdateDevice,
    wifiClient, wiredClient, guestClient, criticalNotification, ...), gateway (shortname,
    ipsMode, inspectionState), ispInfo (name, organization), internetIssues, and
    percentages (wanUptime). Field structure varies by UniFi Network version. Use this to
    spot offline devices, pending updates, or internet problems across all sites.

    Returns {"data": [...]} plus next_token when more pages remain.
    """
    return await get_client().paginate(
        "/v1/sites", page_size=page_size, next_token=next_token, fetch_all=fetch_all
    )


@mcp.tool(annotations=READ_ONLY)
async def get_devices(
    host_ids: Annotated[list[str] | None, JsonCoerced] = None,
    time: str | None = None,
    page_size: PageSize = None,
    next_token: NextToken = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List UniFi devices (gateways, switches, APs, cameras, ...) grouped by managing host.

    Each entry is {hostId, hostName, updatedAt, devices: [...]}; each device has id, mac,
    name, model, shortname, ip, productLine ("network", "protect", ...), status ("online",
    "offline", ...), version, firmwareStatus ("upToDate", ...), updateAvailable,
    isConsole, isManaged, startupTime, adoptionTime, and note. page_size counts host
    groups, not individual devices.

    Args:
        host_ids: Only return devices managed by these host IDs (from get_hosts).
        time: The API's "last processed timestamp" filter, in full RFC3339 format such as
            "2024-06-19T13:41:43Z". A bare date like "2024-06-19" is rejected with a 400.

    Returns {"data": [...]} plus next_token when more pages remain.
    """
    params: dict[str, Any] = {}
    if host_ids:
        params["hostIds[]"] = host_ids
    if time:
        params["time"] = time
    return await get_client().paginate(
        "/v1/devices",
        params=params,
        page_size=page_size,
        next_token=next_token,
        fetch_all=fetch_all,
    )
