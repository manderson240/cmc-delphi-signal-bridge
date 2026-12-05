"""Tests for the 7 day backtest of the regime label (docs/backtest_prereg.md)."""

from __future__ import annotations

import copy
import json

import pytest

from cmc_delphi_bridge.backtest import (
    daily_rows,
    edge,
    evaluate,
    history_digest,
    load_history,
    regime_of,
    run_backtest,
    wilson,
)
from cmc_delphi_bridge.cli import main
from cmc_delphi_bridge.client import load_sample_bundle
from cmc_delphi_bridge.verifier import build_evidence, evaluate_regime

MARKET = "0x0000000000000000000000000000000000000000"


def test_backtest_uses_the_same_rule_as_the_live_note() -> None:
    bundle = load_sample_bundle()
    for fg, change in [
        (60, 0.1),
        (59, 0.1),
        (60, -0.1),
        (35, -0.1),
        (36, -0.1),
        (35, 0.1),
        (50, 0.0),
    ]:
        b = copy.deepcopy(bundle)
        b["fear_and_greed"]["data"]["value"] = fg
        b["global_metrics"]["data"]["quote"]["USD"][
            "total_market_cap_yesterday_percentage_change"
        ] = change
        assert regime_of(fg, change) == evaluate_regime(b)["regime"]


def test_committed_result_matches_the_readme_numbers() -> None:
    btc = run_backtest()["assets"]["BTC"]
    assert (btc["days"], btc["calls"], btc["right"]) == (356, 133, 75)
    assert (btc["hit_rate"], btc["base_rate"], btc["shuffle_p"]) == (
        0.564,
        0.536,
        0.286,
    )
    assert btc["by_regime"]["risk_off"] == {"days": 101, "up": 44, "share_up": 0.436}


def test_a_planted_signal_is_found() -> None:
    rows = daily_rows(load_history(), "BTC")
    for r in rows:
        r["regime"] = "risk_on" if r["forward_return"] > 0 else "risk_off"
    out = evaluate(rows, shuffles=500)
    assert out["hit_rate"] == 1.0 and out["shuffle_p"] < 0.01


def test_labels_unrelated_to_the_future_are_not_called_a_signal() -> None:
    rows = daily_rows(load_history(), "BTC")
    for i, r in enumerate(rows):
        r["regime"] = ("risk_on", "risk_off", "mixed")[i % 3]
    assert evaluate(rows, shuffles=500)["shuffle_p"] > 0.05


def test_forward_return_looks_exactly_seven_days_ahead() -> None:
    h = load_history()
    rows = daily_rows(h, "ETH")
    price = {
        q["timestamp"][:10]: q["quote"]["USD"]["price"]
        for q in h["quotes"]["data"]["1027"]["quotes"]
    }
    first = rows[0]
    assert first["day"] == "2025-12-07"
    assert first["forward_return"] == pytest.approx(
        price["2025-12-14"] / price["2025-12-07"] - 1
    )
    assert rows[-1]["day"] == "2026-11-27"  # the last day with a price 7 days later


def test_wilson_interval() -> None:
    lo, hi = wilson(75, 133)
    assert (round(lo, 3), round(hi, 3)) == (0.479, 0.645)
    assert wilson(0, 0) == (0.0, 0.0)


def test_history_digest_changes_with_the_data() -> None:
    h = load_history()
    changed = copy.deepcopy(h)
    changed["fear_and_greed"]["data"][0]["value"] += 1
    assert history_digest(h) != history_digest(changed)


def test_history_sentence_in_the_note() -> None:
    ev = build_evidence(
        load_sample_bundle(context=True),
        MARKET,
        "Will BTC close the week higher than it opened?",
        "YES",
        history=run_backtest(),
    )
    assert (
        "after 44 of 101 risk off days (44%), against 153 of 356 days overall (43%)"
        in ev["note"]
    )
    assert "description, not a forecast" in ev["note"]
    assert ev["history"]["regime_days"]["days"] == 101
    assert ev["history"]["history_sha256"] == history_digest(load_history())


def test_a_significant_label_is_not_called_a_description() -> None:
    result = run_backtest()
    result["assets"]["BTC"]["shuffle_p"] = 0.01
    ev = build_evidence(
        load_sample_bundle(), MARKET, "Will BTC rise?", "YES", history=result
    )
    assert "carried some signal" in ev["note"]


def test_cli_backtest_and_history_flag(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["backtest"]) == 0
    assert json.loads(capsys.readouterr().out)["assets"]["SOL"]["calls"] == 133
    assert main(["demo", "--history"]) == 0
    assert "mixed days" in json.loads(capsys.readouterr().out)["note"]


def _planted(n_pairs: int = 400) -> dict:
    """A coin where risk on is always followed by a rise and risk off by a fall."""
    rows = [
        {"day": f"d{i}", "regime": g, "forward_return": r}
        for i in range(n_pairs)
        for g, r in (("risk_on", 0.01), ("risk_off", -0.01), ("mixed", 0.01))
    ]
    return evaluate(rows, shuffles=50)


def test_abstains_on_the_committed_history_for_every_coin_and_label() -> None:
    for asset, scored in run_backtest()["assets"].items():
        for regime in ("risk_on", "risk_off"):
            assert edge(scored, regime)["abstain"], (asset, regime)
    btc = edge(run_backtest()["assets"]["BTC"], "risk_off")
    assert (btc["right"], btc["calls"], btc["base_rate"]) == (57, 101, 0.57)
    assert btc["wilson_95"] == [0.467, 0.657]


def test_discriminating_acts_when_the_label_has_a_real_edge() -> None:
    # Fails if abstain is hard-wired to True.
    planted = _planted()
    assert not edge(planted, "risk_on")["abstain"]
    assert not edge(planted, "risk_off")["abstain"]


def test_discriminating_abstain_uses_the_interval_not_the_point_estimate() -> None:
    # 3 of 3 right is 100% but the interval still includes the random day rate.
    # Fails if the rule compares the point estimate to the base rate.
    scored = {
        "days": 100,
        "up_days": 50,
        "by_regime": {
            "risk_on": {"days": 3, "up": 3},
            "risk_off": {"days": 0, "up": 0},
        },
    }
    e = edge(scored, "risk_on")
    assert e["hit_rate"] == 1.0 and e["abstain"]


def test_discriminating_abstain_depends_on_the_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Neutralise the interval and the real BTC risk off call stops abstaining.
    scored = run_backtest()["assets"]["BTC"]
    assert edge(scored, "risk_off")["abstain"]
    monkeypatch.setattr("cmc_delphi_bridge.backtest.wilson", lambda k, n: (1.0, 1.0))
    assert not edge(scored, "risk_off")["abstain"]


def test_mixed_is_never_a_directional_call() -> None:
    assert edge(_planted(), "mixed")["abstain"]


def test_note_and_evidence_carry_the_abstention() -> None:
    ev = build_evidence(
        load_sample_bundle(context=True),
        MARKET,
        "Will BTC close the week higher than it opened?",
        "YES",
        history=run_backtest(),
    )
    assert ev["edge"]["abstain"] and ev["edge"]["calls"] == 101
    assert "I abstain on YES: from 2025-12-07 to 2026-11-27 the label's" in ev["note"]
    assert "cuts against YES" not in ev["note"].split("The raw label")[0]
    assert ev["label_verdict"] == "cuts against YES"
    plain = build_evidence(load_sample_bundle(), MARKET, "Will BTC rise?", "YES")
    assert plain["edge"]["history_sha256"] == history_digest(load_history())
    assert "abstain" not in plain["note"]


def test_note_verdict_abstains_without_the_history_flag() -> None:
    # Claim: with no flags, a directional note on the committed history states no stance.
    ev = build_evidence(
        load_sample_bundle(context=True),
        MARKET,
        "Will BTC close the week higher than it opened?",
        "YES",
    )
    assert "I abstain on YES" in ev["note"]
    assert "market, which cuts against YES" not in ev["note"]
    assert ev["edge"]["abstain"] and ev["label_verdict"] == "cuts against YES"


def test_discriminating_note_states_the_verdict_when_the_edge_is_real() -> None:
    # Fails if the note abstains regardless of the edge. Same bundle, planted record.
    planted = {"history_sha256": "x", "horizon_days": 7, "assets": {"BTC": _planted()}}
    ev = build_evidence(
        load_sample_bundle(context=True),
        MARKET,
        "Will BTC close the week higher than it opened?",
        "YES",
        history=planted,
    )
    assert "market, which cuts against YES" in ev["note"]
    assert "abstain" not in ev["note"]
    assert not ev["edge"]["abstain"]


def test_discriminating_note_follows_the_edge_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Fails if the note is not coupled to edge(): force the edge to act and the note must act.
    monkeypatch.setattr(
        "cmc_delphi_bridge.backtest.edge",
        lambda scored, regime: {"abstain": False, "regime": regime, "reason": ""},
    )
    ev = build_evidence(
        load_sample_bundle(context=True),
        MARKET,
        "Will BTC close the week higher than it opened?",
        "YES",
    )
    assert "market, which cuts against YES" in ev["note"]


def test_interval_equal_to_the_base_rate_abstains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Pins the <= in edge(): a lower bound that only equals a random day has not cleared it.
    scored = run_backtest()["assets"]["BTC"]
    base = 1 - scored["up_days"] / scored["days"]
    monkeypatch.setattr("cmc_delphi_bridge.backtest.wilson", lambda k, n: (base, 1.0))
    assert edge(scored, "risk_off")["abstain"]
    monkeypatch.setattr(
        "cmc_delphi_bridge.backtest.wilson", lambda k, n: (base + 1e-9, 1.0)
    )
    assert not edge(scored, "risk_off")["abstain"]
