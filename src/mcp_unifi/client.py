"""Async HTTP client for the UniFi Site Manager API (https://api.ui.com)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    RetryError,
    retry_if_exception_type,
    retry_if_result,
    stop_after_attempt,
    wait_exponential,
)

BASE_URL = "https://api.ui.com"
API_KEY_ENV = "UNIFI_API_KEY"

MAX_ATTEMPTS = 3
MAX_RETRY_AFTER_SECONDS = 30.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

# Hard stop for fetch_all, in case the API keeps returning a nextToken.
MAX_PAGES = 100
# Documented maximum on the Site Manager "Response Format" page.
MAX_PAGE_SIZE = 500
# Maximum `limit` in the Network API spec (v11.1.61); its default is 25.
NETWORK_MAX_LIMIT = 200

_ERROR_BODY_LIMIT = 500
_backoff = wait_exponential(multiplier=1, min=1, max=10)
_sleep = asyncio.sleep  # Replaced in tests so retries don't really wait.


def _retry_after_seconds(response: httpx.Response) -> float | None:
    try:
        seconds = float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return None
    return min(max(seconds, 0.0), MAX_RETRY_AFTER_SECONDS)


def _wait(retry_state: RetryCallState) -> float:
    """Honor a Retry-After header when present; otherwise back off exponentially."""
    outcome = retry_state.outcome
    if outcome is not None and not outcome.failed:
        retry_after = _retry_after_seconds(outcome.result())
        if retry_after is not None:
            return retry_after
    return _backoff(retry_state)


class UniFiClient:
    """Async client for the Site Manager API, authenticated with an X-API-Key header."""

    def __init__(self, api_key: str) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"X-API-Key": api_key, "Accept": "application/json"},
            timeout=httpx.Timeout(30.0),
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        retry_statuses: frozenset[int] = RETRYABLE_STATUS_CODES,
    ) -> dict[str, Any]:
        """Send a request and return the parsed JSON envelope, or an {"error": ...} dict.

        Responses whose status is in retry_statuses, and connection errors, are retried.
        """
        retrying = AsyncRetrying(
            retry=retry_if_result(lambda response: response.status_code in retry_statuses)
            | retry_if_exception_type(httpx.TransportError),
            stop=stop_after_attempt(MAX_ATTEMPTS),
            wait=_wait,
            sleep=_sleep,
        )
        try:
            response = await retrying(
                self._http.request, method, path, params=params, json=json_body
            )
        except RetryError as exc:
            return _retries_exhausted_error(exc)
        except httpx.HTTPError as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

        if response.is_error:
            return _error_from_response(response)
        return _parse_json(response)

    async def get(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self.request("GET", path, params=params)

    async def paginate(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        page_size: int | None = None,
        next_token: str | None = None,
        fetch_all: bool = False,
    ) -> dict[str, Any]:
        """Fetch one page (or, with fetch_all, every page up to MAX_PAGES) of a list endpoint.

        Returns {"data": [...]} plus "next_token" when more results remain. If a later
        page fails, the error is returned with the pages fetched so far and the
        next_token of the failed page, so the caller can resume.
        """
        query = dict(params or {})
        if page_size is not None:
            query["pageSize"] = page_size

        items: list[Any] = []
        token = next_token
        for _ in range(MAX_PAGES if fetch_all else 1):
            if token:
                query["nextToken"] = token
            page = await self.get(path, params=query)
            if "error" in page:
                if items:
                    page.update(data=items, next_token=token)
                return page
            items.extend(page.get("data") or [])
            token = page.get("nextToken")
            if not token:
                return {"data": items}

        result: dict[str, Any] = {"data": items, "next_token": token}
        if fetch_all:
            result["note"] = (
                f"Stopped after {MAX_PAGES} pages; pass next_token to continue from here."
            )
        return result

    async def paginate_offset(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        offset: int = 0,
        limit: int | None = None,
        fetch_all: bool = False,
    ) -> dict[str, Any]:
        """Fetch one page (or, with fetch_all, every page up to MAX_PAGES) of an offset/limit
        list endpoint, such as the Network API's.

        Returns {"data": [...], "totalCount": n} plus "next_offset" when more results
        remain. fetch_all without a limit requests NETWORK_MAX_LIMIT items per page. If a
        later page fails, the error is returned with the items fetched so far and the
        next_offset of the failed page.
        """
        query = dict(params or {})
        if limit is not None:
            query["limit"] = limit
        elif fetch_all:
            query["limit"] = NETWORK_MAX_LIMIT

        items: list[Any] = []
        position = offset
        total = None
        for _ in range(MAX_PAGES if fetch_all else 1):
            query["offset"] = position
            page = await self.get(path, params=query)
            if "error" in page:
                if items:
                    page.update(data=items, next_offset=position)
                return page
            batch = page.get("data") or []
            items.extend(batch)
            position += len(batch)
            total = page.get("totalCount")
            if not batch or total is None or position >= total:
                return {"data": items, "totalCount": total}

        result: dict[str, Any] = {"data": items, "totalCount": total, "next_offset": position}
        if fetch_all:
            result["note"] = (
                f"Stopped after {MAX_PAGES} pages; pass next_offset to continue from here."
            )
        return result


def _parse_json(response: httpx.Response) -> dict[str, Any]:
    try:
        return response.json()
    except ValueError:
        return {
            "error": "Response was not valid JSON",
            "status_code": response.status_code,
            "body": response.text[:_ERROR_BODY_LIMIT],
        }


def _error_from_response(response: httpx.Response) -> dict[str, Any]:
    """Map an error response to an error dict.

    Handles Site Manager errors ({code, message, traceId}), Network API errors
    ({code, message, requestId}), and the console's private API ({meta: {rc, msg}}).
    """
    error: dict[str, Any] = {"status_code": response.status_code}
    try:
        body = response.json()
    except ValueError:
        body = None

    from_console = False
    if isinstance(body, dict):
        meta = body.get("meta")
        meta_msg = meta.get("msg") if isinstance(meta, dict) else None
        # Site Manager errors carry traceId; errors the console sends back through the
        # connector carry a private-API meta.msg or a Network API requestId instead.
        from_console = bool(meta_msg) or "requestId" in body
        message = body.get("message") or meta_msg or body.get("code") or "request failed"
        error["error"] = f"HTTP {response.status_code}: {message}"
        for source, target in (
            ("code", "code"),
            ("traceId", "trace_id"),
            ("requestId", "request_id"),
        ):
            if body.get(source):
                error[target] = body[source]
    else:
        error["error"] = f"HTTP {response.status_code}"
        error["body"] = response.text[:_ERROR_BODY_LIMIT]

    if response.status_code == 401 and from_console:
        error["hint"] = (
            "The console refused the request. Run get_api_key_info to check that the key "
            "has connector access to this console's Network application."
        )
    elif response.status_code == 401:
        error["hint"] = (
            f"The API key was rejected. Check that {API_KEY_ENV} holds a valid Site Manager "
            "API key (sent in the X-API-Key header)."
        )
    elif response.status_code == 403 and "host not found" in error["error"]:
        error["hint"] = "No console with this host_id is visible to the key; see get_hosts."
    elif response.status_code == 403:
        error["hint"] = "The API key does not have permission for this request."
    return error


def _retries_exhausted_error(exc: RetryError) -> dict[str, Any]:
    last = exc.last_attempt
    prefix = f"Retries exhausted after {MAX_ATTEMPTS} attempts"
    if last.failed:
        failure = last.exception()
        return {"error": f"{prefix}: {type(failure).__name__}: {failure}"}

    error = _error_from_response(last.result())
    error["error"] = f"{prefix}; last response was {error['error']}"
    return error
