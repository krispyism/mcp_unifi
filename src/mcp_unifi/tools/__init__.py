"""Shared tool annotations and parameter types."""

from __future__ import annotations

import json
from typing import Annotated, Any
from urllib.parse import quote

from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BeforeValidator, Field

from mcp_unifi.client import MAX_PAGE_SIZE, MAX_PAGES, NETWORK_MAX_LIMIT

READ_ONLY = ToolAnnotations(readOnlyHint=True)


def _parse_json_str(value: Any) -> Any:
    """Accept lists sent as JSON strings, which some MCP clients do for nested arguments."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


JsonCoerced = BeforeValidator(_parse_json_str)

PageSize = Annotated[
    int | None,
    Field(ge=1, le=MAX_PAGE_SIZE, description=f"Items per page, 1-{MAX_PAGE_SIZE}."),
]
NextToken = Annotated[
    str | None,
    Field(description="next_token from a previous page of this same tool, to continue."),
]
FetchAll = Annotated[
    bool,
    Field(
        description=(
            f"Keep requesting pages automatically, up to {MAX_PAGES}. If that cap is reached, "
            "the result still includes next_token / next_offset for the remaining pages."
        )
    ),
]

# Network API (proxied to a console through the Site Manager connector).
HostId = Annotated[str, Field(description="Console ID (hostId) from get_hosts or get_sites.")]
NetworkSiteId = Annotated[
    str,
    Field(
        description=(
            "Network site UUID from network_get_sites. This is not the Site Manager siteId "
            "that get_sites returns."
        )
    ),
]
Offset = Annotated[
    int,
    Field(ge=0, description="Items to skip; pass next_offset from a previous page to continue."),
]
Limit = Annotated[
    int | None,
    Field(
        ge=1,
        le=NETWORK_MAX_LIMIT,
        description=f"Items per page, 1-{NETWORK_MAX_LIMIT} (API default 25).",
    ),
]
Filter = Annotated[
    str | None,
    Field(
        description=(
            "Network API filter expression: <property>.<function>(args), combined with "
            "and(...), or(...), not(...). Strings are single-quoted; like() uses * and . "
            "wildcards. Example: and(state.eq('ONLINE'), name.like('USW*'))."
        )
    ),
]


def path_id(value: str) -> str:
    """Percent-encode an ID for use as a URL path segment (host IDs keep their ':').

    Rejects "", "." and "..", which HTTP clients collapse into a different endpoint.
    """
    if value.strip() in ("", ".", ".."):
        raise ToolError(f"{value!r} is not a valid ID.")
    return quote(value, safe=":")


def network_path(host_id: str, path: str) -> str:
    """Connector path that proxies `path` to the console's UniFi Network application."""
    return f"/v1/connector/consoles/{path_id(host_id)}/proxy/network{path}"
