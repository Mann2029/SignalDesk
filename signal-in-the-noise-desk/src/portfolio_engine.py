from typing import Any, Dict, List

PAPER_CAPITAL_INR = 1_000_000  # ₹10,00,000 simulated paper money ONLY
MAX_POSITION_CAP = 0.20        # 20% max single-stock exposure
MAX_SECTOR_CAP = 0.35          # 35% max sector exposure
MAX_DRAWDOWN_CAP = 0.10        # 10% max portfolio drawdown guardrail


def build_paper_portfolio(
    focus_metrics: Dict[str, Any],
    live_peers: List[Dict[str, Any]],
    probability_pct: float,
    direction: str,
    shock_penalty: float = 0.0,
) -> Dict[str, Any]:
    """Deterministic Python portfolio & stress-test engine (zero LLM arithmetic)."""
    if direction == "OUTPERFORM" and probability_pct >= 55:
        raw_w = min(0.24, 0.08 + (probability_pct - 50.0) * 0.006)
    elif direction == "UNDERPERFORM" or probability_pct < 45:
        raw_w = 0.04
    else:
        raw_w = 0.10

    vol_scale = max(0.65, min(1.0, 25.0 / max(float(focus_metrics.get("ann_vol_pct", 24.0)), 15.0)))
    focus_target = max(0.0, raw_w * vol_scale - shock_penalty)

    candidates = [{
        "ticker": focus_metrics["ticker"],
        "sector": focus_metrics["sector"],
        "beta": float(focus_metrics["beta"]),
        "price": float(focus_metrics["latest_close"]),
        "target_weight": focus_target,
        "is_focus": True,
    }]
    for p in live_peers:
        candidates.append({
            "ticker": p["ticker"],
            "sector": p["sector"],
            "beta": float(p["beta"]),
            "price": float(p["latest_close"]),
            "target_weight": min(0.15, round(0.13 / max(float(p["beta"]), 0.7), 4)),
            "is_focus": False,
        })

    positions, notes = [], []
    sector_totals: Dict[str, float] = {}

    for item in candidates:
        w = min(item["target_weight"], MAX_POSITION_CAP)
        if w < item["target_weight"]:
            notes.append(f"{item['ticker']} capped at {MAX_POSITION_CAP*100:.0f}% single-stock limit.")

        cur_s = sector_totals.get(item["sector"], 0.0)
        rem_s = max(0.0, MAX_SECTOR_CAP - cur_s)
        final_w = min(w, rem_s)
        if final_w < w:
            notes.append(f"{item['ticker']} trimmed to keep {item['sector']} within {MAX_SECTOR_CAP*100:.0f}% sector cap.")

        sector_totals[item["sector"]] = cur_s + final_w
        paper_inr = round(PAPER_CAPITAL_INR * final_w)
        qty = int(paper_inr // item["price"]) if item["price"] > 0 else 0
        positions.append({
            "ticker": item["ticker"],
            "sector": item["sector"],
            "weight_pct": round(final_w * 100, 2),
            "paper_inr": paper_inr,
            "paper_shares": qty,
            "beta": item["beta"],
            "is_focus": item["is_focus"],
        })

    invested = sum(p["weight_pct"] for p in positions) / 100.0
    cash_pct = round(max(0.0, 1.0 - invested) * 100, 2)
    cash_inr = round(PAPER_CAPITAL_INR * (cash_pct / 100.0))

    rate_sectors = {"Financial Services", "Banking", "Real Estate", "Consumer Cyclical", "Auto"}
    rate_w = sum(p["weight_pct"] / 100.0 for p in positions if p["sector"] in rate_sectors)
    port_beta = sum((p["weight_pct"] / 100.0) * p["beta"] for p in positions)
    max_sec_w = max(sector_totals.values(), default=0.0)

    stress_tests = [
        {"scenario": "NIFTY 50 -10% Broad Crash", "pnl_pct": round(-10.0 * port_beta, 2)},
        {"scenario": "RBI +50 bps Surprise Rate Hike", "pnl_pct": round(-5.5 * rate_w - 1.2 * (invested - rate_w), 2)},
        {"scenario": "Top Sector -15% Contagion", "pnl_pct": round(-15.0 * max_sec_w, 2)},
        {"scenario": "Global Risk-Off + INR -4% Shock", "pnl_pct": round(-6.5 * port_beta, 2)},
    ]
    for st in stress_tests:
        st["pnl_inr"] = round(PAPER_CAPITAL_INR * (st["pnl_pct"] / 100.0))
        st["within_limit"] = abs(st["pnl_pct"]) <= MAX_DRAWDOWN_CAP * 100.0

    breached = any(not st["within_limit"] for st in stress_tests)
    if breached:
        notes.append("Drawdown stress limit (10%) approached — elevated cash reserve enforced.")

    return {
        "mode": "PAPER_TRADING_ONLY",
        "capital_inr": PAPER_CAPITAL_INR,
        "limits": {"max_position_pct": 20, "max_sector_pct": 35, "max_drawdown_pct": 10},
        "positions": positions,
        "cash_reserve_pct": cash_pct,
        "cash_reserve_inr": cash_inr,
        "sector_exposure_pct": {k: round(v * 100, 2) for k, v in sector_totals.items()},
        "stress_tests": stress_tests,
        "drawdown_breached": breached,
        "guardrail_notes": notes,
    }