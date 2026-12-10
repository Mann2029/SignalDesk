"""Unit tests for deterministic portfolio sizing, risk caps, and stress tests."""

from src.portfolio_engine import build_paper_portfolio


def _sample_inputs():
    focus = {
        "ticker": "HDFCBANK.NS",
        "name": "HDFC Bank",
        "sector": "Financial Services",
        "latest_close": 1650.0,
        "beta": 1.05,
        "ann_vol_pct": 18.5,
        "ret_1m_pct": 2.4,
    }
    peers = [
        {"ticker": "RELIANCE.NS", "sector": "Energy", "beta": 1.1, "latest_close": 2900.0},
        {"ticker": "TCS.NS", "sector": "Technology", "beta": 0.85, "latest_close": 4100.0},
        {"ticker": "ICICIBANK.NS", "sector": "Financial Services", "beta": 1.15, "latest_close": 1250.0},
        {"ticker": "ITC.NS", "sector": "Consumer Defensive", "beta": 0.65, "latest_close": 480.0},
    ]
    return focus, peers


def test_portfolio_enforces_stock_sector_and_total_caps():
    focus, peers = _sample_inputs()
    port = build_paper_portfolio(focus, peers, probability_pct=78.0, direction="OUTPERFORM", shock_penalty=0.0)
    positions = port["positions"]
    assert len(positions) >= 1
    assert all(p["weight_pct"] <= 20.01 for p in positions)
    assert all(w <= 35.01 for w in port["sector_exposure_pct"].values())

    total_pct = round(sum(p["weight_pct"] for p in positions) + port["cash_reserve_pct"], 1)
    assert 99.5 <= total_pct <= 100.5
    assert len(port["stress_tests"]) == 4


def test_shock_penalty_reduces_focus_allocation():
    focus, peers = _sample_inputs()
    base = build_paper_portfolio(focus, peers, 72.0, "OUTPERFORM", shock_penalty=0.0)
    shocked = build_paper_portfolio(focus, peers, 72.0, "OUTPERFORM", shock_penalty=0.06)

    base_w = next(p["weight_pct"] for p in base["positions"] if p["is_focus"])
    shocked_w = next(p["weight_pct"] for p in shocked["positions"] if p["is_focus"])
    assert shocked_w < base_w


def test_drawdown_guardrail_scales_high_beta_portfolio():
    focus, peers = _sample_inputs()
    focus["beta"] = 2.2
    for peer in peers:
        peer["beta"] = 2.0
    port = build_paper_portfolio(focus, peers, 82.0, "OUTPERFORM", shock_penalty=0.0)
    assert all(st["within_limit"] for st in port["stress_tests"])