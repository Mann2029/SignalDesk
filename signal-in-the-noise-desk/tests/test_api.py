"""FastAPI endpoint tests using TestClient with mocked external dependencies."""

from fastapi.testclient import TestClient

import server

client = TestClient(server.app)


def test_health_and_security_headers():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in resp.headers["content-security-policy"]


def test_frontend_and_static_assets_served():
    assert client.get("/").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_market_pulse_endpoint_with_mock(monkeypatch):
    server.MARKET_PULSE_CACHE.clear()
    monkeypatch.setattr(
        server,
        "fetch_real_market_pulse",
        lambda: {
            "indices": [{"symbol": "^NSEI", "name": "NIFTY 50", "price": 24500.0, "change": 110.0, "change_pct": 0.45}],
            "stocks": [{"symbol": "HDFCBANK.NS", "name": "HDFCBANK", "price": 1650.0, "change": 12.0, "change_pct": 0.73}],
            "updated_at": "12:00:00 IST",
        },
    )
    resp = client.get("/api/market-pulse")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["indices"]) == 1
    assert body["stocks"][0]["symbol"] == "HDFCBANK.NS"


def test_analyze_rejects_invalid_ticker_and_bad_upload(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_dummy")

    bad_ticker = client.post("/api/analyze", data={"ticker": "../../etc/passwd"})
    assert bad_ticker.status_code == 400

    bad_file = client.post(
        "/api/analyze",
        data={"ticker": "HDFCBANK.NS"},
        files={"filing_file": ("payload.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_file.status_code == 400


def test_analyze_end_to_end_mocked_pipeline(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_dummy")
    server.BASELINE_CACHE.clear()

    fake_metrics = {
        "ticker": "HDFCBANK.NS",
        "name": "HDFC Bank",
        "sector": "Financial Services",
        "latest_close": 1650.0,
        "ret_1m_pct": 2.5,
        "ret_3m_pct": 6.1,
        "nifty_ret_1m_pct": 1.1,
        "rel_strength_1m_pct": 1.4,
        "ann_vol_pct": 17.2,
        "beta": 1.0,
        "pe_ratio": 19.2,
        "market_cap_cr": 1250000.0,
        "sentiment": {"score": 0.4, "label": "Positive", "positive_signals": 3, "negative_signals": 1},
        "backtest": {"samples": 10, "hits": 7, "directional_accuracy_pct": 70.0, "avg_4w_alpha_pct": 1.2, "window_label": "Mock 6M"},
        "chart": {"dates": ["01 Oct", "01 Nov"], "stock_norm": [100.0, 102.5], "nifty_norm": [100.0, 101.1]},
    }
    fake_docs = [{
        "doc_id": "DOC-MARKET-HDFCBANK",
        "title": "Live NSE Market Data",
        "doc_type": "PRICE",
        "source_domain": "finance.yahoo.com",
        "source_url": "https://finance.yahoo.com/quote/HDFCBANK.NS",
        "corroborated": True,
        "text": "HDFC Bank latest NSE close is INR 1650.00 with 1-month return +2.50%.",
    }]
    fake_peers = [
        {"ticker": "RELIANCE.NS", "sector": "Energy", "beta": 1.0, "latest_close": 2900.0},
        {"ticker": "TCS.NS", "sector": "Technology", "beta": 0.9, "latest_close": 4100.0},
    ]

    monkeypatch.setattr(server, "fetch_live_research_bundle", lambda _t: (fake_metrics, fake_docs, fake_peers))
    monkeypatch.setattr(
        server,
        "run_two_round_debate",
        lambda ticker, acc, quar, key: {
            "abstained": False,
            "judge": {
                "direction": "OUTPERFORM",
                "probability_pct": 66,
                "horizon": "4 weeks",
                "headline_forecast": "66% probability HDFCBANK.NS outperforms NIFTY 50 over 4 weeks",
                "invalidation_trigger": "Close below INR 1520.",
                "thesis_change_reason": "Positive relative momentum.",
                "dissent_summary": "Bear notes NIM pressure.",
                "plain_en": "HDFC Bank has steady momentum.",
                "plain_hi": "एचडीएफसी बैंक में स्थिर गति है।",
                "plain_gu": "એચડીએફસી બેંકમાં સ્થિર ગતિ છે.",
            },
            "round1": [],
            "round2": [],
            "verified_claims": [{"agent": "Bull Analyst", "claim": "Positive return", "passage_id": "DOC-MARKET-HDFCBANK#P1", "exact_quote": "1-month return +2.50%"}],
            "blocked_claims": [],
            "citation_accuracy_pct": 100.0,
            "passage_registry": {},
            "telemetry": {"total_tokens": 900, "cost_usd": 0.0005, "cost_inr": 0.04, "latency_s": 2.1, "agent_models": {"Chief Judge": "openai/gpt-oss-120b"}},
        },
    )

    resp = client.post("/api/analyze", data={"ticker": "HDFCBANK.NS", "use_prompt_guard": "false"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["phase"] == "BASELINE"
    assert body["accuracy"]["citation_accuracy_pct"] == 100.0
    assert body["debate"]["judge"]["direction"] == "OUTPERFORM"