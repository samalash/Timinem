"""Sync YouTube Proof-of-Origin (PO) tokens from a bgutil-pot sidecar to Lavalink."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

HttpRequest = Callable[..., tuple[int, str]]


def _default_http_request(
    url: str,
    *,
    method: str,
    headers: dict[str, str],
    data: bytes | None = None,
    timeout: float = 20.0,
) -> tuple[int, str]:
    """Execute an HTTP request and return (status_code, response_body)."""
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, body


def fetch_pot_token(
    provider_url: str,
    *,
    bypass_cache: bool = False,
    http_request: HttpRequest = _default_http_request,
) -> tuple[str, str]:
    """Fetch a (po_token, visitor_data) pair from a bgutil-pot HTTP server."""
    url = f"{provider_url.rstrip('/')}/get_pot"
    body = json.dumps({"bypass_cache": bypass_cache}).encode("utf-8")
    status, text = http_request(
        url,
        method="POST",
        headers={"Content-Type": "application/json"},
        data=body,
        timeout=20.0,
    )
    if status < 200 or status >= 300:
        raise RuntimeError(f"POT provider /get_pot failed ({status}): {text}")

    payload: dict[str, Any] = json.loads(text)
    if not isinstance(payload, dict):
        raise RuntimeError("POT provider returned a non-object JSON payload.")

    po_token = str(payload.get("poToken") or "").strip()
    visitor_data = str(payload.get("contentBinding") or payload.get("visitorData") or "").strip()
    if not po_token or not visitor_data:
        raise RuntimeError(
            f"POT provider response missing token fields (keys={sorted(payload.keys())})."
        )
    return po_token, visitor_data


def push_pot_to_lavalink(
    lavalink_uri: str,
    lavalink_password: str,
    *,
    po_token: str,
    visitor_data: str,
    http_request: HttpRequest = _default_http_request,
) -> None:
    """Push a (po_token, visitor_data) pair to Lavalink's POST /youtube endpoint."""
    url = f"{lavalink_uri.rstrip('/')}/youtube"
    body = json.dumps({"poToken": po_token, "visitorData": visitor_data}).encode("utf-8")
    status, text = http_request(
        url,
        method="POST",
        headers={
            "Authorization": lavalink_password,
            "Content-Type": "application/json",
        },
        data=body,
        timeout=10.0,
    )
    if status < 200 or status >= 300:
        raise RuntimeError(f"Lavalink /youtube update failed ({status}): {text}")


def sync_pot_token_once(
    provider_url: str,
    lavalink_uri: str,
    lavalink_password: str,
    *,
    bypass_cache: bool = False,
    http_request: HttpRequest = _default_http_request,
) -> None:
    """Fetch a fresh PO token from bgutil-pot and push it to Lavalink."""
    po_token, visitor_data = fetch_pot_token(
        provider_url,
        bypass_cache=bypass_cache,
        http_request=http_request,
    )
    push_pot_to_lavalink(
        lavalink_uri,
        lavalink_password,
        po_token=po_token,
        visitor_data=visitor_data,
        http_request=http_request,
    )
