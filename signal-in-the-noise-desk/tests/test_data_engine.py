"""Unit tests for ticker validation, sentiment scoring, backtesting, and filing parsing."""

import math

import pandas as pd
import pytest

from src.data_engine import (
    compute_historical_backtest_accuracy,
    compute_sentiment,
    normalize_ticker,
    parse_uploaded_filing,
    safe_float,
)


def test_normalize_ticker_formats_and_rejects_traversal():
    assert normalize_ticker("hdfcbank") == "HDFCBANK.NS"
    assert normalize_ticker("TCS.NS") == "TCS.NS"
    assert normalize_ticker("RELIANCE.BO") == "RELIANCE.BO"
    for bad in ("", "../../etc/passwd", "HDFC;DROP TABLE", "A" * 30):
        with pytest.raises(ValueError):
            normalize_ticker(bad)


def test_safe_float_handles_nan_inf_and_invalid_values():
    assert safe_float("123.45") == 123.45
    assert safe_float(float("nan"), 1.0) == 1.0
    assert safe_float(float("inf"), 0.0) == 0.0
    assert safe_float("not-a-number", 5.0) == 5.0
    assert not math.isnan(safe_float(None))


def test_compute_sentiment_distinguishes_polarities():
    pos = compute_sentiment(["Strong profit growth beat estimates with healthy margin expansion."])
    neg = compute_sentiment(["Earnings miss and debt pressure triggered downgrade warning."])
    assert pos["label"] == "Positive"
    assert neg["label"] == "Negative"


def test_historical_backtest_computes_rolling_hit_rate():
    dates = pd.date_range("2026-01-01", periods=75, freq="B")
    stock = pd.Series([100.0 + i * 0.8 for i in range(75)], index=dates)
    nifty = pd.Series([100.0 + i * 0.3 for i in range(75)], index=dates)
    bt = compute_historical_backtest_accuracy(stock, nifty)
    assert bt["samples"] > 0
    assert bt["directional_accuracy_pct"] == 100.0
    assert bt["avg_4w_alpha_pct"] > 0


def test_parse_uploaded_txt_filing_sanitizes_filename():
    doc = parse_uploaded_filing("../secret/q3_results.txt", b"Revenue grew 14% YoY.")
    assert doc["doc_id"] == "DOC-FILING-UPLOAD"
    assert "q3_results.txt" in doc["title"]
    assert ".." not in doc["title"]
    assert "Revenue grew 14%" in doc["text"]