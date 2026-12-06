"""Tests for the context read from CMC's hosted MCP server."""

from __future__ import annotations

import copy
import json
from typing import Any, Self
from unittest.mock import patch

import pytest

from cmc_delphi_bridge import mcp_server
from cmc_delphi_bridge.cli import main
from cmc_delphi_bridge.client import CMCError, load_sample_bundle
from cmc_delphi_bridge.cmc_mcp import CONTEXT_TOOLS, MCP_URL, CMCMCPClient, _parse
from cmc_delphi_bridge.verifier import build_evidence, evidence_digest, read_context

MARKET = "0x0000000000000000000000000000000000000000"
QUESTION = "Will BTC close the week higher than it opened?"


def note(bundle: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return build_evidence(bundle, MARKET, kw.pop("question", QUESTION), "YES", **kw)


def test_context_sample_numbers_match_the_captured_responses() -> None:
    ev = note(load_sample_bundle(context=True))
    assert ev["context"] == {
        "context_asset": "BTC",
        "sma30_usd": 65360.62,
        "price_vs_sma30": "below",
        "rsi14": 18.18,
        "top_narrative": "Layer 1",
        "top_narrative_change_24h": "-1.91%",
        "next_catalyst": "Federal Reserve FOMC Meeting (December 8-9, 2026)",
        "next_catalyst_date": "2026-12-08",
    }
    assert ev["metrics"]["regime"] == "risk_off"
    assert "does not change that reading" in ev["note"]
    assert [e for e in ev["endpoints"] if e.startswith(MCP_URL)] == [
        f"{MCP_URL} {t}" for t in CONTEXT_TOOLS
    ]


def test_context_never_changes_the_regime_or_verdict() -> None:
    with_ctx = note(load_sample_bundle(context=True))
    bare = load_sample_bundle(context=True)
    del bare["context"]
    without = note(bare)
    assert with_ctx["metrics"] == without["metrics"]
    assert with_ctx["note"].startswith(without["note"])
    assert without["context"] is None


def test_digest_covers_the_mcp_responses() -> None:
    bundle = load_sample_bundle(context=True)
    ev = note(bundle)
    assert ev["sha256"] == evidence_digest(bundle, MARKET, "YES", ev["note"])
    changed = copy.deepcopy(bundle)
    changed["context"]["tools"]["get_upcoming_macro_events"] += " "
    assert evidence_digest(changed, MARKET, "YES", ev["note"]) != ev["sha256"]


def test_plain_digest_is_unchanged_without_context() -> None:
    ev = note(load_sample_bundle())
    assert (
        ev["sha256"]
        == "86d26728312abc3f6bffb4dcca5960e31a703d891aca1ca9ed3b0ed58d7df93e"
    )


def test_context_for_another_coin_is_refused() -> None:
    with pytest.raises(ValueError, match="context is for BTC"):
        note(load_sample_bundle(context=True), question="Will ETH rise this week?")


def test_context_refusal_for_other_assets_says_btc_only():
    for coin in ("ETH", "SOL"):
        with pytest.raises(ValueError, match="capture covers BTC only"):
            note(load_sample_bundle(context=True), question=f"Will {coin} rise this week?")


def _with_events(rows: list[list[Any]]) -> dict[str, Any]:
    bundle = load_sample_bundle(context=True)
    events = {
        "upcomingEventNews": {
            "headers": ["title", "content", "url", "eventDate", "originalNewsContent"],
            "rows": rows,
        }
    }
    bundle["context"]["tools"]["get_upcoming_macro_events"] = json.dumps(events)
    return bundle


def test_catalyst_window_skips_past_far_and_undated_rows() -> None:
    bundle = _with_events(
        [
            ["Past", "", "", "1 December 2026", None],
            ["Far", "", "", "25 December 2026", None],
            ["No date", "", "", "next week", None],
            ["Later", "", "", "12 December 2026 14:00 UTC", None],
            ["Sooner", "", "", "6 December 2026", None],
        ]
    )
    c = read_context(bundle["context"], "2026-12-04T15:19:33Z", 51206.03)
    assert (c["next_catalyst"], c["next_catalyst_date"]) == ("Sooner", "2026-12-06")


def test_no_catalyst_is_said_plainly() -> None:
    ev = note(_with_events([["Far", "", "", "1 March 2027", None]]))
    assert ev["context"]["next_catalyst"] is None
    assert "lists no dated catalyst within 14 days" in ev["note"]


def test_parse_accepts_json_and_server_sent_events() -> None:
    assert _parse('{"id": 1}') == {"id": 1}
    assert _parse('event:message\ndata:{"id": 2}\n') == {"id": 2}
    with pytest.raises(CMCError):
        _parse("<html>")


def test_mcp_client_needs_a_key() -> None:
    with pytest.raises(CMCError, match="needs CMC_API_KEY"):
        CMCMCPClient("")


class FakeResponse:
    def __init__(self, body: str, session: str | None = None) -> None:
        self.body = body.encode()
        self.headers = {"Mcp-Session-Id": session} if session else {}

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *a: object) -> None:
        return None


def test_mcp_client_sends_key_header_session_and_tool_args() -> None:
    sent: list[Any] = []

    def fake_urlopen(req: Any, timeout: float) -> FakeResponse:
        sent.append(req)
        msg = json.loads(req.data)
        if msg.get("method") == "initialize":
            return FakeResponse('data:{"jsonrpc":"2.0","id":1,"result":{}}', "s-1")
        if "id" not in msg:
            return FakeResponse("")
        name = msg["params"]["name"]
        body = {
            "jsonrpc": "2.0",
            "id": msg["id"],
            "result": {"content": [{"type": "text", "text": name}]},
        }
        return FakeResponse("event:message\ndata:" + json.dumps(body))

    with patch("urllib.request.urlopen", fake_urlopen):
        tools = CMCMCPClient("test-key").fetch_context("ETH")
    assert tools == {t: t for t in CONTEXT_TOOLS}
    assert all(r.full_url == MCP_URL for r in sent)
    assert all(r.get_header("X-cmc-mcp-api-key") == "test-key" for r in sent)
    assert sent[0].get_header("Mcp-session-id") is None
    assert all(r.get_header("Mcp-session-id") == "s-1" for r in sent[1:])
    calls = [json.loads(r.data)["params"] for r in sent[2:]]
    assert calls[0] == {
        "name": "get_crypto_technical_analysis",
        "arguments": {"id": "1027"},
    }


def test_tool_error_becomes_cmc_error() -> None:
    def fake_urlopen(req: Any, timeout: float) -> FakeResponse:
        msg = json.loads(req.data)
        if "id" not in msg:
            return FakeResponse("")
        result = {"isError": True, "content": [{"type": "text", "text": "nope"}]}
        return FakeResponse(
            json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        )

    client = CMCMCPClient("k")
    with (
        patch("urllib.request.urlopen", fake_urlopen),
        pytest.raises(CMCError, match="nope"),
    ):
        client.call_tool("trending_crypto_narratives", {})


def test_cli_demo_context(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["demo", "--context"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["context"]["top_narrative"] == "Layer 1"


def test_cli_context_without_key_fails_cleanly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("cmc_delphi_bridge.cli.load_api_key", lambda: None)
    monkeypatch.setattr(
        "cmc_delphi_bridge.client.CMCClient.fetch_bundle",
        lambda self: load_sample_bundle(),
    )
    assert main(["live", "--context"]) == 2
    assert "needs CMC_API_KEY" in capsys.readouterr().err


def test_mcp_tool_offers_context_offline() -> None:
    resp = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "cmc_evidence_note",
                "arguments": {
                    "market_address": MARKET,
                    "question": QUESTION,
                    "side": "NO",
                    "offline": True,
                    "context": True,
                },
            },
        }
    )
    assert resp is not None
    assert resp["result"]["structuredContent"]["context"]["rsi14"] == 18.18


def _broken(tool: str, edit: Any) -> dict[str, Any]:
    bundle = load_sample_bundle(context=True)
    tools = bundle["context"]["tools"]
    if callable(edit):
        data = json.loads(tools[tool])
        edit(data)
        tools[tool] = json.dumps(data)
    else:
        tools[tool] = edit
    return bundle


@pytest.mark.parametrize(
    "tool, edit",
    [
        ("trending_crypto_narratives", lambda d: d["categoryList"].update(rows=[])),
        (
            "trending_crypto_narratives",
            lambda d: d["categoryList"]["rows"][0].__setitem__(0, None),
        ),
        ("get_crypto_technical_analysis", lambda d: d["rsi"].update(rsi14=None)),
        ("get_crypto_technical_analysis", lambda d: d.pop("moving_averages")),
        ("get_upcoming_macro_events", "Error: upstream timeout"),
    ],
)
def test_malformed_mcp_content_is_a_clean_error(tool: str, edit: Any) -> None:
    with pytest.raises(ValueError, match="not in the expected shape"):
        note(_broken(tool, edit))


def test_numeric_sma_and_null_titles_are_tolerated() -> None:
    def numeric(d: dict[str, Any]) -> None:
        d["moving_averages"]["simple_moving_average_30_day"] = 65360.62

    bundle = _broken("get_crypto_technical_analysis", numeric)
    bundle["context"]["tools"]["get_upcoming_macro_events"] = _with_events(
        [
            [None, "", "", "8 December 2026", None],
            ["FOMC", "", "", "8 December 2026", None],
        ]
    )["context"]["tools"]["get_upcoming_macro_events"]
    assert note(bundle)["context"]["next_catalyst"] == "FOMC"


@pytest.mark.parametrize(
    "text", ["9 Dec 2026", "December 9, 2026", "9 December 2026 14:00 UTC+0"]
)
def test_common_date_spellings_are_read(text: str) -> None:
    c = read_context(
        _with_events([["E", "", "", text, None]])["context"],
        "2026-12-04T00:00:00Z",
        1.0,
    )
    assert c["next_catalyst_date"] == "2026-12-09"


def test_parse_skips_a_notification_before_the_reply() -> None:
    body = 'data:{"jsonrpc":"2.0","method":"notifications/message"}\ndata:{"jsonrpc":"2.0","id":3,"result":{}}'
    assert _parse(body, 3)["id"] == 3
    with pytest.raises(CMCError, match="no reply to request 4"):
        _parse(body, 4)


def test_context_without_a_key_spends_no_rest_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cmc_delphi_bridge.cmc_mcp import fetch_live

    calls: list[str] = []
    monkeypatch.setattr(
        "cmc_delphi_bridge.client.CMCClient.fetch_bundle",
        lambda self: calls.append("rest"),
    )
    with pytest.raises(CMCError):
        fetch_live(None, "BTC", True)
    assert calls == []


def test_mcp_server_reports_malformed_context_as_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = _broken("get_upcoming_macro_events", "Error: upstream timeout")
    monkeypatch.setattr(mcp_server, "load_sample_bundle", lambda context=False: bad)
    resp = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "cmc_evidence_note",
                "arguments": {
                    "market_address": MARKET,
                    "question": QUESTION,
                    "side": "YES",
                    "offline": True,
                    "context": True,
                },
            },
        }
    )
    assert resp is not None and "not in the expected shape" in resp["error"]["message"]
