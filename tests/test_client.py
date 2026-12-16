"""Tests for the Site Manager HTTP client."""

from __future__ import annotations

import httpx
import pytest

import mcp_unifi.client as client_mod
from mcp_unifi.client import API_KEY_ENV, MAX_ATTEMPTS, UniFiClient
from mcp_unifi.server import get_client


@pytest.fixture
async def client():
    c = UniFiClient("test-key")
    yield c
    await c._http.aclose()


class TestConfiguration:
    async def test_request_sends_api_key_header(self, client, mock_api):
        route = mock_api.get("/v1/hosts").mock(return_value=httpx.Response(200, json={}))
        await client.get("/v1/hosts")
        request = route.calls.last.request
        assert request.headers["X-API-Key"] == "test-key"
        assert request.headers["Accept"] == "application/json"

    def test_get_client_without_api_key_raises(self, monkeypatch):
        monkeypatch.delenv("UNIFI_API_KEY")
        with pytest.raises(RuntimeError, match="UNIFI_API_KEY"):
            get_client()

    def test_get_client_called_twice_returns_same_instance(self):
        assert get_client() is get_client()


class TestErrors:
    async def test_api_error_maps_message_code_and_trace_id(self, client, mock_api):
        mock_api.get("/v1/hosts/x").mock(
            return_value=httpx.Response(
                404,
                json={
                    "code": "NOT_FOUND",
                    "httpStatusCode": 404,
                    "message": "thing not found: x",
                    "traceId": "t1",
                },
            )
        )
        result = await client.get("/v1/hosts/x")
        assert result == {
            "status_code": 404,
            "error": "HTTP 404: thing not found: x",
            "code": "NOT_FOUND",
            "trace_id": "t1",
        }

    async def test_unauthorized_hint_names_x_api_key(self, client, mock_api):
        mock_api.get("/v1/hosts").mock(
            return_value=httpx.Response(401, json={"code": "unauthorized", "message": "no"})
        )
        result = await client.get("/v1/hosts")
        assert "X-API-Key" in result["hint"]
        assert "UNIFI_API_KEY" in result["hint"]

    async def test_bad_request_is_not_retried(self, client, mock_api):
        route = mock_api.get("/v1/devices").mock(
            return_value=httpx.Response(400, json={"message": "invalid time format"})
        )
        result = await client.get("/v1/devices")
        assert route.call_count == 1
        assert result["error"] == "HTTP 400: invalid time format"

    async def test_success_with_html_body_returns_structured_error(self, client, mock_api):
        mock_api.get("/v1/hosts").mock(return_value=httpx.Response(200, text="<html>oops"))
        result = await client.get("/v1/hosts")
        assert result == {
            "error": "Response was not valid JSON",
            "status_code": 200,
            "body": "<html>oops",
        }


class TestConsoleErrors:
    @pytest.mark.parametrize(
        "body",
        [
            {"meta": {"rc": "error", "msg": "api.err.LoginRequired"}, "data": []},
            {"statusCode": 401, "message": "Unauthorized", "requestId": "r1"},
        ],
    )
    async def test_console_401_gets_connector_hint_not_key_hint(self, client, mock_api, body):
        mock_api.get("/p").mock(return_value=httpx.Response(401, json=body))
        result = await client.get("/p")
        assert "connector access" in result["hint"]
        assert API_KEY_ENV not in result["hint"]

    async def test_private_api_error_message_comes_from_meta_msg(self, client, mock_api):
        mock_api.get("/p").mock(
            return_value=httpx.Response(
                401, json={"meta": {"rc": "error", "msg": "api.err.NoSiteContext"}, "data": []}
            )
        )
        assert (await client.get("/p"))["error"] == "HTTP 401: api.err.NoSiteContext"

    async def test_network_api_error_keeps_request_id(self, client, mock_api):
        mock_api.get("/n").mock(
            return_value=httpx.Response(
                404,
                json={
                    "statusCode": 404,
                    "code": "api.resource-not-found",
                    "message": "Requested resource does not exist",
                    "requestId": "r1",
                },
            )
        )
        result = await client.get("/n")
        assert result["error"] == "HTTP 404: Requested resource does not exist"
        assert result["code"] == "api.resource-not-found"
        assert result["request_id"] == "r1"

    async def test_connector_host_not_found_403_names_host_id(self, client, mock_api):
        mock_api.get("/c").mock(
            return_value=httpx.Response(403, json={"message": "forbidden: host not found"})
        )
        assert "host_id" in (await client.get("/c"))["hint"]

    async def test_plain_403_hint_does_not_mention_host_id(self, client, mock_api):
        mock_api.get("/c").mock(return_value=httpx.Response(403, json={"message": "forbidden"}))
        assert "host_id" not in (await client.get("/c"))["hint"]


class TestRetries:
    async def test_status_outside_retry_statuses_is_not_retried(self, client, mock_api):
        route = mock_api.post("/v1/q").mock(return_value=httpx.Response(502, json={}))
        result = await client.request("POST", "/v1/q", retry_statuses=frozenset({503}))
        assert route.call_count == 1
        assert result["status_code"] == 502
        assert "Retries exhausted" not in result["error"]

    async def test_non_transport_http_error_returns_error_dict(self, client, mock_api):
        mock_api.get("/v1/hosts").mock(side_effect=httpx.TooManyRedirects("loop"))
        assert await client.get("/v1/hosts") == {"error": "TooManyRedirects: loop"}

    async def test_rate_limit_then_success_waits_retry_after(self, client, mock_api, sleeps):
        mock_api.get("/v1/hosts").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}, json={"code": "rate_limit"}),
                httpx.Response(200, json={"data": []}),
            ]
        )
        result = await client.get("/v1/hosts")
        assert result == {"data": []}
        assert sleeps == [2.0]

    async def test_retry_after_above_cap_is_capped(self, client, mock_api, sleeps):
        mock_api.get("/v1/hosts").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "600"}),
                httpx.Response(200, json={}),
            ]
        )
        await client.get("/v1/hosts")
        assert sleeps == [client_mod.MAX_RETRY_AFTER_SECONDS]

    async def test_server_error_then_success_backs_off(self, client, mock_api, sleeps):
        mock_api.get("/v1/hosts").mock(
            side_effect=[httpx.Response(503), httpx.Response(200, json={"data": []})]
        )
        result = await client.get("/v1/hosts")
        assert result == {"data": []}
        assert len(sleeps) == 1 and sleeps[0] > 0

    async def test_persistent_gateway_error_reports_retries_exhausted(self, client, mock_api):
        route = mock_api.get("/v1/hosts").mock(
            return_value=httpx.Response(502, text="<html>Bad Gateway</html>")
        )
        result = await client.get("/v1/hosts")
        assert route.call_count == MAX_ATTEMPTS
        assert result["error"] == (
            f"Retries exhausted after {MAX_ATTEMPTS} attempts; last response was HTTP 502"
        )
        assert result["status_code"] == 502
        assert result["body"] == "<html>Bad Gateway</html>"

    async def test_persistent_connection_error_reports_retries_exhausted(self, client, mock_api):
        mock_api.get("/v1/hosts").mock(side_effect=httpx.ConnectError("refused"))
        result = await client.get("/v1/hosts")
        assert result == {
            "error": f"Retries exhausted after {MAX_ATTEMPTS} attempts: ConnectError: refused"
        }


class TestPagination:
    async def test_single_page_returns_next_token(self, client, mock_api):
        route = mock_api.get("/v1/sites").mock(
            return_value=httpx.Response(200, json={"data": [{"siteId": "s1"}], "nextToken": "t2"})
        )
        result = await client.paginate("/v1/sites", page_size=50, next_token="t1")
        assert result == {"data": [{"siteId": "s1"}], "next_token": "t2"}
        params = route.calls.last.request.url.params
        assert params["pageSize"] == "50"
        assert params["nextToken"] == "t1"

    async def test_last_page_has_no_next_token(self, client, mock_api):
        mock_api.get("/v1/sites").mock(
            return_value=httpx.Response(200, json={"data": [{"siteId": "s1"}], "nextToken": ""})
        )
        assert await client.paginate("/v1/sites") == {"data": [{"siteId": "s1"}]}

    async def test_fetch_all_follows_tokens_until_exhausted(self, client, mock_api):
        route = mock_api.get("/v1/sites").mock(
            side_effect=[
                httpx.Response(200, json={"data": [1], "nextToken": "a"}),
                httpx.Response(200, json={"data": [2], "nextToken": "b"}),
                httpx.Response(200, json={"data": [3]}),
            ]
        )
        result = await client.paginate("/v1/sites", page_size=1, fetch_all=True)
        assert result == {"data": [1, 2, 3]}
        tokens = [call.request.url.params.get("nextToken") for call in route.calls]
        assert tokens == [None, "a", "b"]
        assert all(call.request.url.params["pageSize"] == "1" for call in route.calls)

    async def test_fetch_all_stops_at_max_pages(self, client, mock_api, monkeypatch):
        monkeypatch.setattr(client_mod, "MAX_PAGES", 2)
        route = mock_api.get("/v1/sites").mock(
            return_value=httpx.Response(200, json={"data": [1], "nextToken": "again"})
        )
        result = await client.paginate("/v1/sites", fetch_all=True)
        assert route.call_count == 2
        assert result["data"] == [1, 1]
        assert result["next_token"] == "again"
        assert "Stopped after 2 pages" in result["note"]

    async def test_error_on_later_page_is_returned(self, client, mock_api):
        mock_api.get("/v1/sites").mock(
            side_effect=[
                httpx.Response(200, json={"data": [1], "nextToken": "a"}),
                httpx.Response(401, json={"message": "unauthorized"}),
            ]
        )
        result = await client.paginate("/v1/sites", fetch_all=True)
        assert result["status_code"] == 401
        assert result["data"] == [1]
        assert result["next_token"] == "a"

    async def test_error_on_first_page_has_no_data(self, client, mock_api):
        mock_api.get("/v1/sites").mock(return_value=httpx.Response(401, json={}))
        result = await client.paginate("/v1/sites", fetch_all=True)
        assert "data" not in result


class TestOffsetPagination:
    async def test_single_page_returns_next_offset(self, client, mock_api):
        route = mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [1, 2], "totalCount": 5})
        )
        result = await client.paginate_offset("/n", offset=1, limit=2)
        assert result == {"data": [1, 2], "totalCount": 5, "next_offset": 3}
        params = route.calls.last.request.url.params
        assert (params["offset"], params["limit"]) == ("1", "2")

    async def test_last_page_has_no_next_offset(self, client, mock_api):
        mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [1, 2], "totalCount": 2})
        )
        assert await client.paginate_offset("/n") == {"data": [1, 2], "totalCount": 2}

    async def test_without_limit_sends_none_so_api_default_applies(self, client, mock_api):
        route = mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [], "totalCount": 0})
        )
        await client.paginate_offset("/n")
        assert "limit" not in route.calls.last.request.url.params

    async def test_fetch_all_without_limit_uses_max_limit(self, client, mock_api):
        route = mock_api.get("/n").mock(
            side_effect=[
                httpx.Response(200, json={"data": [1, 2], "totalCount": 3}),
                httpx.Response(200, json={"data": [3], "totalCount": 3}),
            ]
        )
        result = await client.paginate_offset("/n", fetch_all=True)
        assert result == {"data": [1, 2, 3], "totalCount": 3}
        assert [c.request.url.params["offset"] for c in route.calls] == ["0", "2"]
        assert route.calls[0].request.url.params["limit"] == str(client_mod.NETWORK_MAX_LIMIT)

    async def test_fetch_all_honors_caller_limit(self, client, mock_api):
        route = mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [], "totalCount": 0})
        )
        await client.paginate_offset("/n", limit=5, fetch_all=True)
        assert route.calls.last.request.url.params["limit"] == "5"

    async def test_empty_page_ends_fetch_all_even_if_total_is_higher(self, client, mock_api):
        route = mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [], "totalCount": 9})
        )
        result = await client.paginate_offset("/n", fetch_all=True)
        assert route.call_count == 1
        assert result == {"data": [], "totalCount": 9}

    async def test_fetch_all_stops_at_max_pages(self, client, mock_api, monkeypatch):
        monkeypatch.setattr(client_mod, "MAX_PAGES", 2)
        mock_api.get("/n").mock(
            return_value=httpx.Response(200, json={"data": [1], "totalCount": 10})
        )
        result = await client.paginate_offset("/n", fetch_all=True)
        assert result["data"] == [1, 1]
        assert result["next_offset"] == 2
        assert "Stopped after 2 pages" in result["note"]

    async def test_error_on_later_page_keeps_items_and_offset(self, client, mock_api):
        mock_api.get("/n").mock(
            side_effect=[
                httpx.Response(200, json={"data": [1, 2], "totalCount": 4}),
                httpx.Response(404, json={"message": "gone"}),
            ]
        )
        result = await client.paginate_offset("/n", fetch_all=True)
        assert result["status_code"] == 404
        assert result["data"] == [1, 2]
        assert result["next_offset"] == 2
