"""Tools for ISP (WAN) performance metrics."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp_unifi.client import RETRYABLE_STATUS_CODES
from mcp_unifi.server import get_client, mcp
from mcp_unifi.tools import READ_ONLY, JsonCoerced

Interval = Literal["5m", "1h"]
Duration = Literal["24h", "7d", "30d"]

_DURATION_INTERVAL: dict[str, str] = {"24h": "5m", "7d": "1h", "30d": "1h"}

# Tool-facing key -> API body key, for get_site_isp_metrics.
_SITE_KEYS = {
    "host_id": "hostId",
    "site_id": "siteId",
    "begin_timestamp": "beginTimestamp",
    "end_timestamp": "endTimestamp",
}
_REQUIRED_SITE_KEYS = ("host_id", "site_id")

# The site query answers 502 when the key can see none of the requested sites, so a
# 502 there is a permission answer, not a transient gateway error worth retrying.
_SITE_QUERY_RETRY_STATUSES = RETRYABLE_STATUS_CODES - {502}


@mcp.tool(annotations=READ_ONLY)
async def get_isp_metrics(
    interval: Interval,
    duration: Duration | None = None,
    begin_timestamp: str | None = None,
    end_timestamp: str | None = None,
) -> dict[str, Any]:
    """Get ISP/WAN metrics for every site the API key can see.

    Returns data: one entry per site with hostId, siteId, metricType, and periods.
    Each period has metricTime and data.wan: avgLatency and maxLatency,
    packetLoss, download_kbps, upload_kbps, uptime and downtime, ispName, ispAsn.

    Args:
        interval: "5m" (kept for at least 24 hours) or "1h" (kept for at least 30 days).
        duration: Window ending now: "24h" (only with interval "5m"), or "7d" / "30d"
            (only with interval "1h"). Cannot be combined with begin/end timestamps.
        begin_timestamp: Window start, RFC3339 such as "2024-06-30T13:35:00Z".
        end_timestamp: Window end, RFC3339.
    """
    if duration and (begin_timestamp or end_timestamp):
        return {"error": "Use either duration or begin_timestamp/end_timestamp, not both."}
    if duration and _DURATION_INTERVAL[duration] != interval:
        return {
            "error": f'duration "{duration}" requires interval "{_DURATION_INTERVAL[duration]}".'
        }

    params = {
        "duration": duration,
        "beginTimestamp": begin_timestamp,
        "endTimestamp": end_timestamp,
    }
    return await get_client().get(
        f"/v1/isp-metrics/{interval}",
        params={key: value for key, value in params.items() if value},
    )


@mcp.tool(annotations=READ_ONLY)
async def get_site_isp_metrics(
    interval: Interval,
    sites: Annotated[list[dict[str, str]], JsonCoerced],
) -> dict[str, Any]:
    """Get ISP/WAN metrics for specific sites, each with its own optional time window.

    Returns data.metrics (one entry per site with hostId, siteId, metricType, periods)
    and, when the key can see only some of the requested sites, data.status
    "partialSuccess" with data.message. If the key can see none of them the API returns
    a 502 error.
    Each period has metricTime and data.wan: avgLatency and maxLatency,
    packetLoss, download_kbps, upload_kbps, uptime and downtime, ispName, ispAsn.

    Args:
        interval: "5m" (kept for at least 24 hours) or "1h" (kept for at least 30 days).
        sites: One object per site, e.g. [{"host_id": "...", "site_id": "...",
            "begin_timestamp": "2024-06-30T13:35:00Z", "end_timestamp":
            "2024-06-30T15:35:00Z"}]. host_id and site_id are required (take both from
            get_sites); the RFC3339 timestamps are optional.
    """
    if not sites:
        return {"error": "sites must contain at least one {host_id, site_id} object."}

    body_sites = []
    for index, site in enumerate(sites):
        missing = [key for key in _REQUIRED_SITE_KEYS if not site.get(key)]
        unknown = sorted(set(site) - set(_SITE_KEYS))
        if missing or unknown:
            problems = []
            if missing:
                problems.append(f"missing {missing}")
            if unknown:
                problems.append(f"unknown {unknown}")
            return {
                "error": f"sites[{index}]: {'; '.join(problems)}.",
                "expected_keys": {
                    "required": list(_REQUIRED_SITE_KEYS),
                    "optional": ["begin_timestamp", "end_timestamp"],
                },
            }
        body_sites.append({_SITE_KEYS[key]: value for key, value in site.items() if value})

    result = await get_client().request(
        "POST",
        f"/v1/isp-metrics/{interval}/query",
        json_body={"sites": body_sites},
        retry_statuses=_SITE_QUERY_RETRY_STATUSES,
    )
    if result.get("status_code") == 502:
        result["hint"] = (
            "This endpoint returns 502 when the API key cannot access any of the requested "
            "sites. Check the host_id/site_id pairs against get_sites."
        )
    return result
