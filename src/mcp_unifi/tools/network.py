"""Tools for a console's UniFi Network application, via the documented Network API.

Requests go through the Site Manager connector, which forwards them to the console.
The connector allows 100 requests per minute per console.
"""

from __future__ import annotations

from typing import Any

from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import (
    READ_ONLY,
    FetchAll,
    Filter,
    HostId,
    Limit,
    NetworkSiteId,
    Offset,
    network_path,
    path_id,
)


async def _list(
    host_id: str, path: str, filter: str | None, offset: int, limit: int | None, fetch_all: bool
) -> dict[str, Any]:
    return await get_client().paginate_offset(
        network_path(host_id, f"/integration{path}"),
        params={"filter": filter} if filter else None,
        offset=offset,
        limit=limit,
        fetch_all=fetch_all,
    )


@mcp.tool(annotations=READ_ONLY)
async def network_get_sites(
    host_id: HostId,
    filter: Filter = None,
    offset: Offset = 0,
    limit: Limit = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List the Network sites on one console, with the site UUID the other network_* tools need.

    Each site has id (the UUID to pass as site_id), internalReference (the short name,
    e.g. "default", that network_get_topology takes as site and that get_sites shows as
    meta.name), and name.

    Filterable properties: id (eq, ne, in, notIn), internalReference and name (eq, ne,
    in, notIn).

    Returns {"data": [...], "totalCount": n} plus next_offset when more pages remain.
    """
    return await _list(host_id, "/v1/sites", filter, offset, limit, fetch_all)


@mcp.tool(annotations=READ_ONLY)
async def network_get_devices(
    host_id: HostId,
    site_id: NetworkSiteId,
    filter: Filter = None,
    offset: Offset = 0,
    limit: Limit = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List the adopted devices (gateways, switches, APs, ...) on one Network site.

    Each device has id (pass as device_id), name, model, macAddress, ipAddress, state,
    firmwareVersion, firmwareUpdatable, supported, features (e.g. "switching",
    "accessPoint"), and interfaces (e.g. "ports", "radios"). state is one of ONLINE,
    OFFLINE, PENDING_ADOPTION, UPDATING, GETTING_READY, ADOPTING, DELETING,
    CONNECTION_INTERRUPTED, ISOLATED, U5G_INCORRECT_TOPOLOGY.

    Filterable properties: id, macAddress, ipAddress, model, state (eq, ne, in, notIn);
    name (also like); firmwareVersion (also isNull, isNotNull, gt, ge, lt, le, like);
    supported, firmwareUpdatable (eq, ne); features, interfaces (isEmpty, contains,
    containsAny, containsAll, containsExactly).

    Returns {"data": [...], "totalCount": n} plus next_offset when more pages remain.
    """
    return await _list(
        host_id, f"/v1/sites/{path_id(site_id)}/devices", filter, offset, limit, fetch_all
    )


@mcp.tool(annotations=READ_ONLY)
async def network_get_device(
    host_id: HostId,
    site_id: NetworkSiteId,
    device_id: str,
) -> dict[str, Any]:
    """Get one device's ports, radios, LAGs, and parent device.

    Returns id, name, model, macAddress, ipAddress, state, firmwareVersion, adoptedAt,
    and:
    - interfaces.ports: idx, state (UP, DOWN, UNKNOWN), speedMbps, maxSpeedMbps,
      connector (RJ45, SFP, SFPPLUS, SFP28, QSFP28), and poe (enabled, standard,
      type, state: UP, DOWN, LIMITED, UNKNOWN).
    - interfaces.radios: frequencyGHz, channel, channelWidthMHz, wlanStandard,
      txPowerMode.
    - features.switching.lags: LAG id and member portIdxs.
    - uplink.deviceId: the parent device this one connects to (absent on the
      gateway). This API does not say which port the link uses; network_get_topology
      does.

    Args:
        device_id: Device UUID from network_get_devices.
    """
    path = f"/integration/v1/sites/{path_id(site_id)}/devices/{path_id(device_id)}"
    return await get_client().get(network_path(host_id, path))


@mcp.tool(annotations=READ_ONLY)
async def network_get_device_statistics(
    host_id: HostId,
    site_id: NetworkSiteId,
    device_id: str,
) -> dict[str, Any]:
    """Get one device's latest real-time statistics.

    Returns uptimeSec, cpuUtilizationPct, memoryUtilizationPct, loadAverage1Min /
    5Min / 15Min, lastHeartbeatAt, nextHeartbeatAt, uplink.txRateBps / rxRateBps, and
    per-radio txRetriesPct for access points.

    Args:
        device_id: Device UUID from network_get_devices.
    """
    path = (
        f"/integration/v1/sites/{path_id(site_id)}/devices/{path_id(device_id)}/statistics/latest"
    )
    return await get_client().get(network_path(host_id, path))


@mcp.tool(annotations=READ_ONLY)
async def network_get_clients(
    host_id: HostId,
    site_id: NetworkSiteId,
    filter: Filter = None,
    offset: Offset = 0,
    limit: Limit = None,
    fetch_all: FetchAll = False,
) -> dict[str, Any]:
    """List the clients connected to one Network site.

    Each client has id, type (WIRED, WIRELESS, VPN, TELEPORT), name, ipAddress,
    connectedAt, access, and for WIRED and WIRELESS clients macAddress and
    uplinkDeviceId (the device the client connects through; match it to
    network_get_devices ids). For the switch port a wired client is on, use
    network_get_topology.

    Filterable properties: id, type, access.type (eq, ne, in, notIn); macAddress,
    ipAddress (also isNull, isNotNull); connectedAt (isNull, isNotNull, eq, ne, gt, ge,
    lt, le); access.authorized (isNull, isNotNull, eq, ne).

    Returns {"data": [...], "totalCount": n} plus next_offset when more pages remain.
    """
    return await _list(
        host_id, f"/v1/sites/{path_id(site_id)}/clients", filter, offset, limit, fetch_all
    )
