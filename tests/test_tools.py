"""Tests for the MCP tools."""

from __future__ import annotations

import json

import httpx
import pytest
from fastmcp.exceptions import ToolError, ValidationError

from mcp_unifi.server import mcp
from mcp_unifi.tools.account import get_api_key_info
from mcp_unifi.tools.hosts import get_devices, get_host, get_hosts, get_sites
from mcp_unifi.tools.isp_metrics import get_isp_metrics, get_site_isp_metrics
from mcp_unifi.tools.sdwan import get_sdwan_config, get_sdwan_config_status, get_sdwan_configs

HOST_ID = "900A6F00301100000000074A6BA90000000007A3387E0000000063EC9853:123456789"


def ok(data, **extra):
    return httpx.Response(200, json={"data": data, "httpStatusCode": 200, **extra})


class TestRegistration:
    async def test_all_tools_registered_read_only(self):
        tools = await mcp.list_tools()
        assert {t.name for t in tools} == {
            "get_api_key_info",
            "get_hosts",
            "get_host",
            "get_sites",
            "get_devices",
            "get_isp_metrics",
            "get_site_isp_metrics",
            "get_sdwan_configs",
            "get_sdwan_config",
            "get_sdwan_config_status",
            "network_get_sites",
            "network_get_devices",
            "network_get_device",
            "network_get_device_statistics",
            "network_get_clients",
            "network_get_topology",
        }
        assert all(t.annotations.read_only_hint for t in tools)


class TestAccount:
    async def test_get_api_key_info_returns_whoami(self, mock_api):
        mock_api.get("/v1/whoami").mock(return_value=ok({"key": {"type": "ORG"}}))
        result = await get_api_key_info()
        assert result["data"]["key"]["type"] == "ORG"


class TestHosts:
    async def test_get_hosts_passes_pagination(self, mock_api):
        route = mock_api.get("/v1/hosts").mock(return_value=ok([{"id": HOST_ID}], nextToken="n"))
        result = await get_hosts(page_size=10, next_token="t")
        assert result == {"data": [{"id": HOST_ID}], "next_token": "n"}
        assert route.calls.last.request.url.params["pageSize"] == "10"
        assert route.calls.last.request.url.params["nextToken"] == "t"

    async def test_get_host_keeps_colon_in_path(self, mock_api):
        route = mock_api.get(f"/v1/hosts/{HOST_ID}").mock(return_value=ok({"id": HOST_ID}))
        await get_host(HOST_ID)
        assert route.calls.last.request.url.raw_path == f"/v1/hosts/{HOST_ID}".encode()

    async def test_get_host_encodes_slash_in_id(self, mock_api):
        route = mock_api.get("/v1/hosts/a%2Fb").mock(return_value=ok({}))
        await get_host("a/b")
        assert route.calls.last.request.url.raw_path == b"/v1/hosts/a%2Fb"

    @pytest.mark.parametrize("bad_id", ["", ".", "..", " "])
    async def test_dot_segment_id_is_rejected(self, mock_api, bad_id):
        with pytest.raises(ToolError, match="not a valid ID"):
            await get_host(bad_id)
        assert not mock_api.calls

    async def test_get_sites_fetch_all_combines_pages(self, mock_api):
        mock_api.get("/v1/sites").mock(
            side_effect=[ok([{"siteId": "s1"}], nextToken="a"), ok([{"siteId": "s2"}])]
        )
        result = await get_sites(fetch_all=True)
        assert result == {"data": [{"siteId": "s1"}, {"siteId": "s2"}]}

    async def test_get_devices_sends_host_filter_and_time(self, mock_api):
        route = mock_api.get("/v1/devices").mock(return_value=ok([]))
        await get_devices(host_ids=["h1", "h2"], time="2024-06-19T13:41:43Z")
        params = route.calls.last.request.url.params
        assert params.get_list("hostIds[]") == ["h1", "h2"]
        assert params["time"] == "2024-06-19T13:41:43Z"

    async def test_get_devices_without_filters_sends_no_params(self, mock_api):
        route = mock_api.get("/v1/devices").mock(return_value=ok([]))
        await get_devices()
        assert not route.calls.last.request.url.params

    async def test_get_devices_accepts_host_ids_as_json_string(self, mock_api):
        route = mock_api.get("/v1/devices").mock(return_value=ok([]))
        await mcp.call_tool("get_devices", {"host_ids": json.dumps(["h1"])})
        assert route.calls.last.request.url.params.get_list("hostIds[]") == ["h1"]

    async def test_page_size_over_limit_is_rejected(self, mock_api):
        with pytest.raises(ValidationError):
            await mcp.call_tool("get_hosts", {"page_size": 501})


class TestIspMetrics:
    async def test_duration_sends_only_set_params(self, mock_api):
        route = mock_api.get("/v1/isp-metrics/1h").mock(return_value=ok([]))
        await get_isp_metrics(interval="1h", duration="7d")
        assert dict(route.calls.last.request.url.params) == {"duration": "7d"}

    async def test_timestamps_are_sent(self, mock_api):
        route = mock_api.get("/v1/isp-metrics/5m").mock(return_value=ok([]))
        await get_isp_metrics(
            interval="5m",
            begin_timestamp="2024-06-30T13:35:00Z",
            end_timestamp="2024-06-30T15:35:00Z",
        )
        assert dict(route.calls.last.request.url.params) == {
            "beginTimestamp": "2024-06-30T13:35:00Z",
            "endTimestamp": "2024-06-30T15:35:00Z",
        }

    async def test_duration_with_timestamps_is_rejected(self, mock_api):
        result = await get_isp_metrics(
            interval="5m", duration="24h", begin_timestamp="2024-06-30T13:35:00Z"
        )
        assert "not both" in result["error"]
        assert not mock_api.calls

    @pytest.mark.parametrize(("interval", "duration"), [("5m", "7d"), ("1h", "24h")])
    async def test_duration_interval_mismatch_is_rejected(self, mock_api, interval, duration):
        result = await get_isp_metrics(interval=interval, duration=duration)
        assert "requires interval" in result["error"]
        assert not mock_api.calls

    async def test_site_query_maps_keys_to_api_body(self, mock_api):
        route = mock_api.post("/v1/isp-metrics/5m/query").mock(return_value=ok({"metrics": []}))
        await get_site_isp_metrics(
            interval="5m",
            sites=[
                {"host_id": HOST_ID, "site_id": "s1", "begin_timestamp": "2024-06-30T13:35:00Z"},
                {"host_id": HOST_ID, "site_id": "s2"},
            ],
        )
        assert json.loads(route.calls.last.request.content) == {
            "sites": [
                {"hostId": HOST_ID, "siteId": "s1", "beginTimestamp": "2024-06-30T13:35:00Z"},
                {"hostId": HOST_ID, "siteId": "s2"},
            ]
        }

    async def test_site_query_missing_site_id_lists_expected_keys(self, mock_api):
        result = await get_site_isp_metrics(interval="1h", sites=[{"host_id": HOST_ID}])
        assert result["error"] == "sites[0]: missing ['site_id']."
        assert result["expected_keys"]["required"] == ["host_id", "site_id"]
        assert not mock_api.calls

    async def test_site_query_unknown_key_is_rejected(self, mock_api):
        result = await get_site_isp_metrics(
            interval="1h", sites=[{"host_id": "h", "site_id": "s", "hostId": "h"}]
        )
        assert result["error"] == "sites[0]: unknown ['hostId']."
        assert not mock_api.calls

    async def test_site_query_no_access_502_is_not_retried(self, mock_api):
        route = mock_api.post("/v1/isp-metrics/5m/query").mock(
            return_value=httpx.Response(502, json={"message": "bad gateway"})
        )
        result = await get_site_isp_metrics(
            interval="5m", sites=[{"host_id": "h", "site_id": "s"}]
        )
        assert route.call_count == 1
        assert result["error"] == "HTTP 502: bad gateway"
        assert "cannot access any of the requested sites" in result["hint"]

    async def test_site_query_empty_sites_is_rejected(self, mock_api):
        result = await get_site_isp_metrics(interval="1h", sites=[])
        assert "at least one" in result["error"]

    async def test_site_query_accepts_sites_as_json_string(self, mock_api):
        route = mock_api.post("/v1/isp-metrics/1h/query").mock(return_value=ok({"metrics": []}))
        await mcp.call_tool(
            "get_site_isp_metrics",
            {"interval": "1h", "sites": json.dumps([{"host_id": "h", "site_id": "s"}])},
        )
        assert json.loads(route.calls.last.request.content) == {
            "sites": [{"hostId": "h", "siteId": "s"}]
        }


class TestSdwan:
    async def test_get_sdwan_configs(self, mock_api):
        mock_api.get("/v1/sd-wan-configs").mock(return_value=ok([{"id": "c1"}]))
        assert (await get_sdwan_configs())["data"] == [{"id": "c1"}]

    async def test_get_sdwan_config(self, mock_api):
        mock_api.get("/v1/sd-wan-configs/c1").mock(return_value=ok({"id": "c1"}))
        assert (await get_sdwan_config("c1"))["data"]["id"] == "c1"

    async def test_get_sdwan_config_status(self, mock_api):
        mock_api.get("/v1/sd-wan-configs/c1/status").mock(
            return_value=ok({"generateStatus": "OK"})
        )
        assert (await get_sdwan_config_status("c1"))["data"]["generateStatus"] == "OK"
