"""Typed Pydantic v2 response schemas for SignalDesk API endpoints."""

from typing import Any

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Liveness and server configuration status."""

    status: str
    service: str
    groq_configured: bool


class QuoteItem(BaseModel):
    """Live NSE index or equity quote snapshot."""

    symbol: str
    name: str
    price: float
    change: float
    change_pct: float
    day_high: float = 0.0
    day_low: float = 0.0
    last_date: str = ""


class MarketPulseResponse(BaseModel):
    """Live Indian market indices and top NSE watchlist payload."""

    indices: list[QuoteItem]
    stocks: list[QuoteItem]
    updated_at: str


class AccuracyReport(BaseModel):
    """Audited desk accuracy, citation, backtest, and defense metrics."""

    model_config = ConfigDict(extra="allow")

    overall_desk_accuracy_pct: float
    citation_accuracy_pct: float
    verified_claims_count: int
    blocked_hallucinations_count: int
    total_claims_audited: int
    hallucination_prevention_pct: float
    manipulation_defense_pct: float
    threats_caught_count: int
    historical_backtest: dict[str, Any]


class AnalyzeResponse(BaseModel):
    """Full equity research, firewall, debate, citation, and portfolio response."""

    model_config = ConfigDict(extra="allow")

    phase: str
    metrics: dict[str, Any]
    accuracy: AccuracyReport
    accepted_docs: list[dict[str, Any]]
    quarantined_docs: list[dict[str, Any]]
    security_events: list[dict[str, Any]]
    debate: dict[str, Any]
    portfolio: dict[str, Any]
    baseline_diff: dict[str, Any] | None = None