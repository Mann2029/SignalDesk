"""Live NSE market data, corporate filings, Screener fundamentals, and news ingestion."""

import io
import math
import os
import re
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus, urlparse

import feedparser
import numpy as np
import pandas as pd
import requests
import yfinance as yf
from bs4 import BeautifulSoup
from pypdf import PdfReader

from src.config import (
    HTTP_HEADERS,
    LIVE_INDICES,
    LIVE_WATCHLIST,
    MAX_URL_RESPONSE_BYTES,
    PEER_SECTORS,
    TTLCache,
    get_logger,
)
from src.defense import validate_public_url

warnings.filterwarnings("ignore", module=r"yfinance\..*")

logger = get_logger(__name__)

POS_WORDS = frozenset({
    "growth", "profit", "beat", "surge", "strong", "expansion", "upgrade",
    "dividend", "record", "outperform", "healthy", "margin", "order", "win",
})
NEG_WORDS = frozenset({
    "loss", "decline", "drop", "miss", "downgrade", "debt", "penalty", "probe",
    "weak", "pressure", "hike", "slowdown", "risk", "fall", "cut", "warning",
})

TICKER_RE = re.compile(r"^[A-Z0-9._-]{1,20}$")
BUNDLE_CACHE: TTLCache[tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]] = TTLCache(
    ttl_seconds=90.0,
    max_entries=32,
)
MARKET_DATA_ERRORS = (requests.RequestException, ValueError, KeyError, OSError, RuntimeError)


def normalize_ticker(raw_ticker: str) -> str:
    """Validate and normalize an NSE/BSE ticker symbol."""
    cleaned = (raw_ticker or "").strip().upper()
    if not cleaned or not TICKER_RE.match(cleaned):
        raise ValueError("Invalid stock symbol format. Use NSE symbols like HDFCBANK.NS or TCS.NS.")
    if not cleaned.endswith((".NS", ".BO")):
        cleaned += ".NS"
    return cleaned


def safe_float(val: Any, default: float = 0.0) -> float:
    """Convert a value to a finite float, returning `default` on NaN/Inf/error."""
    try:
        num = float(val)
        return default if (math.isnan(num) or math.isinf(num)) else num
    except (TypeError, ValueError):
        return default


def _normalize_index(series: pd.Series) -> pd.Series:
    cleaned = series.dropna().copy()
    if getattr(cleaned.index, "tz", None) is not None:
        cleaned.index = cleaned.index.tz_localize(None)
    cleaned.index = cleaned.index.normalize()
    return cleaned[~cleaned.index.duplicated(keep="last")]


def _extract_symbol_df(batch_df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Extract a single ticker's OHLCV frame from a batched `yf.download` DataFrame."""
    if batch_df is None or batch_df.empty:
        return pd.DataFrame()
    if isinstance(batch_df.columns, pd.MultiIndex):
        lvl0 = batch_df.columns.get_level_values(0)
        lvl1 = batch_df.columns.get_level_values(1)
        if symbol in lvl0:
            return batch_df[symbol].dropna(how="all")
        if symbol in lvl1:
            return batch_df.xs(symbol, axis=1, level=1).dropna(how="all")
        return pd.DataFrame()
    return batch_df.dropna(how="all")


def _parse_quote_row(batch: pd.DataFrame, sym: str, label: str = "") -> dict[str, Any]:
    """Parse latest price, change, and intraday range for a single symbol."""
    frame = _extract_symbol_df(batch, sym)
    if frame.empty or "Close" not in frame:
        return {}
    closes = frame["Close"].dropna()
    if closes.empty:
        return {}
    last_p = safe_float(closes.iloc[-1])
    prev_p = safe_float(closes.iloc[-2], last_p) if len(closes) >= 2 else last_p
    chg = last_p - prev_p
    chg_pct = ((chg / prev_p) * 100.0) if prev_p > 0 else 0.0
    highs = frame["High"].dropna() if "High" in frame else pd.Series(dtype=float)
    lows = frame["Low"].dropna() if "Low" in frame else pd.Series(dtype=float)
    return {
        "symbol": sym,
        "name": label or sym.replace(".NS", ""),
        "price": round(last_p, 2),
        "change": round(chg, 2),
        "change_pct": round(chg_pct, 2),
        "day_high": round(safe_float(highs.iloc[-1], last_p) if not highs.empty else last_p, 2),
        "day_low": round(safe_float(lows.iloc[-1], last_p) if not lows.empty else last_p, 2),
        "last_date": str(closes.index[-1])[:10],
    }


def fetch_real_market_pulse() -> dict[str, Any]:
    """Fetch live Indian indices and top NSE stocks in a single batched download."""
    all_symbols = [s for s, _ in LIVE_INDICES] + list(LIVE_WATCHLIST)
    try:
        batch = yf.download(
            tickers=all_symbols,
            period="5d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=False,
            timeout=6,
        )
    except MARKET_DATA_ERRORS as exc:
        logger.warning("Batched market pulse download failed: %s", exc)
        batch = pd.DataFrame()

    indices = [q for sym, name in LIVE_INDICES if (q := _parse_quote_row(batch, sym, name))]
    stocks = [q for sym in LIVE_WATCHLIST if (q := _parse_quote_row(batch, sym))]
    return {
        "indices": indices,
        "stocks": stocks,
        "updated_at": datetime.now().strftime("%H:%M:%S IST"),
    }


def compute_historical_backtest_accuracy(stock_close: pd.Series, nifty_close: pd.Series) -> dict[str, Any]:
    """Compute a 6-month rolling 4-week walk-forward directional momentum backtest vs NIFTY 50."""
    fallback = {
        "samples": 0,
        "hits": 0,
        "directional_accuracy_pct": 0.0,
        "avg_4w_alpha_pct": 0.0,
        "window_label": "Insufficient 6M history",
    }
    try:
        frame = stock_close.to_frame("s").join(nifty_close.to_frame("m"), how="inner").dropna()
        if len(frame) < 55:
            return fallback
        hits = 0
        total = 0
        alphas: list[float] = []
        for idx in range(20, len(frame) - 20, 5):
            past_s = (frame["s"].iloc[idx] / frame["s"].iloc[idx - 20]) - 1.0
            past_m = (frame["m"].iloc[idx] / frame["m"].iloc[idx - 20]) - 1.0
            fut_s = (frame["s"].iloc[idx + 20] / frame["s"].iloc[idx]) - 1.0
            fut_m = (frame["m"].iloc[idx + 20] / frame["m"].iloc[idx]) - 1.0
            if (past_s >= past_m) == (fut_s >= fut_m):
                hits += 1
            total += 1
            alphas.append((fut_s - fut_m) * 100.0)
        acc = round((hits / total) * 100.0, 1) if total else 0.0
        return {
            "samples": total,
            "hits": hits,
            "directional_accuracy_pct": acc,
            "avg_4w_alpha_pct": round(safe_float(np.mean(alphas)), 2) if alphas else 0.0,
            "window_label": f"Live 6M Rolling 4W Walk-Forward ({hits}/{total})",
        }
    except (ValueError, KeyError, ZeroDivisionError, IndexError) as exc:
        logger.warning("Backtest computation failed: %s", exc)
        return fallback


def compute_sentiment(texts: list[str]) -> dict[str, Any]:
    """Score headline and filing polarity using a deterministic financial lexicon."""
    pos_hits = 0
    neg_hits = 0
    for text in texts:
        words = re.findall(r"[a-z]+", (text or "").lower())
        pos_hits += sum(1 for w in words if w in POS_WORDS)
        neg_hits += sum(1 for w in words if w in NEG_WORDS)
    total = pos_hits + neg_hits
    score = round((pos_hits - neg_hits) / total, 2) if total else 0.0
    label = "Positive" if score > 0.15 else ("Negative" if score < -0.15 else "Neutral / Mixed")
    return {"score": score, "label": label, "positive_signals": pos_hits, "negative_signals": neg_hits}


def parse_uploaded_filing(filename: str, content_bytes: bytes) -> dict[str, Any]:
    """Extract text from an uploaded PDF or TXT corporate filing."""
    safe_name = os.path.basename(filename or "filing.txt")
    if safe_name.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(content_bytes))
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:6])
    else:
        text = content_bytes.decode("utf-8", errors="ignore")
    return {
        "doc_id": "DOC-FILING-UPLOAD",
        "title": f"Uploaded Filing: {safe_name}",
        "doc_type": "FILING",
        "source_domain": "nseindia.com",
        "source_url": "",
        "corroborated": True,
        "text": text[:2400],
    }


def fetch_live_url(url: str) -> tuple[str, str]:
    """Fetch and parse text from a validated public article URL with SSRF and size guards."""
    safe_url = validate_public_url(url)
    domain = urlparse(safe_url).netloc.replace("www.", "").lower() or "external-web"
    resp = requests.get(safe_url, headers=HTTP_HEADERS, timeout=4, stream=True)
    resp.raise_for_status()

    raw_chunks: list[bytes] = []
    total_bytes = 0
    for chunk in resp.iter_content(chunk_size=16384):
        total_bytes += len(chunk)
        if total_bytes > MAX_URL_RESPONSE_BYTES:
            break
        raw_chunks.append(chunk)

    html = b"".join(raw_chunks).decode(resp.encoding or "utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 35]
    text = " ".join(paras)[:1600] or soup.get_text(" ", strip=True)[:1600]
    return domain, text


def fetch_nse_corporate_filings(symbol: str) -> list[dict[str, Any]]:
    """Fetch recent corporate announcements directly from NSE India's public API."""
    clean_sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    docs: list[dict[str, Any]] = []
    try:
        sess = requests.Session()
        sess.headers.update(HTTP_HEADERS)
        sess.get("https://www.nseindia.com", timeout=2.0)
        url = f"https://www.nseindia.com/api/corporate-announcements?index=equities&symbol={clean_sym}"
        resp = sess.get(url, timeout=2.2)
        if resp.status_code == 200:
            for idx, item in enumerate(resp.json()[:2], start=1):
                desc = item.get("desc") or "Corporate Filing"
                att = item.get("attchmntText") or ""
                dt = item.get("an_dt") or ""
                pdf_link = item.get("attchmntFile") or ""
                docs.append({
                    "doc_id": f"DOC-NSE-FILING-{idx:02d}",
                    "title": f"NSE Filing: {desc[:60]}",
                    "doc_type": "FILING",
                    "source_domain": "nseindia.com",
                    "source_url": pdf_link or f"https://www.nseindia.com/get-quotes/equity?symbol={clean_sym}",
                    "corroborated": True,
                    "text": f"NSE Exchange Filing ({dt}) for {clean_sym} — {desc}. {att}".strip()[:500],
                })
    except (requests.RequestException, ValueError) as exc:
        logger.debug("NSE corporate filing API unavailable for %s: %s", clean_sym, exc)
    return docs


def scrape_screener_filing_ratios(symbol: str) -> list[dict[str, Any]]:
    """Scrape live financial ratios and strengths/risks from Screener.in."""
    clean_sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    url = f"https://www.screener.in/company/{clean_sym}/consolidated/"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=2.8)
        if resp.status_code != 200:
            url = f"https://www.screener.in/company/{clean_sym}/"
            resp = requests.get(url, headers=HTTP_HEADERS, timeout=2.2)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        ratios = [
            f"{n.get_text(strip=True)}: {v.get_text(strip=True)}"
            for li in soup.select("#top-ratios li")
            if (n := li.select_one(".name")) and (v := li.select_one(".number"))
        ]
        pros = [li.get_text(" ", strip=True) for li in soup.select(".pros li")[:2]]
        cons = [li.get_text(" ", strip=True) for li in soup.select(".cons li")[:2]]
        if not ratios and not pros:
            return []
        body = f"Screener.in live ratios for {clean_sym}: " + "; ".join(ratios[:8]) + "."
        if pros:
            body += " Strengths: " + " | ".join(pros) + "."
        if cons:
            body += " Risks: " + " | ".join(cons) + "."
        return [{
            "doc_id": f"DOC-SCREENER-{clean_sym}",
            "title": f"Screener.in Live Financials ({clean_sym})",
            "doc_type": "FILING",
            "source_domain": "screener.in",
            "source_url": url,
            "corroborated": True,
            "text": body,
        }]
    except requests.RequestException as exc:
        logger.debug("Screener fetch skipped for %s: %s", clean_sym, exc)
        return []


def fetch_live_news(symbol: str, max_items: int = 3) -> list[dict[str, Any]]:
    """Fetch recent Indian market news headlines via Google News RSS."""
    docs: list[dict[str, Any]] = []
    sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    rss_url = f"https://news.google.com/rss/search?q={quote_plus(f'{sym} NSE stock India')}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        resp = requests.get(rss_url, headers=HTTP_HEADERS, timeout=2.5)
        parsed = feedparser.parse(resp.text)
        seen: set[str] = set()
        for entry in parsed.entries[:8]:
            title = getattr(entry, "title", "").strip()
            link = getattr(entry, "link", "").strip()
            if not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            src = getattr(entry, "source", None)
            href = src.get("href", "") if isinstance(src, dict) else ""
            domain = urlparse(href or link).netloc.replace("www.", "").lower() or "news.google.com"
            snippet = BeautifulSoup(getattr(entry, "summary", ""), "html.parser").get_text(" ", strip=True)[:240]
            docs.append({
                "doc_id": f"DOC-NEWS-{len(docs) + 1:02d}",
                "title": title[:85],
                "doc_type": "NEWS",
                "source_domain": domain,
                "source_url": link,
                "corroborated": True,
                "text": f"[{domain}] {title}. {snippet}",
            })
            if len(docs) >= max_items:
                break
    except requests.RequestException as exc:
        logger.debug("News RSS unavailable for %s: %s", sym, exc)
    return docs


def _compute_peer_metrics(
    batch_6m: pd.DataFrame,
    peer_syms: list[str],
    n_close_6m: pd.Series,
) -> list[dict[str, Any]]:
    """Calculate live 3-month beta and latest price for benchmark peer stocks."""
    peers: list[dict[str, Any]] = []
    n_ret = n_close_6m.tail(63).pct_change().dropna() if not n_close_6m.empty else pd.Series(dtype=float)
    for p_sym in peer_syms:
        pdf = _extract_symbol_df(batch_6m, p_sym)
        if pdf.empty or "Close" not in pdf:
            continue
        p_close = _normalize_index(pdf["Close"]).tail(63)
        if p_close.empty:
            continue
        p_beta = 1.0
        if not n_ret.empty:
            aligned = p_close.pct_change().dropna().to_frame("s").join(n_ret.to_frame("m"), how="inner").dropna()
            if len(aligned) > 10 and safe_float(aligned["m"].var()) > 0:
                p_beta = float(np.clip(safe_float(aligned["s"].cov(aligned["m"]) / aligned["m"].var(), 1.0), 0.4, 2.0))
        peers.append({
            "ticker": p_sym,
            "sector": PEER_SECTORS.get(p_sym, "Diversified"),
            "beta": round(p_beta, 2),
            "latest_close": round(safe_float(p_close.iloc[-1]), 2),
        })
    return peers


def _compute_return_stats(s_close_3m: pd.Series, n_close_3m: pd.Series | None) -> dict[str, float]:
    """Compute 1M/3M returns, annualized volatility, and 3M beta vs NIFTY 50."""
    close = safe_float(s_close_3m.iloc[-1])
    prev_1m = safe_float(s_close_3m.iloc[-21], close) if len(s_close_3m) >= 21 else safe_float(s_close_3m.iloc[0], close)
    first_3m = safe_float(s_close_3m.iloc[0], close)
    ret_1m = ((close / prev_1m) - 1.0) * 100.0 if prev_1m > 0 else 0.0
    ret_3m = ((close / first_3m) - 1.0) * 100.0 if first_3m > 0 else 0.0

    s_ret = s_close_3m.pct_change().dropna()
    ann_vol = safe_float(s_ret.std() * np.sqrt(252) * 100.0, 20.0) if len(s_ret) > 5 else 20.0

    nifty_ret_1m = 0.0
    beta = 1.0
    if n_close_3m is not None and not n_close_3m.dropna().empty:
        n_clean = n_close_3m.dropna()
        if len(n_clean) >= 21:
            n_last = safe_float(n_clean.iloc[-1])
            n_prev = safe_float(n_clean.iloc[-21], n_last)
            nifty_ret_1m = ((n_last / n_prev) - 1.0) * 100.0 if n_prev > 0 else 0.0
        aligned = s_ret.to_frame("s").join(n_clean.pct_change().dropna().to_frame("m"), how="inner").dropna()
        if len(aligned) > 10 and safe_float(aligned["m"].var()) > 0:
            beta = float(np.clip(safe_float(aligned["s"].cov(aligned["m"]) / aligned["m"].var(), 1.0), 0.35, 2.2))

    return {
        "close": close,
        "ret_1m": ret_1m,
        "ret_3m": ret_3m,
        "nifty_ret_1m": nifty_ret_1m,
        "ann_vol": ann_vol,
        "beta": beta,
    }


def _compute_chart_series(s_close_3m: pd.Series, n_close_3m: pd.Series | None) -> dict[str, list[Any]]:
    """Normalize 3-month stock and NIFTY 50 series to base 100 for charting."""
    s_base = safe_float(s_close_3m.iloc[0], 1.0) or 1.0
    dates = [d.strftime("%d %b") for d in s_close_3m.index]
    stock_norm = [round((safe_float(v, s_base) / s_base) * 100.0, 2) for v in s_close_3m]
    if n_close_3m is not None and not n_close_3m.dropna().empty:
        n_base = safe_float(n_close_3m.dropna().iloc[0], 1.0) or 1.0
        nifty_norm = [round((safe_float(v, n_base) / n_base) * 100.0, 2) for v in n_close_3m.fillna(n_base)]
    else:
        nifty_norm = [100.0 for _ in stock_norm]
    return {"dates": dates, "stock_norm": stock_norm, "nifty_norm": nifty_norm}


def _build_core_documents(
    norm_ticker: str,
    name: str,
    sector: str,
    stats: dict[str, float],
    info: dict[str, Any],
    pe: float | None,
    mcap_cr: float | None,
) -> list[dict[str, Any]]:
    """Build baseline market-price and company-profile evidence documents."""
    short_sym = norm_ticker.replace(".NS", "")
    yf_url = f"https://finance.yahoo.com/quote/{norm_ticker}"
    rel_strength = stats["ret_1m"] - stats["nifty_ret_1m"]
    return [
        {
            "doc_id": f"DOC-MARKET-{short_sym}",
            "title": f"Live NSE Market Data ({norm_ticker})",
            "doc_type": "PRICE",
            "source_domain": "finance.yahoo.com",
            "source_url": yf_url,
            "corroborated": True,
            "text": (
                f"{name} ({norm_ticker}, Sector: {sector}) latest NSE close is INR {stats['close']:.2f}. "
                f"1-month return is {stats['ret_1m']:+.2f}% compared to NIFTY 50 return of {stats['nifty_ret_1m']:+.2f}% "
                f"(relative strength {rel_strength:+.2f}%). 3-month return is {stats['ret_3m']:+.2f}%. "
                f"Annualized volatility is {stats['ann_vol']:.2f}% and live 3-month beta vs NIFTY 50 is {stats['beta']:.2f}."
            ),
        },
        {
            "doc_id": f"DOC-PROFILE-{short_sym}",
            "title": f"Company Filing Profile ({norm_ticker})",
            "doc_type": "FILING",
            "source_domain": "finance.yahoo.com",
            "source_url": yf_url,
            "corroborated": True,
            "text": (
                f"Valuation for {norm_ticker}: Trailing P/E is {pe if pe is not None else 'N/A'}, "
                f"Market Cap is {f'INR {mcap_cr} Cr' if mcap_cr else 'N/A'}. "
                f"Summary: {(info.get('longBusinessSummary') or 'NSE listed Indian corporation.')[:280]}"
            ),
        },
    ]


def _fetch_sources_parallel(
    norm_ticker: str,
    batch_syms: list[str],
) -> tuple[pd.DataFrame, dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch price history, ticker info, NSE filings, Screener ratios, and RSS news in parallel."""

    def _dl_prices() -> pd.DataFrame:
        return yf.download(
            tickers=batch_syms,
            period="6mo",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=False,
            timeout=6,
        )

    def _get_info() -> dict[str, Any]:
        try:
            return yf.Ticker(norm_ticker).info or {}
        except MARKET_DATA_ERRORS as exc:
            logger.debug("Ticker info lookup fallback for %s: %s", norm_ticker, exc)
            return {}

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_prices = pool.submit(_dl_prices)
        f_info = pool.submit(_get_info)
        f_filings = pool.submit(fetch_nse_corporate_filings, norm_ticker)
        f_screener = pool.submit(scrape_screener_filing_ratios, norm_ticker)
        f_news = pool.submit(fetch_live_news, norm_ticker, 3)
        return f_prices.result(), f_info.result(), f_filings.result(), f_screener.result(), f_news.result()


def fetch_live_research_bundle(ticker: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch live NSE market data, filings, Screener ratios, news, and peers in parallel."""
    norm_ticker = normalize_ticker(ticker)
    cached = BUNDLE_CACHE.get(norm_ticker)
    if cached:
        return cached[0], list(cached[1]), list(cached[2])

    peer_syms = [p for p in LIVE_WATCHLIST if p != norm_ticker][:4]
    batch_syms = list(dict.fromkeys([norm_ticker, "^NSEI", *peer_syms]))
    batch_6m, info, filing_docs, screener_docs, news_docs = _fetch_sources_parallel(norm_ticker, batch_syms)

    hist_df = _extract_symbol_df(batch_6m, norm_ticker)
    if hist_df.empty or "Close" not in hist_df:
        raise ValueError(f"No live NSE data returned for '{norm_ticker}'. Try HDFCBANK.NS, RELIANCE.NS, or TCS.NS.")

    nifty_df = _extract_symbol_df(batch_6m, "^NSEI")
    s_close_6m = _normalize_index(hist_df["Close"])
    n_close_6m = _normalize_index(nifty_df["Close"]) if (not nifty_df.empty and "Close" in nifty_df) else s_close_6m * 0.0
    s_close_3m = s_close_6m.tail(63)
    n_close_3m = n_close_6m.reindex(s_close_3m.index).ffill().bfill() if not n_close_6m.empty else None

    name = info.get("longName") or info.get("shortName") or norm_ticker.replace(".NS", "")
    sector = info.get("sector") or PEER_SECTORS.get(norm_ticker, "Indian Equity")
    stats = _compute_return_stats(s_close_3m, n_close_3m)

    pe_raw = info.get("trailingPE")
    pe = round(safe_float(pe_raw), 2) if isinstance(pe_raw, (int, float)) and not math.isnan(pe_raw) and not math.isinf(pe_raw) else None
    mcap_raw = info.get("marketCap")
    mcap_cr = round(safe_float(mcap_raw) / 1e7, 1) if isinstance(mcap_raw, (int, float)) and safe_float(mcap_raw) > 0 else None

    docs = [
        *_build_core_documents(norm_ticker, name, sector, stats, info, pe, mcap_cr),
        *filing_docs,
        *screener_docs,
        *news_docs,
    ]
    metrics = {
        "ticker": norm_ticker,
        "name": name,
        "sector": sector,
        "latest_close": round(stats["close"], 2),
        "ret_1m_pct": round(stats["ret_1m"], 2),
        "ret_3m_pct": round(stats["ret_3m"], 2),
        "nifty_ret_1m_pct": round(stats["nifty_ret_1m"], 2),
        "rel_strength_1m_pct": round(stats["ret_1m"] - stats["nifty_ret_1m"], 2),
        "ann_vol_pct": round(stats["ann_vol"], 2),
        "beta": round(stats["beta"], 2),
        "pe_ratio": pe,
        "market_cap_cr": mcap_cr,
        "sentiment": compute_sentiment([d["text"] for d in docs]),
        "backtest": compute_historical_backtest_accuracy(s_close_6m, n_close_6m),
        "chart": _compute_chart_series(s_close_3m, n_close_3m),
    }

    peers = _compute_peer_metrics(batch_6m, peer_syms, n_close_6m)
    BUNDLE_CACHE.set(norm_ticker, (metrics, list(docs), list(peers)))
    return metrics, docs, peers