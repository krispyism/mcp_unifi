# mcp_unifi

An MCP server that lets an LLM read your UniFi deployment through the [UniFi Site Manager API](https://developer.ui.com/site-manager/v1.0.0/gettingstarted) (`https://api.ui.com`): consoles (hosts), Network sites, devices, ISP performance metrics, and SD-WAN configurations across every console on your UI account.

Every tool is read-only. Site Manager v1 keys are read-only on the Site Manager endpoints, so this server exposes no write tools.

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

Paginated tools take `page_size` (1-500), `next_token`, and `fetch_all`. They return `{"data": [...]}` plus `next_token` when more results remain; `fetch_all` follows the cursor for up to 100 pages. If a later page fails, the error comes back with the pages already fetched and the `next_token` to resume from.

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
- **Errors:** tools return `{"error": ..., "status_code": ...}` with the API's `code` and `trace_id` when present, rather than raising. A 401 includes a hint to check `UNIFI_API_KEY`.
- **Rate limits:** the v1 API allows 10,000 requests per minute (per the Site Manager Getting Started page).

## API quirks

- `get_devices` returns devices grouped under their host, so `page_size` counts hosts, not devices. Its host filter is sent as repeated `hostIds[]` parameters.
- Timestamps are RFC3339 (`2024-06-19T13:41:43Z`). `get_devices` rejects a bare date such as `2024-06-19` with a 400.
- ISP metrics: `5m` data is kept for at least 24 hours and `1h` data for at least 30 days. `duration` (`24h` with `5m`; `7d` or `30d` with `1h`) cannot be combined with begin/end timestamps.
- The per-site ISP query returns a 502 if the key can see none of the requested sites, and `status: "partialSuccess"` if it can see only some.
- Field shapes inside `userData`, `reportedState`, `meta`, and `statistics` vary with the console's UniFi OS and Network versions.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

The code is laid out so other UniFi APIs can be added beside Site Manager: `client.py` holds the authenticated `api.ui.com` client, and each domain gets its own module under `src/mcp_unifi/tools/`. The Site Manager connector (`/v1/connector/consoles/{id}/...`) proxies requests to each console's local Network and Protect APIs with the same key, so future `network_*` and `protect_*` tools can reuse that client.
