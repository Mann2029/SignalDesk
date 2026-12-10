# SignalDesk — Autonomous Indian Equity Research Desk

**Find Signal. Cut Noise.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Groq](https://img.shields.io/badge/Groq-Multi--Model%20Council-F55036)](https://groq.com/)
[![NSE India](https://img.shields.io/badge/Market-NSE%20India%20Live-00B386)](https://www.nseindia.com/)
[![License](https://img.shields.io/badge/Mode-Education%20%26%20Paper%20Trading-F59E0B)](#disclaimer)

SignalDesk is a real-time, multi-agent equity research platform built for the Indian National Stock Exchange (NSE). It ingests live market prices, exchange filings, fundamental ratios, and financial news—screens every document through a two-stage manipulation firewall—runs a structured two-round adversarial debate across independent LLMs, verifies every factual claim verbatim against source passages, and constructs a risk-capped ₹10,00,000 paper portfolio in under 8 seconds.

---

## System Architecture

```mermaid
flowchart LR
    A[Live NSE Data<br/>yfinance · NSE API<br/>Screener.in · News RSS] --> B[2-Stage Quarantine Gate<br/>Prompt Firewall +<br/>Llama Prompt Guard 2 +<br/>Domain Trust Tiers]
    S[Market Shock Lab<br/>News · URL · PDF · Attacks] --> B

    B -->|Quarantined<br/>Rumours / Hype / Injections| Q[Threat Defense Log]
    B -->|Verified Passages<br/>DOC-ID#P1..Pn| C[Round 1: Opening Theses<br/>Bull · Bear · Forensic/Macro]

    C --> D[Round 2: Cross-Examination<br/>Direct Rebuttals]
    D --> E[Deterministic Citation Gate<br/>Verbatim Substring Audit]
    E -->|Blocked Claims| H[Hallucination Ledger]
    E -->|Verified Claims| F[Chief Judge Synthesis<br/>Forecast + EN/HI/GU Brief]

    F --> G[Deterministic Risk Engine<br/>₹10L Paper Portfolio +<br/>4-Scenario Stress Lab]
    G --> UI[SignalDesk UI<br/>Light/Dark · Zoomable Panels · Voice]
```

---

## Core Capabilities

* **Live Indian Market Pulse:** Parallel batch ingestion of live NSE indices (**NIFTY 50**, **SENSEX**, **BANK NIFTY**) and top NSE equities with 3-month relative performance curves, live betas, annualized volatility, and 6-month rolling walk-forward backtests.
* **2-Stage Manipulation Defense:** Screens every external feed, URL, and PDF upload before any LLM sees it—neutralizing hidden prompt injections (Unicode obfuscation, XML/system overrides, ML classification via `llama-prompt-guard-2-22m`) and quarantining uncorroborated Tier-3 rumours and coordinated pump-and-dump hype.
* **Two-Round Adversarial Debate:** Three specialized analysts (Bull, Bear, Forensic & Macro Auditor) generate cited opening theses in parallel, directly cross-examine each other's weakest assumptions in Round 2, and submit only verified evidence to the Chief Judge.
* **Deterministic Passage-Level Grounding:** Every claim must cite an exact passage ID (`DOC-ID#P1`) and verbatim quote. A deterministic Python verification gate strips ungrounded claims before final synthesis and highlights verified quotes in an interactive Source Passage Inspector.
* **Retail-Ready Multilingual Brief + Voice:** Translates institutional verdicts into jargon-free **English**, **Hindi (`हिन्दी`)**, and **Gujarati (`ગુજરાતી`)** summaries with built-in browser voice narration, calibrated 4-week directional probabilities, invalidation triggers, and unresolved analyst dissent.
* **Deterministic ₹10,00,000 Paper Portfolio & Stress Lab:** Pure Python allocation engine using live 3-month NSE betas—strictly enforcing a **20% single-stock cap**, **35% sector cap**, and **10% drawdown guardrail** across four stress scenarios (NIFTY -10%, RBI +50 bps hike, Sector -15%, and Global Risk-Off).
* **Live Market Shock Lab:** Inject breaking macro shocks (e.g., surprise RBI rate hike), fake fraud rumours, poisoned filings, live article URLs, or uploaded PDFs to observe real-time probability shifts, weight adjustments, and quarantine logs.
* **Clean Brokerage-Grade UI:** Light-mode default with instant Dark Mode toggle, lightweight static candlestick backdrop, progressive disclosure (`00 Market` unlocks full scrollable sections `01`–`06` upon analysis), and expandable zoom-in (`⤢`) panels.

---

## Multi-Model Council & Performance Design

All LLM calls use strict JSON Schema decoding and parallel thread orchestration to complete cold runs in **~5–7 seconds** and cached Market Shock re-runs in **~4 seconds** while staying comfortably within Groq free-tier TPM limits.

| Role | Model | Responsibility |
| :--- | :--- | :--- |
| **Prompt Firewall (Stage 2)** | `meta-llama/llama-prompt-guard-2-22m` | Sub-100ms ML prompt-injection detection on external inputs |
| **Bull Analyst** | `openai/gpt-oss-20b` | Evidence-backed upside thesis & Round 2 rebuttal (strict JSON schema) |
| **Bear Analyst** | `qwen/qwen3.8-27b` | Independent downside valuation, volatility & macro risk audit |
| **Forensic & Macro Auditor** | `openai/gpt-oss-120b` / `20b` | Filing scrutiny, RBI/macro regime analysis & sentiment audit |
| **Chief Judge** | `openai/gpt-oss-120b` | Final calibrated 4-week verdict, dissent synthesis & EN/HI/GU briefs |

---

## Quickstart

### 1. Prerequisites
* Python 3.10+
* A free API key from [Groq Console](https://console.groq.com/keys)

### 2. Installation

```bash
git clone [https://github.com/](https://github.com/)<your-username>/signal-in-the-noise-desk.git
cd signal-in-the-noise-desk

python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

python -m pip install -r requirements.txt
```

### 3. Environment Configuration

Create a `.env` file in the project root:

```env
GROQ_API_KEY=gsk_your_actual_groq_api_key_here
```

### 4. Run the Desk

```bash
python server.py
```

Open **`http://localhost:8000`** in your browser.

---

## End-to-End Verification

With `python server.py` running in one terminal, execute the live audit suite in a second terminal to verify live NSE pricing, multi-model disagreement, independent verbatim quote matching, portfolio cap compliance, and all three adversarial Market Shock defenses:

```bash
python test_live_verify.py
```

---

## Project Structure

```text
signal-in-the-noise-desk/
├── server.py               # FastAPI server, async thread offloading, caching & API routes
├── requirements.txt        # Python dependencies
├── test_live_verify.py     # End-to-end live data, debate, citation & shock audit suite
├── .env                    # API credentials (not committed)
├── src/
│   ├── data_engine.py      # Batched yfinance NSE quotes, NSE filings, Screener & News RSS
│   ├── defense.py          # Prompt-injection firewall, Prompt Guard 2 & citation verifier
│   ├── debate_engine.py    # Parallel 2-round multi-model council & Chief Judge synthesis
│   └── portfolio_engine.py # Deterministic ₹10L allocator, risk caps & 4-scenario stress lab
└── static/
    └── index.html          # Lightweight Tailwind + Chart.js UI (Light/Dark, Zoom, Voice)
```

---

## Disclaimer

SignalDesk is built strictly for **educational research and simulated paper-trading workflows**. It is **not** SEBI-registered investment advice, does not execute real orders, and makes no guarantee of financial performance. All backtest figures reflect deterministic historical momentum proxies rather than live trading results.
