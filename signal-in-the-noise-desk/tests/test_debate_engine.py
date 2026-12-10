"""Unit tests for debate JSON parsing, retry timing, abstention, and mocked 2-round orchestration."""

from src import debate_engine
from src.debate_engine import _extract_json, _parse_retry_wait, run_two_round_debate


def test_extract_json_strips_think_blocks_and_fences():
    raw = '<think>internal reasoning</think>\n```json\n{"stance": "BULLISH", "argument": "Strong ROE."}\n```'
    parsed = _extract_json(raw)
    assert parsed["stance"] == "BULLISH"
    assert parsed["argument"] == "Strong ROE."


def test_extract_json_unwraps_single_nested_object():
    parsed = _extract_json('{"verdict": {"direction": "OUTPERFORM", "probability_pct": 66}}')
    assert parsed["direction"] == "OUTPERFORM"
    assert parsed["probability_pct"] == 66


def test_parse_retry_wait_handles_ms_and_seconds():
    assert 0.8 <= _parse_retry_wait("Please try again in 855ms.") <= 1.1
    assert 1.4 <= _parse_retry_wait("Please try again in 1.4s.") <= 1.5


def test_debate_abstains_cleanly_when_zero_verified_passages():
    result = run_two_round_debate("HDFCBANK.NS", accepted_docs=[], quarantined_docs=[{"doc_id": "Q1"}], api_key="test")
    assert result["abstained"] is True
    assert result["judge"]["direction"] == "ABSTAINED"
    assert result["citation_accuracy_pct"] == 100.0


def test_two_round_debate_end_to_end_with_mocked_groq(monkeypatch):
    def fake_call(client, primary_model, prompt, max_tokens=1000):
        usage = {"model": primary_model, "tokens": 250, "cost_usd": 0.0001, "latency_s": 0.2}
        if "CHIEF JUDGE" in prompt:
            return {
                "direction": "OUTPERFORM",
                "probability_pct": 68,
                "horizon": "4 weeks",
                "headline_forecast": "68% probability HDFCBANK.NS outperforms NIFTY 50.",
                "invalidation_trigger": "Close below INR 1520.",
                "thesis_change_reason": "Positive 1M relative momentum.",
                "dissent_summary": "Bear notes rate sensitivity.",
                "plain_en": "HDFC Bank shows steady momentum with moderate rate risk.",
                "plain_hi": "एचडीएफसी बैंक में स्थिर गति है।",
                "plain_gu": "એચડીએફસી બેંકમાં સ્થિર ગતિ છે.",
            }, usage
        if "Round 2 Rebuttal" in prompt:
            return {
                "target_agent": "Bear Analyst",
                "rebuttal": "Momentum remains constructive.",
                "claims": [{
                    "claim": "Positive 1M return",
                    "passage_id": "DOC-M#P1",
                    "exact_quote": "1-month return is +2.50%",
                }],
            }, usage
        return {
            "stance": "BULLISH",
            "argument": "Constructive 1M relative strength.",
            "claims": [{
                "claim": "Latest NSE close verified",
                "passage_id": "DOC-M#P1",
                "exact_quote": "latest NSE close is INR 1650.00",
            }],
        }, usage

    monkeypatch.setattr(debate_engine, "_call_groq_fast", fake_call)
    accepted = [{
        "doc_id": "DOC-M",
        "title": "Market Data",
        "doc_type": "PRICE",
        "source_domain": "finance.yahoo.com",
        "source_url": "https://finance.yahoo.com/quote/HDFCBANK.NS",
        "passages": [{
            "passage_id": "DOC-M#P1",
            "text": "HDFC Bank latest NSE close is INR 1650.00 and 1-month return is +2.50%.",
        }],
    }]

    res = run_two_round_debate("HDFCBANK.NS", accepted, [], "gsk_test_dummy")
    assert res["abstained"] is False
    assert len(res["round1"]) == 3
    assert len(res["round2"]) == 3
    assert res["citation_accuracy_pct"] == 100.0
    assert res["judge"]["direction"] == "OUTPERFORM"
    assert res["telemetry"]["total_tokens"] == 1750