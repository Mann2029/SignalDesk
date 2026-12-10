<div align="center">

# SignalDesk — Signal in the Noise Desk

**Find Signal. Cut Noise.**  
*Autonomous multi-agent NSE equity research with a two-stage manipulation firewall, verbatim citation verification, and risk-capped ₹10L paper portfolios.*

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Groq](https://img.shields.io/badge/LLM_Engine-Groq-F55036?style=flat-square)](https://groq.com/)
[![Docker](https://img.shields.io/badge/Docker-Non--Root-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)
[![Vercel](https://img.shields.io/badge/Deploy-Vercel_Container-000000?style=flat-square&logo=vercel&logoColor=white)](https://vercel.com/)
[![WCAG 2.1 AA](https://img.shields.io/badge/Accessibility-WCAG_2.1_AA-008f6b?style=flat-square)](https://www.w3.org/WAI/WCAG21/quickref/)

[Live Demo](https://signal-desk-ten-omega.vercel.app/) · [Health Check][(https://YOUR-VERCEL-URL.vercel.app](https://signal-desk-ten-omega.vercel.app/)/health- 200k) · [Architecture](#architecture) · [Quick Start](#quick-start)

</div>

---

## Overview

**SignalDesk** is a full-stack AI equity research desk engineered for Indian **NSE** equities. Rather than relying on a single unverified LLM prompt, it fetches live market data, exchange filings, financial ratios, and news in parallel, filters adversarial noise before inference, debates each thesis across three distinct open-weight models on Groq, audits every claim verbatim against source passages, and constructs a risk-capped ₹10,00,000 paper portfolio.

### Key Features

- **Live NSE Market Pulse & Ingestion:** Streams NIFTY 50, SENSEX, BANK NIFTY, and top NSE stocks (`yfinance`), NSE corporate filings, Screener.in ratios, and Google News RSS concurrently with thread-safe TTL caching.
- **Two-Stage Manipulation Firewall:** Strips invisible Unicode/BiDi obfuscation, neutralizes prompt injections (regex + Groq Llama Prompt Guard 2), enforces exact subdomain trust tiers (`Tier 1/2/3`), and quarantines unverified rumours or coordinated hype.
- **Parallel 2-Round Multi-Model Debate:** Runs a **Bull Analyst**, **Bear Analyst**, and **Forensic & Macro Auditor** across balanced Groq model buckets (`openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`) for opening arguments and rebuttals, synthesized by a **Chief Judge**.
- **Verbatim Citation & Hallucination Gate:** Chunks verified sources into addressable passages (`DOC-ID#P1..P4`) and deterministically strips any claim whose quote is not found verbatim in its cited passage.
- **6-Month Rolling Walk-Forward Backtest:** Evaluates live 6-month rolling 4-week directional accuracy against NIFTY 50 alongside citation accuracy, hallucination block rate, and firewall telemetry.
- **Risk-Capped ₹10L Paper Portfolio:** Enforces deterministic guardrails — **≤ 20% single stock**, **≤ 35% sector cap**, **≥ 15% cash buffer**, and **≤ 10% worst-case stress drawdown** across 4 macro shock scenarios.
- **Live Market Shock Lab:** Inject breaking RBI macro shocks, fraud rumours, prompt-injection payloads, live article URLs (SSRF-protected), or `.pdf`/`.txt` corporate filings to inspect live thesis and portfolio deltas.
- **Multilingual & Accessible UI:** Plain-language investor briefs in **English**, **हिन्दी**, and **ગુજરાતી** with Web Speech read-aloud, light/dark themes, and WCAG 2.1 AA keyboard navigation.

---

## Architecture

```mermaid
flowchart TD
    A["Live NSE Quotes, Filings, Screener, RSS News + Optional Shock/PDF"] --> B["Two-Stage Manipulation Firewall (src/defense.py)"]
    B -->|"Quarantined Rumours / Hype / Injections"| Q["Defense Audit Log"]
    B -->|"Verified Passages (DOC#P1..P4)"| C["Parallel 2-Round Debate Council (src/debate_engine.py)"]
    C --> C1["Bull Analyst (gpt-oss-20b)"]
    C --> C2["Bear Analyst (qwen3.8-27b)"]
    C --> C3["Forensic & Macro Auditor (gpt-oss-120b)"]
    C1 & C2 & C3 --> D["Verbatim Citation Gate & Compliance Filter"]
    D --> E["Chief Judge Synthesis (gpt-oss-120b)"]
    E --> F["Deterministic ₹10L Paper Portfolio & Stress Tests (src/portfolio_engine.py)"]
    F --> G["Accessible Web Dashboard (static/index.html + app.js)"]
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.11, FastAPI, Uvicorn |
| **AI & Guardrails** | Groq API (`openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `meta-llama/llama-prompt-guard-2-22m`) |
| **Market & Filing Data** | `yfinance`, `pandas`, `numpy`, `requests`, `beautifulsoup4`, `feedparser`, `pypdf` |
| **Frontend** | Semantic HTML5, Tailwind CSS, Chart.js, modular vanilla JavaScript |
| **Container & Deploy** | Hardened non-root Docker (`appuser`), Docker Compose, Vercel Container Runtime |

---

## Repository Structure

```text
signal-in-the-noise-desk/
├── server.py               # FastAPI app, security headers middleware, routes & /static mount
├── src/
│   ├── __init__.py
│   ├── config.py           # Centralized constants, structured logging & thread-safe TTLCache
│   ├── data_engine.py      # Parallel NSE quotes, corporate filings, Screener ratios & 6M backtest
│   ├── defense.py          # Manipulation firewall, SSRF validator, citation gate & compliance filter
│   ├── debate_engine.py    # 2-round multi-model Groq debate council & Chief Judge synthesis
│   └── portfolio_engine.py # Risk-capped ₹10L paper portfolio allocator & macro stress tester
├── static/
│   ├── index.html          # Semantic HTML5 layout with ARIA landmarks & skip-to-content link
│   ├── styles.css          # Theme tokens, high-contrast focus rings & reduced-motion support
│   └── app.js              # Event-delegated controller, focus-trapped zoom modal & Chart.js
├── Dockerfile              # Non-root Python 3.11 slim image (port 8080 + /health check)
├── docker-compose.yml      # Local container orchestration (localhost:8000 -> container:8080)
├── .dockerignore           # Excludes secrets, caches & local environments from image builds
├── vercel.json             # Locks Vercel deployment to the Container runtime
├── requirements.txt        # Lean production Python dependencies
├── .env.example            # Environment variable template
└── README.md
```

---

## Quick Start

### 1. Clone & Configure Environment

```bash
git clone [https://github.com/](https://github.com/)<your-username>/signal-in-the-noise-desk.git
cd signal-in-the-noise-desk
cp .env.example .env
```

Edit `.env` and add your Groq API key:

```env
GROQ_API_KEY=gsk_your_groq_api_key_here
BULL_MODEL=openai/gpt-oss-20b
BEAR_MODEL=qwen/qwen3.8-27b
MACRO_MODEL=openai/gpt-oss-120b
JUDGE_MODEL=openai/gpt-oss-120b
GUARD_MODEL=meta-llama/llama-prompt-guard-2-22m
PORT=8080
```

### 2. Run Locally (Python 3.11)

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
python server.py
```

Open **`http://localhost:8000`** (or **`http://localhost:8080`** when `PORT=8080` is set in `.env`).

### 3. Run with Docker Compose

```bash
docker compose up --build
```

The container runs as non-root user `appuser` on internal port `8080`, mapped to **`http://localhost:8000`**. Verify health at **`http://localhost:8000/health`**.

---

## Deploying to Vercel (Docker + GitHub)

This repository is pre-configured for Vercel's container runtime via `vercel.json` (`{"framework": "container"}`) and the root `Dockerfile`.

1. Import this GitHub repository in **Vercel Dashboard**.
2. Go to **Settings → Environment Variables** and add:
   - `GROQ_API_KEY` = `gsk_...`
   - `PORT` = `8080`
3. Deploy from your default branch and verify `/health` returns:
   ```json
   {"status": "ok", "service": "signaldesk", "groq_configured": true}
   ```

> [!NOTE]
> Setting `PORT=8080` in Vercel ensures HTTP traffic routes cleanly to the non-root `appuser` container without requiring privileged port `80`.

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the SignalDesk web interface (`static/index.html`). |
| `GET` | `/health` | Container liveness and Groq configuration health check. |
| `GET` | `/api/market-pulse` | Returns 60-second cached live quotes for Indian indices and 8 NSE stocks. |
| `POST` | `/api/analyze` | Accepts multipart form data (`ticker`, `use_prompt_guard`, `shock_text`, `shock_domain`, `shock_url`, `shock_corroborated`, optional `filing_file`) and returns the full research, audit, debate, and portfolio payload. |

---

## Security & Accessibility

<details>
<summary><strong>Security Hardening</strong></summary>

- Strict NSE/BSE ticker regex validation and `.pdf`/`.txt` upload type + 2 MB size caps.
- SSRF validator blocking private, loopback, link-local, metadata (`169.254.169.254`), non-global IPs, and embedded URL credentials.
- Exact subdomain trust matching preventing lookalike domain spoofing.
- Security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
- Non-root Docker execution (`appuser`) with built-in `/health` `HEALTHCHECK`.

</details>

<details>
<summary><strong>Accessibility (WCAG 2.1 AA)</strong></summary>

- Decoupled HTML, CSS, and JS with zero inline event handlers.
- Skip-to-content navigation link, semantic landmarks, and `<th scope="col">` data tables.
- Focus-trapped modal zoom view with `Escape` close and focus restoration.
- Screen-reader `aria-live` status announcements, `role="progressbar"` metrics, `aria-pressed` toggles, high-contrast focus outlines, and `prefers-reduced-motion` support.

</details>

---

> [!CAUTION]
> **Educational Disclaimer:** SignalDesk is built strictly for educational equity research and simulated ₹10,00,000 paper trading. All forecasts, scores, and allocations are generated for research demonstration only and do **not** constitute SEBI-registered investment advice.
