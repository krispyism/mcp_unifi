"""Port-level topology from a console's private (undocumented) UniFi Network API.

The documented Network API says which device a device or client hangs off, but not
which port. The private API the Network web app uses does, so this module reads it
through the same Site Manager connector. Ubiquiti does not document or version it, so
field names here are the API's own and may change with Network releases.
"""

from __future__ import annotations

from typing import Any

from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import READ_ONLY, HostId, network_path, path_id

_DEVICE_FIELDS = ("mac", "name", "model", "type", "ip", "state", "adopted")
_UPLINK_FIELDS = (
    "type",
    "uplink_mac",
    "uplink_device_name",
    "uplink_remote_port",
    "port_idx",
    "speed",
    "media",
)
_PORT_FIELDS = (
    "port_idx",
    "name",
    "up",
    "enable",
    "speed",
    "full_duplex",
    "media",
    "is_uplink",
    "poe_enable",
    "poe_power",
)
_LLDP_FIELDS = ("local_port_idx", "chassis_id", "port_id", "port_descr", "mgmt_ips")
_CLIENT_FIELDS = (
    "mac",
    "name",
    "hostname",
    "ip",
    "network",
    "is_wired",
    "sw_mac",
    "sw_port",
    "ap_mac",
    "essid",
    "radio",
    "channel",
    "signal",
)


def _pick(record: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: record[field] for field in fields if record.get(field) is not None}


def _device(raw: dict[str, Any]) -> dict[str, Any]:
    device = _pick(raw, _DEVICE_FIELDS)
    if raw.get("uplink"):
        device["uplink"] = _pick(raw["uplink"], _UPLINK_FIELDS)
    if raw.get("port_table"):
        device["ports"] = [_pick(port, _PORT_FIELDS) for port in raw["port_table"]]
    if raw.get("lldp_table"):
        device["lldp"] = [_pick(neighbor, _LLDP_FIELDS) for neighbor in raw["lldp_table"]]
    return device


async def _get(path: str) -> dict[str, Any]:
    """GET a private-API path, treating a {meta: {rc: "error"}} body as an error even on 200."""
    result = await get_client().get(path)
    meta = result.get("meta")
    if "error" not in result and isinstance(meta, dict) and meta.get("rc", "ok") != "ok":
        return {"error": f"Console API error: {meta.get('msg') or meta['rc']}"}
    return result


@mcp.tool(annotations=READ_ONLY)
async def network_get_topology(
    host_id: HostId,
    site: str = "default",
    include_clients: bool = True,
) -> dict[str, Any]:
    """Map a Network site port by port: which device and client is plugged into which port.

    Uses the console's private Network API, which Ubiquiti does not document, so fields
    may change between Network releases. Field names are the API's own.

    Returns {"site", "devices": [...], "clients": [...]}:
    - Each device: mac, name, model, type ("udm" gateway, "usw" switch, "uap" access
      point, ...), ip, adopted, and state (1 = connected, 0 = disconnected; other
      values are undocumented transitional states).
    - device.uplink: how it connects to its parent. uplink_mac / uplink_device_name
      identify the parent, uplink_remote_port is the parent's port number, port_idx is
      this device's own port, plus speed (Mbps) and media. type "wire" is cabled,
      "wireless" is a mesh link. On the gateway the uplink is its WAN, so the parent is
      the upstream modem or router and has no name or port.
    - device.ports: port_idx, name, up, enable, speed (Mbps), full_duplex, media,
      is_uplink, poe_enable, poe_power (watts, as a string).
    - device.lldp: LLDP neighbors seen on each local_port_idx, with chassis_id,
      port_id, port_descr, and mgmt_ips. This also reveals non-UniFi neighbors.
    - Each client: mac, name, hostname, ip, network, is_wired; wired clients have
      sw_mac + sw_port (the switch and port), wireless clients have ap_mac, essid,
      radio, channel, signal (dBm). Several wired clients on one port usually means an
      unmanaged switch or hub behind that port.

    Args:
        site: The site's short name: internalReference from network_get_sites, or
            meta.name from get_sites. Almost always "default".
        include_clients: Set False to skip clients on large sites and return only the
            device-to-device topology.
    """
    base = network_path(host_id, f"/api/s/{path_id(site)}")

    devices = await _get(f"{base}/stat/device")
    if "error" in devices:
        if "NoSiteContext" in devices["error"]:
            devices["hint"] = (
                f"This console has no Network site named {site!r}. Use internalReference "
                "from network_get_sites."
            )
        return devices

    result: dict[str, Any] = {
        "site": site,
        "devices": [_device(raw) for raw in devices.get("data") or []],
    }
    if not include_clients:
        return result

    stations = await _get(f"{base}/stat/sta")
    if "error" in stations:
        return {**stations, **result}
    result["clients"] = [_pick(raw, _CLIENT_FIELDS) for raw in stations.get("data") or []]
    return result
