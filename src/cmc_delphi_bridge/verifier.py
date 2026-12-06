"""Turn three raw CoinMarketCap responses into a market regime and a dated evidence note."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from typing import Any

from cmc_delphi_bridge.client import COIN_IDS, ENDPOINTS
from cmc_delphi_bridge.cmc_mcp import CONTEXT_TOOLS, MCP_URL

RESPONSE_KEYS = ("quotes", "global_metrics", "fear_and_greed")

DEFAULT_LINKS = [
    "https://coinmarketcap.com/currencies/bitcoin/",
    "https://coinmarketcap.com/charts/fear-and-greed-index/",
]


ASSET_WORDS = {
    "BTC": r"\b(btc|bitcoin)\b",
    "ETH": r"\b(eth|ether|ethereum)\b",
    "SOL": r"\b(sol|solana)\b",
}


def asset_from_question(question: str) -> str:
    """Return the one coin a question names. Refuse when it names none or several."""
    found = [
        a for a, pat in ASSET_WORDS.items() if re.search(pat, question, re.IGNORECASE)
    ]
    if not found:
        raise ValueError("pass asset: the question names none of BTC, ETH, SOL")
    if len(found) > 1:
        raise ValueError(f"pass asset: the question names {' and '.join(found)}")
    return found[0]


def usd_quote(quotes_response: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Find a coin by CMC id in a v3 quotes response and return its USD quote."""
    wanted = COIN_IDS[symbol]
    for coin in quotes_response.get("data") or []:
        if coin.get("id") == wanted:
            for quote in coin.get("quote") or []:
                if quote.get("symbol") == "USD":
                    return quote
    raise KeyError(
        f"no USD quote for {symbol} (CMC id {wanted}) in the quotes response"
    )


def evaluate_regime(bundle: dict[str, Any], asset: str = "BTC") -> dict[str, Any]:
    """Read the asset, BTC, total market cap and the Fear and Greed Index, then label the regime."""
    asset = asset.strip().upper()
    if asset not in COIN_IDS:
        raise ValueError(f"asset must be one of {', '.join(COIN_IDS)}")
    btc = usd_quote(bundle["quotes"], "BTC")
    coin = usd_quote(bundle["quotes"], asset)
    gm = bundle["global_metrics"]["data"]
    gm_usd = gm["quote"]["USD"]
    fg = bundle["fear_and_greed"]["data"]

    fear_greed = int(fg["value"])
    mcap_change = float(gm_usd["total_market_cap_yesterday_percentage_change"])

    if fear_greed >= 60 and mcap_change > 0:
        regime = "risk_on"
    elif fear_greed <= 35 and mcap_change < 0:
        regime = "risk_off"
    else:
        regime = "mixed"

    return {
        "regime": regime,
        "asset": asset,
        "asset_price_usd": round(float(coin["price"]), 2),
        "asset_change_24h_pct": round(float(coin["percent_change_24h"]), 2),
        "asset_market_cap_usd": round(float(coin["market_cap"])),
        "btc_price_usd": round(float(btc["price"]), 2),
        "btc_change_24h_pct": round(float(btc["percent_change_24h"]), 2),
        "btc_dominance_pct": round(float(gm["btc_dominance"]), 2),
        "total_mcap_change_24h_pct": round(mcap_change, 2),
        "fear_greed_value": fear_greed,
        "fear_greed_label": str(fg["value_classification"]),
    }


def verdict(regime: str, side: str, yes_means: str) -> str:
    """Say whether the regime supports, cuts against or is neutral for a side.

    yes_means is the direction a YES outcome needs: "up" or "down".
    """
    if regime == "mixed":
        return "is neutral for"
    side_wants = yes_means if side == "YES" else ("down" if yes_means == "up" else "up")
    regime_points = "up" if regime == "risk_on" else "down"
    return "supports" if side_wants == regime_points else "cuts against"


CATALYST_WINDOW_DAYS = 14


def _event_date(text: str) -> date | None:
    """CMC gives eventDate as display text such as "9 December 2026", sometimes with a time after it."""
    words = " ".join(str(text).replace(",", " ").split()[:3])
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(words, fmt).date()
        except ValueError:
            continue
    return None


def _read_context(context: dict[str, Any], as_of: str, price: float) -> dict[str, Any]:
    tools = context["tools"]
    ta = json.loads(tools["get_crypto_technical_analysis"])
    sma30 = float(
        str(ta["moving_averages"]["simple_moving_average_30_day"]).replace(",", "")
    )
    rsi14 = float(ta["rsi"]["rsi14"])
    top = json.loads(tools["trending_crypto_narratives"])["categoryList"]
    head = top["headers"]
    rank = head.index("trendingRank")
    first = dict(zip(head, min(top["rows"], key=lambda r: int(r[rank]))))
    change = str(first["marketCapChangePercentage24h"])
    today = date.fromisoformat(as_of[:10])
    events = json.loads(tools["get_upcoming_macro_events"])["upcomingEventNews"]
    eh = events["headers"]
    dated = []
    for row in events["rows"]:
        r = dict(zip(eh, row))
        d = _event_date(r.get("eventDate") or "")
        title = str(r.get("title") or "").strip()
        if d and title and 0 <= (d - today).days <= CATALYST_WINDOW_DAYS:
            dated.append((d, title))
    catalyst = min(dated) if dated else None
    return {
        "context_asset": context["asset"],
        "sma30_usd": round(sma30, 2),
        "price_vs_sma30": "above"
        if price > sma30
        else ("below" if price < sma30 else "at"),
        "rsi14": round(rsi14, 2),
        "top_narrative": str(first["categoryName"]),
        "top_narrative_change_24h": change
        if change.endswith("%")
        else f"{float(change):+.2f}%",
        "next_catalyst": catalyst[1] if catalyst else None,
        "next_catalyst_date": catalyst[0].isoformat() if catalyst else None,
    }


def read_context(context: dict[str, Any], as_of: str, price: float) -> dict[str, Any]:
    """Read the three MCP tool results: trend against the 30 day average, RSI, narrative, catalyst.

    Any response that is not in the shape CMC documented becomes a ValueError, never a traceback.
    """
    try:
        return _read_context(context, as_of, price)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError(
            f"CMC MCP context was not in the expected shape: {exc!r}"
        ) from exc


def context_sentence(c: dict[str, Any]) -> str:
    """One sentence of context. It is reported next to the regime and never changes it."""
    catalyst = (
        f"the nearest dated catalyst in CMC news within {CATALYST_WINDOW_DAYS} days is "
        f'"{c["next_catalyst"]}" on {c["next_catalyst_date"]}'
        if c["next_catalyst"]
        else f"CMC news lists no dated catalyst within {CATALYST_WINDOW_DAYS} days"
    )
    return (
        f" CMC's MCP server adds context that does not change that reading: {c['context_asset']} "
        f"is {c['price_vs_sma30']} its 30 day average of ${c['sma30_usd']:,.2f} with a 14 day RSI of "
        f"{c['rsi14']:.2f}, the top trending narrative is {c['top_narrative']} "
        f"({c['top_narrative_change_24h']} over 24h), and {catalyst}."
    )


def evidence_digest(
    bundle: dict[str, Any], market_address: str, side: str, note: str
) -> str:
    """SHA-256 over the raw responses plus the market, side and note. Anyone holding them can recompute it."""
    responses = {k: bundle[k] for k in RESPONSE_KEYS}
    if bundle.get("context"):
        responses["mcp_context"] = bundle["context"]
    payload = {
        "responses": responses,
        "market_address": market_address,
        "side": side,
        "note": note,
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_evidence(
    bundle: dict[str, Any],
    market_address: str,
    question: str,
    side: str,
    yes_means: str = "up",
    asset: str | None = None,
    links: list[str] | None = None,
    history: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the note, links and digest for one prediction market side."""
    side = side.strip().upper()
    if side not in {"YES", "NO"}:
        raise ValueError("side must be YES or NO")
    yes_means = yes_means.strip().lower()
    if yes_means not in {"up", "down"}:
        raise ValueError("yes_means must be up or down")

    m = evaluate_regime(bundle, asset or asset_from_question(question))
    as_of = bundle["quotes"]["status"]["timestamp"]
    from cmc_delphi_bridge.backtest import edge, run_backtest

    scored = history or run_backtest()
    edge_out = {
        "history_sha256": scored["history_sha256"],
        "first_day": scored["assets"][m["asset"]]["first_day"],
        "last_day": scored["assets"][m["asset"]]["last_day"],
        **edge(scored["assets"][m["asset"]], m["regime"]),
    }
    label_verdict = verdict(m["regime"], side, yes_means)
    lead = (
        f"As of {as_of}, CoinMarketCap shows {m['asset']} at ${m['asset_price_usd']:,.2f} "
        f"({m['asset_change_24h_pct']:+.2f}% over 24h, market cap ${m['asset_market_cap_usd'] / 1e9:,.2f}B), BTC dominance at {m['btc_dominance_pct']:.2f}%, "
        f"total market cap {m['total_mcap_change_24h_pct']:+.2f}% against yesterday, and the "
        f"Fear and Greed Index at {m['fear_greed_value']} ({m['fear_greed_label']}). "
        f"I read that as a {m['regime'].replace('_', ' ')} market"
    )
    if edge_out["abstain"] and m["regime"] != "mixed":
        # The label's own 12 month record does not clear its noise band: no stance for or against.
        note = (
            f"{lead}, but I abstain on {side}: from {edge_out['first_day']} to {edge_out['last_day']} the label's {edge_out['reason']}. "
            f'The raw label would say it {label_verdict} {side} on "{question}", and I do not count that.'
        )
    else:
        note = f'{lead}, which {label_verdict} {side} on "{question}".'
    context = None
    if bundle.get("context"):
        if bundle["context"]["asset"] != m["asset"]:
            raise ValueError(
                f"the MCP context is for {bundle['context']['asset']}, the note is about {m['asset']}. "
                "The committed keyed capture covers BTC only, so ETH and SOL context needs "
                "`live --context` with a CMC_API_KEY"
            )
        context = read_context(bundle["context"], as_of, m["asset_price_usd"])
        note += context_sentence(context)
    if history:
        from cmc_delphi_bridge.backtest import history_sentence

        note += history_sentence(history, m["asset"], m["regime"])
        history = {
            "history_sha256": history["history_sha256"],
            **{
                k: history["assets"][m["asset"]][k]
                for k in ("first_day", "last_day", "hit_rate", "base_rate", "shuffle_p")
            },
            "regime_days": history["assets"][m["asset"]]["by_regime"][m["regime"]],
        }
    links = links or list(DEFAULT_LINKS)
    endpoints = list(ENDPOINTS.values())
    if context:
        endpoints += [f"{MCP_URL} {t}" for t in CONTEXT_TOOLS]
    return {
        "market_address": market_address,
        "side": side,
        "note": note,
        "links": links,
        "metrics": m,
        "context": context,
        "history": history,
        "edge": edge_out,
        "label_verdict": f"{label_verdict} {side}",
        "as_of": as_of,
        "source": bundle.get("source", "unknown"),
        "endpoints": endpoints,
        "sha256": evidence_digest(bundle, market_address, side, note),
    }
