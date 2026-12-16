"""Tests for the network_* tools (Network API through the Site Manager connector)."""

from __future__ import annotations

import httpx
import pytest
from fastmcp.exceptions import ValidationError

from mcp_unifi.server import mcp
from mcp_unifi.tools.network import (
    network_get_clients,
    network_get_device,
    network_get_device_statistics,
    network_get_devices,
    network_get_sites,
)
from mcp_unifi.tools.network_topology import network_get_topology

HOST_ID = "AABBCCDDEEFF0000000000000000000000000000000000000000000000000000:123456789"
SITE_ID = "11111111-2222-3333-4444-555555555555"
DEVICE_ID = "66666666-7777-8888-9999-000000000000"
NETWORK = f"/v1/connector/consoles/{HOST_ID}/proxy/network"
INTEGRATION = f"{NETWORK}/integration/v1"
PRIVATE = f"{NETWORK}/api/s/default"


def page(data, total=None):
    return httpx.Response(
        200, json={"offset": 0, "limit": 25, "count": len(data), "totalCount": total, "data": data}
    )


class TestDocumentedNetworkApi:
    async def test_get_sites_calls_connector_integration_path(self, mock_api):
        route = mock_api.get(f"{INTEGRATION}/sites").mock(
            return_value=page([{"id": SITE_ID, "internalReference": "default"}], total=1)
        )
        result = await network_get_sites(HOST_ID)
        assert result == {
            "data": [{"id": SITE_ID, "internalReference": "default"}],
            "totalCount": 1,
        }
        assert route.calls.last.request.url.raw_path.startswith(f"{INTEGRATION}/sites".encode())

    async def test_get_devices_sends_filter_offset_and_limit(self, mock_api):
        route = mock_api.get(f"{INTEGRATION}/sites/{SITE_ID}/devices").mock(
            return_value=page([{"id": DEVICE_ID}], total=10)
        )
        result = await network_get_devices(
            HOST_ID, SITE_ID, filter="state.eq('ONLINE')", offset=3, limit=1
        )
        assert result["next_offset"] == 4
        params = route.calls.last.request.url.params
        assert params["filter"] == "state.eq('ONLINE')"
        assert (params["offset"], params["limit"]) == ("3", "1")

    async def test_get_devices_without_filter_sends_no_filter(self, mock_api):
        route = mock_api.get(f"{INTEGRATION}/sites/{SITE_ID}/devices").mock(
            return_value=page([], total=0)
        )
        await network_get_devices(HOST_ID, SITE_ID)
        assert "filter" not in route.calls.last.request.url.params

    async def test_get_device_returns_body_unchanged(self, mock_api):
        mock_api.get(f"{INTEGRATION}/sites/{SITE_ID}/devices/{DEVICE_ID}").mock(
            return_value=httpx.Response(200, json={"id": DEVICE_ID, "uplink": {"deviceId": "p"}})
        )
        assert (await network_get_device(HOST_ID, SITE_ID, DEVICE_ID))["uplink"] == {
            "deviceId": "p"
        }

    async def test_get_device_statistics_returns_body_unchanged(self, mock_api):
        mock_api.get(f"{INTEGRATION}/sites/{SITE_ID}/devices/{DEVICE_ID}/statistics/latest").mock(
            return_value=httpx.Response(200, json={"uptimeSec": 5})
        )
        assert (await network_get_device_statistics(HOST_ID, SITE_ID, DEVICE_ID)) == {
            "uptimeSec": 5
        }

    async def test_get_clients_fetch_all_combines_pages(self, mock_api):
        mock_api.get(f"{INTEGRATION}/sites/{SITE_ID}/clients").mock(
            side_effect=[page([{"id": "a"}], total=2), page([{"id": "b"}], total=2)]
        )
        result = await network_get_clients(HOST_ID, SITE_ID, fetch_all=True)
        assert result == {"data": [{"id": "a"}, {"id": "b"}], "totalCount": 2}

    async def test_slash_in_site_id_is_encoded(self, mock_api):
        route = mock_api.get(f"{INTEGRATION}/sites/a%2Fb/clients").mock(
            return_value=page([], total=0)
        )
        await network_get_clients(HOST_ID, "a/b")
        assert route.calls.last.request.url.raw_path.startswith(
            f"{INTEGRATION}/sites/a%2Fb/clients".encode()
        )

    async def test_limit_over_api_maximum_is_rejected(self, mock_api):
        with pytest.raises(ValidationError):
            await mcp.call_tool(
                "network_get_devices", {"host_id": HOST_ID, "site_id": SITE_ID, "limit": 201}
            )


SWITCH = {
    "mac": "aa:aa:aa:00:00:01",
    "name": "USW Pro 24 PoE",
    "model": "US24PRO",
    "type": "usw",
    "ip": "192.0.2.10",
    "state": 1,
    "adopted": True,
    "system-stats": {"cpu": "3"},
    "uplink": {
        "type": "wire",
        "uplink_mac": "aa:aa:aa:00:00:02",
        "uplink_device_name": "Gateway",
        "uplink_remote_port": 1,
        "port_idx": 1,
        "speed": 1000,
        "media": "GE",
        "rx_bytes": 123,
    },
    "port_table": [
        {
            "port_idx": 23,
            "name": "Port 23",
            "up": True,
            "speed": 1000,
            "poe_power": "4.80",
            "rx_bytes": 99,
            "media": None,
        },
    ],
    "lldp_table": [
        {
            "local_port_idx": 23,
            "chassis_id": "aa:aa:aa:00:00:03",
            "port_id": "local Port 23",
            "is_wired": True,
        },
    ],
}
AP = {"mac": "aa:aa:aa:00:00:03", "name": "U6+", "type": "uap", "state": 1}


class TestTopology:
    async def test_trims_devices_and_clients_to_topology_fields(self, mock_api):
        mock_api.get(f"{PRIVATE}/stat/device").mock(
            return_value=httpx.Response(200, json={"meta": {"rc": "ok"}, "data": [SWITCH, AP]})
        )
        mock_api.get(f"{PRIVATE}/stat/sta").mock(
            return_value=httpx.Response(
                200,
                json={
                    "meta": {"rc": "ok"},
                    "data": [
                        {
                            "mac": "00:30",
                            "name": "plc",
                            "is_wired": True,
                            "sw_mac": SWITCH["mac"],
                            "sw_port": 4,
                            "tx_bytes": 1,
                            "ap_mac": None,
                        },
                    ],
                },
            )
        )
        result = await network_get_topology(HOST_ID)
        switch, ap = result["devices"]
        assert result["site"] == "default"
        assert switch["uplink"] == {
            "type": "wire",
            "uplink_mac": "aa:aa:aa:00:00:02",
            "uplink_device_name": "Gateway",
            "uplink_remote_port": 1,
            "port_idx": 1,
            "speed": 1000,
            "media": "GE",
        }
        assert switch["ports"] == [
            {"port_idx": 23, "name": "Port 23", "up": True, "speed": 1000, "poe_power": "4.80"}
        ]
        assert switch["lldp"] == [
            {"local_port_idx": 23, "chassis_id": "aa:aa:aa:00:00:03", "port_id": "local Port 23"}
        ]
        assert "system-stats" not in switch
        assert ap == {"mac": "aa:aa:aa:00:00:03", "name": "U6+", "type": "uap", "state": 1}
        assert result["clients"] == [
            {
                "mac": "00:30",
                "name": "plc",
                "is_wired": True,
                "sw_mac": SWITCH["mac"],
                "sw_port": 4,
            }
        ]

    async def test_include_clients_false_skips_client_request(self, mock_api):
        mock_api.get(f"{PRIVATE}/stat/device").mock(
            return_value=httpx.Response(200, json={"data": [AP]})
        )
        sta = mock_api.get(f"{PRIVATE}/stat/sta")
        result = await network_get_topology(HOST_ID, include_clients=False)
        assert "clients" not in result
        assert not sta.called

    async def test_unknown_site_gets_site_hint_not_key_hint(self, mock_api):
        mock_api.get(f"{NETWORK}/api/s/nope/stat/device").mock(
            return_value=httpx.Response(
                401, json={"meta": {"rc": "error", "msg": "api.err.NoSiteContext"}, "data": []}
            )
        )
        result = await network_get_topology(HOST_ID, site="nope")
        assert result["error"] == "HTTP 401: api.err.NoSiteContext"
        assert "no Network site named 'nope'" in result["hint"]

    async def test_meta_error_on_http_200_is_reported_as_error(self, mock_api):
        mock_api.get(f"{PRIVATE}/stat/device").mock(
            return_value=httpx.Response(
                200, json={"meta": {"rc": "error", "msg": "api.err.Invalid"}, "data": []}
            )
        )
        result = await network_get_topology(HOST_ID)
        assert result == {"error": "Console API error: api.err.Invalid"}

    async def test_client_request_failure_still_returns_devices(self, mock_api):
        mock_api.get(f"{PRIVATE}/stat/device").mock(
            return_value=httpx.Response(200, json={"data": [AP]})
        )
        mock_api.get(f"{PRIVATE}/stat/sta").mock(
            return_value=httpx.Response(404, json={"message": "gone"})
        )
        result = await network_get_topology(HOST_ID)
        assert result["status_code"] == 404
        assert result["devices"] == [AP]
