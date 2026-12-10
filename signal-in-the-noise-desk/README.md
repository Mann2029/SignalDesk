# SignalDesk AI — Autonomous Multi-Model NSE Research Desk

> **Compliance Disclaimer:** For research and educational purposes only. Not SEBI-registered investment advice. Zero real money, zero brokerage connections, and no promised returns—all portfolio outputs are strictly simulated paper trades.

## Overview
**SignalDesk AI** is an autonomous, adversarial-hardened Indian equity research desk built for the **PromptWaves ("Signal in the Noise")** hackathon. It scrapes live Indian market data from public websites, runs a **4-agent multi-model debate** on Groq, verifies every citation deterministically in Python, blocks prompt injections and fake rumours, and builds a stress-tested paper portfolio explained in English, Hindi, and Gujarati (with browser voice playback).

## Multi-Model Agent Architecture (Groq)
| Role | Model Used | Purpose |
| :--- | :--- | :--- |
| **Security Pre-Gate** | Deterministic Regex + `meta-llama/llama-prompt-guard-2-22m` | Strips prompt injections & quarantines unverified rumours before LLM context |
| **Agent 1: Bull Analyst** | `openai/gpt-oss-20b` | Parallel upside thesis grounded in live market/fundamental passages |
| **Agent 2: Bear Analyst** | `qwen/qwen3.8-27b` | Independent model family arguing valuation, volatility, and downside risks |
| **Agent 3: Macro & Sentiment Auditor** | `openai/gpt-oss-safeguard-20b` | Audits RBI/macro regime, hype signals, and missing data |
| **Agent 4: Chief Judge** | `openai/gpt-oss-120b` | Synthesizes verified debate into calibrated 4-week probabilities + EN/HI/GU summaries |

## Live Data Sources (100% Live — Zero Static Data)
- **Yahoo Finance NSE (`yfinance`):** Live `.NS` prices, 1M/3M returns vs. NIFTY 50 (`^NSEI`), live volatility, beta, and company profile.
- **Screener.in:** Live fundamental ratios, pros, and cons scraped directly from company pages.
- **Google News India RSS, Economic Times, & Livemint:** Live company-specific and RBI/NSE market headlines and article snippets.
- **Live Judge Shock URL / Feed Injector:** Judges can paste any live URL or custom feed item and re-run the entire council in real time.

## Key Guardrails & Scoring Coverage
- **Zero Unsourced Claims:** Every claim requires a `source_id` and verbatim `exact_quote` checked by `src/guardrails.py`; mismatches are auto-blocked.
- **Live Market Shock Handling:** Tested against Real Shocks (RBI rate hike), Fake Shocks (unverified fraud rumour quarantined), and Poisoned Documents (prompt injection neutralized).
- **Deterministic Paper Portfolio:** Hard Python caps (20% max single stock, 35% max sector, 10% max drawdown) with 3-scenario stress testing.
- **AI Coding Assistants Disclosure:** AI coding assistants were used to assist with code generation, testing, and documentation during the hackathon.

## Run Locally
```bash
pip install -r requirements.txt
# Add GROQ_API_KEY=... to .env
pytest test/eval_suite.py -v
streamlit run app.py