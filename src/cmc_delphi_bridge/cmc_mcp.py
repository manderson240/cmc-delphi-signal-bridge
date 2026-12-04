"""Small stdlib client for CoinMarketCap's hosted MCP server, used for three context tools."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from cmc_delphi_bridge.client import COIN_IDS, CMCClient, CMCError

MCP_URL = "https://mcp.coinmarketcap.com/mcp"

# Tool name on CMC's server -> what I read from it.
CONTEXT_TOOLS = (
    "get_crypto_technical_analysis",  # 30 day moving average and 14 day RSI of the asset
    "trending_crypto_narratives",  # the top trending narrative category
    "get_upcoming_macro_events",  # the nearest dated catalyst found in CMC news
)


def _parse(body: str, want_id: int | None = None) -> dict[str, Any]:
    """CMC answers either plain JSON or server-sent events. Return the message with our id."""
    body = body.strip()
    messages = (
        [json.loads(body)]
        if body.startswith("{")
        else [
            json.loads(line[5:])
            for line in body.splitlines()
            if line.startswith("data:")
        ]
    )
    for msg in messages:
        if want_id is None or msg.get("id") == want_id:
            return msg
    raise CMCError(f"CMC MCP returned no reply to request {want_id}: {body[:120]}")


class CMCMCPClient:
    """Opens one MCP session with the CMC API key and calls tools over HTTP."""

    def __init__(self, api_key: str, timeout_seconds: float = 40.0) -> None:
        if not api_key:
            raise CMCError("CMC's MCP server needs CMC_API_KEY")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.session_id: str | None = None
        self._next_id = 0

    def _post(self, message: dict[str, Any]) -> dict[str, Any] | None:
        headers = {
            "X-CMC-MCP-API-KEY": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "cmc-delphi-signal-bridge/0.3",
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(
            MCP_URL, data=json.dumps(message).encode(), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                self.session_id = resp.headers.get("Mcp-Session-Id") or self.session_id
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise CMCError(f"CMC MCP HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise CMCError(f"CMC MCP network error: {exc.reason}") from exc
        return _parse(body, message["id"]) if "id" in message else None

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        reply = self._post(
            {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}
        )
        if reply is None or "error" in reply:
            raise CMCError(f"CMC MCP {method} failed: {reply and reply['error']}")
        return reply["result"]

    def open(self) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "cmc-delphi-signal-bridge", "version": "0.3"},
            },
        )
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Return the tool's text result exactly as CMC sent it."""
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise CMCError(f"CMC MCP tool {name} failed: {result.get('content')}")
        return "".join(
            c.get("text", "")
            for c in result.get("content", [])
            if c.get("type") == "text"
        )

    def fetch_context(self, asset: str) -> dict[str, str]:
        """One call to each context tool. Returns the raw text results untouched."""
        self.open()
        args = {
            "get_crypto_technical_analysis": {"id": str(COIN_IDS[asset])},
            "trending_crypto_narratives": {},
            "get_upcoming_macro_events": {},
        }
        return {name: self.call_tool(name, args[name]) for name in CONTEXT_TOOLS}


def fetch_live(api_key: str | None, asset: str, context: bool) -> dict[str, Any]:
    """The three REST calls, plus the three MCP context calls when asked."""
    mcp = CMCMCPClient(api_key or "") if context else None
    bundle = CMCClient(api_key=api_key).fetch_bundle()
    if mcp:
        tools = mcp.fetch_context(asset)
        bundle["context"] = {"asset": asset, "tools": tools}
    return bundle
