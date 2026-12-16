# mcp_unifi

An MCP server that lets an LLM read your UniFi deployment through the [UniFi Site Manager API](https://developer.ui.com/site-manager/v1.0.0/gettingstarted) (`https://api.ui.com`): consoles (hosts), Network sites, devices, ISP performance metrics, and SD-WAN configurations across every console on your UI account. Through the Site Manager connector it also reads each console's UniFi Network application: devices with their ports, clients, live statistics, and the port-by-port topology of a site.

Every tool is read-only and sends only GET requests, except `get_site_isp_metrics`, which POSTs a read-only query. Keys with connector access can be granted write permission on the console's Network API; this server never uses it.

## Tools

| Tool | What it returns | Endpoint |
| --- | --- | --- |
| `get_api_key_info` | The key's type, owner, scopes, and which API surfaces it can reach | `GET /v1/whoami` |
| `get_hosts` | UniFi OS consoles on the account (paginated) | `GET /v1/hosts` |
| `get_host` | One console by ID | `GET /v1/hosts/{id}` |
| `get_sites` | Network sites with device/client counts, ISP info, internet issues (paginated) | `GET /v1/sites` |
| `get_devices` | Devices grouped by managing host, filterable by host IDs (paginated) | `GET /v1/devices` |
| `get_isp_metrics` | WAN latency, packet loss, throughput, uptime for all sites | `GET /v1/isp-metrics/{type}` |
| `get_site_isp_metrics` | The same metrics for chosen host/site pairs, each with its own time window | `POST /v1/isp-metrics/{type}/query` |
| `get_sdwan_configs` | SD-WAN and site-to-site VPN configurations | `GET /v1/sd-wan-configs` |
| `get_sdwan_config` | One configuration's settings, hubs, and spokes | `GET /v1/sd-wan-configs/{id}` |
| `get_sdwan_config_status` | Deployment progress, errors, and WAN status per hub and spoke | `GET /v1/sd-wan-configs/{id}/status` |

### Network (through the connector)

These take a `host_id` from `get_hosts` or `get_sites` and are proxied to that console under `/v1/connector/consoles/{host_id}/proxy/network`. The key needs connector access to the `network` application (check with `get_api_key_info`).

| Tool | What it returns | Endpoint (under the connector prefix) |
| --- | --- | --- |
| `network_get_sites` | The console's Network sites with the UUID the other `network_*` tools need (paginated) | `GET /integration/v1/sites` |
| `network_get_devices` | Adopted devices with state, model, IP, features, interfaces (paginated, filterable) | `GET /integration/v1/sites/{siteId}/devices` |
| `network_get_device` | One device's ports (state, speed, PoE, connector), radios, LAGs, and parent device | `GET /integration/v1/sites/{siteId}/devices/{deviceId}` |
| `network_get_device_statistics` | Uptime, CPU, memory, load, uplink rates, radio retries | `GET /integration/v1/sites/{siteId}/devices/{deviceId}/statistics/latest` |
| `network_get_clients` | Connected clients with the device each connects through (paginated, filterable) | `GET /integration/v1/sites/{siteId}/clients` |
| `network_get_topology` | Port-level map: each device's uplink with port numbers on both ends, ports, LLDP neighbors, and each client's switch port or AP | `GET /api/s/{site}/stat/device`, `GET /api/s/{site}/stat/sta` |

The first five use the documented [UniFi Network API](https://developer.ui.com/network/v11.1.61/gettingstarted) (v11.1.61). It says which device a device or client connects through, but not which port. `network_get_topology` gets the ports from the console's private API, the one the Network web app uses. Ubiquiti does not document it, so its fields may change with a Network release; the tool returns a trimmed subset of them under their own names.

### Pagination

Site Manager list tools take `page_size` (1-500), `next_token`, and `fetch_all`. They return `{"data": [...]}` plus `next_token` when more results remain; `fetch_all` follows the cursor for up to 100 pages. If a later page fails, the error comes back with the pages already fetched and the `next_token` to resume from.

Network list tools take `offset`, `limit` (1-200, API default 25), `filter`, and `fetch_all`. They return `{"data": [...], "totalCount": n}` plus `next_offset` when more results remain; `fetch_all` requests 200 per page (unless `limit` is set) for up to 100 pages, and keeps fetched items plus `next_offset` if a later page fails. `filter` uses the Network API's [filter syntax](https://developer.ui.com/network/v11.1.61/filtering), for example `and(state.eq('ONLINE'), name.like('USW*'))`.

## Setup

1. Create an API key: sign in at [unifi.ui.com](https://unifi.ui.com), open **Settings > API Keys**, select **Create New API Key**, and choose **Read Only** under Site Manager. Copy the key; it is shown once. An organization key reaches every console in the organization; a personal key reaches only consoles that account owns.
2. Install dependencies (requires [uv](https://docs.astral.sh/uv/) and Python 3.12+):

   ```bash
   cd /path/to/mcp_unifi
   uv sync
   ```

3. Add the server to your MCP client, below.

### Environment variables

| Variable | Required | Description |
| --- | --- | --- |
| `UNIFI_API_KEY` | Yes | Site Manager API key, sent in the `X-API-Key` header |

### Claude Code

```bash
claude mcp add unifi --scope user -e UNIFI_API_KEY=your-key -- uv run --directory /path/to/mcp_unifi mcp-unifi
```

### Claude Desktop

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json`, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "unifi": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/mcp_unifi", "mcp-unifi"],
      "env": {
        "UNIFI_API_KEY": "your-key"
      }
    }
  }
}
```

## Behavior

- **Retries:** 429 and 5xx responses and connection errors are retried up to 3 attempts. A `Retry-After` header, when present, sets the wait (capped at 30 seconds); otherwise the wait backs off exponentially. `get_site_isp_metrics` does not retry 502, because that endpoint uses 502 to mean the key cannot see any requested site. When every attempt fails, the error says `Retries exhausted after 3 attempts` so it is distinguishable from a first-try failure.
- **Errors:** tools return `{"error": ..., "status_code": ...}` with the API's `code` and `trace_id` (Site Manager) or `request_id` (Network API) when present, rather than raising. A 401 from api.ui.com includes a hint to check `UNIFI_API_KEY`; a 401 sent back by the console points to the key's connector access instead. The connector answers an unknown `host_id` with `403 forbidden: host not found`.
- **Rate limits:** the v1 API allows 10,000 requests per minute (per the Site Manager Getting Started page). Connector requests are limited to 100 per minute per console, time out after 25 seconds, and return at most 10 MB.

## API quirks

- `get_devices` returns devices grouped under their host, so `page_size` counts hosts, not devices. Its host filter is sent as repeated `hostIds[]` parameters.
- Timestamps are RFC3339 (`2024-06-19T13:41:43Z`). `get_devices` rejects a bare date such as `2024-06-19` with a 400.
- ISP metrics: `5m` data is kept for at least 24 hours and `1h` data for at least 30 days. `duration` (`24h` with `5m`; `7d` or `30d` with `1h`) cannot be combined with begin/end timestamps.
- The per-site ISP query returns a 502 if the key can see none of the requested sites, and `status: "partialSuccess"` if it can see only some.
- Field shapes inside `userData`, `reportedState`, `meta`, and `statistics` vary with the console's UniFi OS and Network versions.
- Network site IDs are UUIDs from `network_get_sites`, not the Site Manager `siteId` from `get_sites`. `network_get_topology` instead takes the site's short name (`internalReference`, usually `default`), which `get_sites` shows as `meta.name`.
- The private API answers an unknown site name with `401 api.err.NoSiteContext`, not 404; `network_get_topology` turns that into a site hint rather than an API-key hint.
- The connector needs console firmware 5.0.3 or later.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

`client.py` holds the authenticated `api.ui.com` client, and each domain gets its own module under `src/mcp_unifi/tools/`. Connector tools build their paths with `network_path()` in `tools/__init__.py`; future `protect_*` tools can follow the same pattern with `/proxy/protect`.
