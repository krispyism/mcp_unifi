"""Shared tool annotations and parameter types."""

from __future__ import annotations

import json
from typing import Annotated, Any
from urllib.parse import quote

from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BeforeValidator, Field

from mcp_unifi.client import MAX_PAGE_SIZE, MAX_PAGES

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
            f"Follow next_token automatically, up to {MAX_PAGES} pages. If that cap is "
            "reached, the result still includes next_token for the remaining pages."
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
