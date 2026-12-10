"""Deterministic INR 10,00,000 paper portfolio allocator with strict risk caps and stress testing."""

from typing import Any

from src.config import RATE_SENSITIVE_SECTORS

TOTAL_CAPITAL_INR = 1_000_000.0
MAX_STOCK_WEIGHT = 0.20
MAX_SECTOR_WEIGHT = 0.35
MAX_DRAWDOWN_PCT = 10.0
MIN_CASH_RESERVE = 0.15


def _target_focus_weight(probability_pct: float, direction: str, shock_penalty: float) -> float:
    """Compute conviction-scaled target weight for the analyzed stock, bounded by risk caps."""
    prob = max(50.0, min(85.0, float(probability_pct)))
    norm_dir = (direction or "NEUTRAL").upper()

    if norm_dir == "OUTPERFORM":
        raw_weight = 0.10 + ((prob - 50.0) / 35.0) * 0.10
    elif norm_dir == "UNDERPERFORM":
        raw_weight = 0.06 - ((prob - 50.0) / 35.0) * 0.04
    else:
        raw_weight = 0.09

    penalized = max(0.02, raw_weight - max(0.0, float(shock_penalty)))
    return min(MAX_STOCK_WEIGHT, round(penalized, 4))


def _allocate_capped_weights(
    focus_metrics: dict[str, Any],
    live_peers: list[dict[str, Any]],
    focus_weight: float,
) -> tuple[list[dict[str, Any]], dict[str, float], list[str]]:
    """Assign focus and diversified peer weights while enforcing 20% stock and 35% sector caps."""
    notes: list[str] = []
    sector_totals: dict[str, float] = {}
    candidates = [
        {
            "ticker": focus_metrics["ticker"],
            "sector": focus_metrics.get("sector") or "Indian Equity",
            "beta": float(focus_metrics.get("beta") or 1.0),
            "price": float(focus_metrics.get("latest_close") or 0.0),
            "target_weight": focus_weight,
            "is_focus": True,
        }
    ]

    for peer in live_peers[:4]:
        peer_beta = max(0.4, float(peer.get("beta") or 1.0))
        inv_beta_target = min(0.16, round(0.14 / peer_beta, 4))
        candidates.append({
            "ticker": peer["ticker"],
            "sector": peer.get("sector") or "Diversified",
            "beta": peer_beta,
            "price": float(peer.get("latest_close") or 0.0),
            "target_weight": inv_beta_target,
            "is_focus": False,
        })

    max_equity_budget = 1.0 - MIN_CASH_RESERVE
    allocated_total = 0.0
    selected: list[dict[str, Any]] = []

    for item in candidates:
        sector = item["sector"]
        sector_room = max(0.0, MAX_SECTOR_WEIGHT - sector_totals.get(sector, 0.0))
        budget_room = max(0.0, max_equity_budget - allocated_total)
        capped = min(item["target_weight"], MAX_STOCK_WEIGHT, sector_room, budget_room)

        if capped < item["target_weight"] - 1e-4:
            if sector_room < item["target_weight"]:
                notes.append(f"Capped {item['ticker']} to keep {sector} exposure within 35% sector limit.")
            elif item["target_weight"] > MAX_STOCK_WEIGHT:
                notes.append(f"Capped {item['ticker']} at 20% single-stock limit.")

        if capped < 0.01:
            continue

        selected.append({**item, "weight": capped})
        sector_totals[sector] = sector_totals.get(sector, 0.0) + capped
        allocated_total += capped

    return selected, sector_totals, notes


def _evaluate_stress_scenarios(
    positions: list[dict[str, Any]],
    focus_sector: str,
) -> list[dict[str, Any]]:
    """Simulate 4 deterministic macro and sector shock scenarios on the paper portfolio."""
    nifty_crash_pct = -sum(p["weight"] * p["beta"] * 10.0 for p in positions)
    rbi_hike_pct = -sum(
        p["weight"] * (5.5 if p["sector"] in RATE_SENSITIVE_SECTORS else 1.8) * p["beta"]
        for p in positions
    )
    sector_shock_pct = -sum(
        p["weight"] * (15.0 if p["sector"] == focus_sector else 2.5)
        for p in positions
    )
    global_risk_off_pct = -sum(p["weight"] * p["beta"] * 8.0 for p in positions)

    scenarios = (
        ("NIFTY -10% Crash", nifty_crash_pct),
        ("RBI +50 bps Hike", rbi_hike_pct),
        (f"{focus_sector} -15% Shock", sector_shock_pct),
        ("Global Risk-Off (-8%)", global_risk_off_pct),
    )

    return [
        {
            "scenario": label,
            "pnl_pct": round(pnl_pct, 2),
            "pnl_inr": round(TOTAL_CAPITAL_INR * (pnl_pct / 100.0)),
            "within_limit": abs(pnl_pct) <= MAX_DRAWDOWN_PCT,
        }
        for label, pnl_pct in scenarios
    ]


def build_paper_portfolio(
    focus_metrics: dict[str, Any],
    live_peers: list[dict[str, Any]],
    probability_pct: float,
    direction: str,
    shock_penalty: float = 0.0,
) -> dict[str, Any]:
    """Construct a deterministic INR 10L paper portfolio enforcing stock, sector, and drawdown caps."""
    focus_sector = focus_metrics.get("sector") or "Indian Equity"
    focus_weight = _target_focus_weight(probability_pct, direction, shock_penalty)
    selected, _, notes = _allocate_capped_weights(focus_metrics, live_peers, focus_weight)

    if shock_penalty > 0:
        notes.append(
            f"Applied -{round(shock_penalty * 100, 1)}% live macro rate-shock reduction on {focus_metrics['ticker']}."
        )

    # Enforce 10% max drawdown guardrail across all 4 stress tests.
    stress_tests = _evaluate_stress_scenarios(selected, focus_sector)
    worst_dd = max((abs(st["pnl_pct"]) for st in stress_tests), default=0.0)
    if worst_dd > MAX_DRAWDOWN_PCT and selected:
        scale = (MAX_DRAWDOWN_PCT - 0.2) / worst_dd
        for item in selected:
            item["weight"] = round(item["weight"] * scale, 4)
        notes.append(
            f"Scaled equity exposure by {round(scale * 100, 1)}% to hold worst-case stress drawdown within {MAX_DRAWDOWN_PCT:.0f}%."
        )
        stress_tests = _evaluate_stress_scenarios(selected, focus_sector)

    positions: list[dict[str, Any]] = []
    sector_exposure_pct: dict[str, float] = {}
    used_pct = 0.0

    for item in selected:
        w_pct = round(item["weight"] * 100.0, 2)
        paper_inr = round(TOTAL_CAPITAL_INR * (w_pct / 100.0))
        price = item["price"]
        shares = int(paper_inr // price) if price > 0 else 0
        used_pct += w_pct
        sector_exposure_pct[item["sector"]] = round(sector_exposure_pct.get(item["sector"], 0.0) + w_pct, 2)
        positions.append({
            "ticker": item["ticker"],
            "sector": item["sector"],
            "weight_pct": w_pct,
            "paper_inr": paper_inr,
            "paper_shares": shares,
            "beta": round(item["beta"], 2),
            "is_focus": item["is_focus"],
        })

    cash_pct = round(max(0.0, 100.0 - used_pct), 2)
    cash_inr = round(TOTAL_CAPITAL_INR * (cash_pct / 100.0))

    return {
        "capital_inr": int(TOTAL_CAPITAL_INR),
        "positions": positions,
        "cash_reserve_pct": cash_pct,
        "cash_reserve_inr": cash_inr,
        "sector_exposure_pct": sector_exposure_pct,
        "guardrail_notes": notes,
        "stress_tests": stress_tests,
    }