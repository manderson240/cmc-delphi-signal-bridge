"""Does the regime label point the right way over the next 7 days? See docs/backtest_prereg.md."""

from __future__ import annotations

import copy
import functools
import hashlib
import json
import math
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from cmc_delphi_bridge.client import COIN_IDS, SAMPLES_DIR

HISTORY_DIR = SAMPLES_DIR / "history_20261204"
HISTORY_FILES = {
    "quotes": "quotes_historical_v3.json",
    "global_metrics": "global_metrics_historical_v1.json",
    "fear_and_greed": "fear_and_greed_historical_v3.json",
}
HORIZON_DAYS = 7
SHUFFLES = 10_000


def load_history(folder: Path = HISTORY_DIR) -> dict[str, Any]:
    return {
        k: json.loads((folder / f).read_text(encoding="utf-8"))
        for k, f in HISTORY_FILES.items()
    }


def regime_of(fear_greed: int, mcap_change: float) -> str:
    """The live rule from verifier.evaluate_regime, applied to one historical day."""
    if fear_greed >= 60 and mcap_change > 0:
        return "risk_on"
    if fear_greed <= 35 and mcap_change < 0:
        return "risk_off"
    return "mixed"


def daily_rows(history: dict[str, Any], asset: str) -> list[dict[str, Any]]:
    """One row per day: regime on day t and the asset's price change from t to t+7."""
    day = lambda ts: str(ts)[:10]
    price = {
        day(q["timestamp"]): float(q["quote"]["USD"]["price"])
        for q in history["quotes"]["data"][str(COIN_IDS[asset])]["quotes"]
    }
    mcap = {
        day(q["timestamp"]): float(q["quote"]["USD"]["total_market_cap"])
        for q in history["global_metrics"]["data"]["quotes"]
    }
    fg = {
        datetime.fromtimestamp(int(p["timestamp"]), UTC).date().isoformat(): int(
            p["value"]
        )
        for p in history["fear_and_greed"]["data"]
    }
    rows = []
    for d in sorted(price):
        t = date.fromisoformat(d)
        prev = (t - timedelta(days=1)).isoformat()
        ahead = (t + timedelta(days=HORIZON_DAYS)).isoformat()
        if prev in mcap and d in mcap and d in fg and ahead in price:
            rows.append(
                {
                    "day": d,
                    "regime": regime_of(fg[d], mcap[d] / mcap[prev] - 1),
                    "forward_return": price[ahead] / price[d] - 1,
                }
            )
    return rows


def _hits(regimes: list[str], returns: list[float]) -> tuple[int, int]:
    calls = [(r, x) for r, x in zip(regimes, returns, strict=True) if r != "mixed"]
    right = sum((r == "risk_on") == (x > 0) for r, x in calls)
    return right, len(calls)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (centre - half, centre + half)


def evaluate(
    rows: list[dict[str, Any]], shuffles: int = SHUFFLES, seed: int = 0
) -> dict[str, Any]:
    regimes = [r["regime"] for r in rows]
    returns = [r["forward_return"] for r in rows]
    right, n = _hits(regimes, returns)
    up_share = sum(x > 0 for x in returns) / len(returns)
    on = regimes.count("risk_on")
    off = regimes.count("risk_off")
    # Base rate: the hit rate a label with the same on/off mix gets on a random day.
    base = (on * up_share + off * (1 - up_share)) / n if n else 0.0
    rng = random.Random(seed)
    shuffled = list(regimes)
    as_good = 0
    for _ in range(shuffles):
        rng.shuffle(shuffled)
        as_good += _hits(shuffled, returns)[0] >= right
    lo, hi = wilson(right, n)
    by_regime = {
        g: {
            "days": regimes.count(g),
            "up": sum(x > 0 for r, x in zip(regimes, returns, strict=True) if r == g),
            "share_up": round(
                sum(x > 0 for r, x in zip(regimes, returns, strict=True) if r == g)
                / max(1, regimes.count(g)),
                3,
            ),
        }
        for g in ("risk_on", "mixed", "risk_off")
    }
    return {
        "days": len(rows),
        "first_day": rows[0]["day"] if rows else None,
        "last_day": rows[-1]["day"] if rows else None,
        "calls": n,
        "right": right,
        "hit_rate": round(right / n, 3) if n else None,
        "wilson_95": [round(lo, 3), round(hi, 3)],
        "base_rate": round(base, 3),
        "up_days": sum(x > 0 for x in returns),
        "shuffle_p": round((as_good + 1) / (shuffles + 1), 4),
        "by_regime": by_regime,
    }


def history_digest(history: dict[str, Any]) -> str:
    """SHA-256 over the canonical JSON of the three historical responses."""
    canonical = json.dumps(
        history, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_backtest(history: dict[str, Any] | None = None) -> dict[str, Any]:
    """Score every coin. The committed history is scored once per process and copied out."""
    if history is None:
        return copy.deepcopy(_committed_result())
    return _score(history)


@functools.cache
def _committed_result() -> dict[str, Any]:
    return _score(load_history())


def _score(history: dict[str, Any]) -> dict[str, Any]:
    return {
        "history_sha256": history_digest(history),
        "horizon_days": HORIZON_DAYS,
        "shuffles": SHUFFLES,
        "assets": {a: evaluate(daily_rows(history, a)) for a in COIN_IDS},
    }


def history_sentence(result: dict[str, Any], asset: str, regime: str) -> str:
    """How often the asset rose over the next 7 days after days with this label, from the backtest."""
    a = result["assets"][asset]
    g = a["by_regime"][regime]
    label = regime.replace("_", " ")
    return (
        f" In CMC's daily history from {a['first_day']} to {a['last_day']}, {asset} was higher "
        f"{result['horizon_days']} days later after {g['up']} of {g['days']} {label} days "
        f"({100 * g['up'] / g['days']:.0f}%), against {a['up_days']} of {a['days']} days overall "
        f"({100 * a['up_days'] / a['days']:.0f}%)"
        + (
            ", so the label has carried some signal."
            if a["shuffle_p"] < 0.05
            else ", so treat the label as a description, not a forecast."
        )
    )


def edge(scored: dict[str, Any], regime: str) -> dict[str, Any]:
    """Does the label's own record clear its noise band? `scored` is one coin from run_backtest.

    A call for this regime is right when risk on is followed by a rise or risk off by a fall.
    The record counts as an edge only when the lower end of its 95% Wilson interval is above
    the rate a random day gets for that direction. Otherwise the answer is to abstain.
    """
    if regime == "mixed":
        return {
            "regime": regime,
            "abstain": True,
            "reason": "mixed is not a directional call",
        }
    g = scored["by_regime"][regime]
    n = g["days"]
    right = g["up"] if regime == "risk_on" else n - g["up"]
    up_rate = scored["up_days"] / scored["days"]
    base = up_rate if regime == "risk_on" else 1 - up_rate
    lo, hi = wilson(right, n)
    abstain = n == 0 or lo <= base
    return {
        "regime": regime,
        "calls": n,
        "right": right,
        "hit_rate": round(right / n, 3) if n else None,
        "wilson_95": [round(lo, 3), round(hi, 3)],
        "base_rate": round(base, 3),
        "abstain": abstain,
        "reason": (
            f"hit rate {right}/{n} has a 95% interval of {lo:.3f} to {hi:.3f}, "
            f"which does not clear the {base:.3f} a random day gets"
            if abstain
            else f"hit rate {right}/{n} has a 95% interval of {lo:.3f} to {hi:.3f}, above the {base:.3f} a random day gets"
        ),
    }


def edge_sentence(e: dict[str, Any]) -> str:
    if not e["abstain"]:
        return f" The label's own record clears its noise band ({e['reason']})."
    return (
        f" I abstain from sizing a position on this label: its {e['reason']}."
        if e["regime"] != "mixed"
        else " I make no directional call on a mixed day."
    )
