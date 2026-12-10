import io
import math
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Tuple
from urllib.parse import quote_plus, urlparse

warnings.filterwarnings("ignore")

import feedparser
import numpy as np
import pandas as pd
import requests
import yfinance as yf
from bs4 import BeautifulSoup
from pypdf import PdfReader

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

LIVE_INDICES = [
    ("^NSEI", "NIFTY 50"),
    ("^BSESN", "SENSEX"),
    ("^NSEBANK", "BANK NIFTY"),
]

LIVE_WATCHLIST = [
    "HDFCBANK.NS",
    "RELIANCE.NS",
    "TCS.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "BHARTIARTL.NS",
    "ITC.NS",
    "SBIN.NS",
]

PEER_SECTORS = {
    "HDFCBANK.NS": "Financial Services",
    "ICICIBANK.NS": "Financial Services",
    "SBIN.NS": "Financial Services",
    "RELIANCE.NS": "Energy",
    "TCS.NS": "Technology",
    "INFY.NS": "Technology",
    "BHARTIARTL.NS": "Communication Services",
    "ITC.NS": "Consumer Defensive",
}

POS_WORDS = {
    "growth", "profit", "beat", "surge", "strong", "expansion", "upgrade",
    "dividend", "record", "outperform", "healthy", "margin", "order", "win",
}
NEG_WORDS = {
    "loss", "decline", "drop", "miss", "downgrade", "debt", "penalty", "probe",
    "weak", "pressure", "hike", "slowdown", "risk", "fall", "cut", "warning",
}

# 90-second live bundle cache so Market Shock re-runs skip redundant scraping (~0.05s data time)
BUNDLE_CACHE: Dict[str, Tuple[float, Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]] = {}


def safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def _normalize_index(series):
    s = series.dropna().copy()
    if getattr(s.index, "tz", None) is not None:
        s.index = s.index.tz_localize(None)
    s.index = s.index.normalize()
    return s[~s.index.duplicated(keep="last")]


def _extract_symbol_df(batch_df: pd.DataFrame, symbol: str) -> pd.DataFrame:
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


def fetch_real_market_pulse() -> Dict[str, Any]:
    all_symbols = [s for s, _ in LIVE_INDICES] + LIVE_WATCHLIST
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
    except Exception:
        batch = pd.DataFrame()

    def _parse(sym: str, label: str = "") -> Dict[str, Any]:
        df = _extract_symbol_df(batch, sym)
        if df.empty or "Close" not in df:
            return {}
        closes = df["Close"].dropna()
        if closes.empty:
            return {}
        last_p = safe_float(closes.iloc[-1])
        prev_p = safe_float(closes.iloc[-2], last_p) if len(closes) >= 2 else last_p
        chg = last_p - prev_p
        chg_pct = ((chg / prev_p) * 100.0) if prev_p > 0 else 0.0
        day_high = safe_float(df["High"].dropna().iloc[-1], last_p) if "High" in df and not df["High"].dropna().empty else last_p
        day_low = safe_float(df["Low"].dropna().iloc[-1], last_p) if "Low" in df and not df["Low"].dropna().empty else last_p
        return {
            "symbol": sym,
            "name": label or sym.replace(".NS", ""),
            "price": round(last_p, 2),
            "change": round(chg, 2),
            "change_pct": round(chg_pct, 2),
            "day_high": round(day_high, 2),
            "day_low": round(day_low, 2),
            "last_date": str(closes.index[-1])[:10],
        }

    indices = [q for sym, name in LIVE_INDICES if (q := _parse(sym, name))]
    stocks = [q for sym in LIVE_WATCHLIST if (q := _parse(sym))]
    return {
        "indices": indices,
        "stocks": stocks,
        "updated_at": datetime.now().strftime("%H:%M:%S IST"),
    }


def compute_historical_backtest_accuracy(stock_close, nifty_close) -> Dict[str, Any]:
    try:
        df = stock_close.to_frame("s").join(nifty_close.to_frame("m"), how="inner").dropna()
        if len(df) < 55:
            return {"samples": 0, "hits": 0, "directional_accuracy_pct": 0.0, "avg_4w_alpha_pct": 0.0, "window_label": "Insufficient 6M history"}
        hits, total, alphas = 0, 0, []
        for i in range(20, len(df) - 20, 5):
            past_s = (df["s"].iloc[i] / df["s"].iloc[i - 20]) - 1.0
            past_m = (df["m"].iloc[i] / df["m"].iloc[i - 20]) - 1.0
            fut_s = (df["s"].iloc[i + 20] / df["s"].iloc[i]) - 1.0
            fut_m = (df["m"].iloc[i + 20] / df["m"].iloc[i]) - 1.0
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
            "window_label": f"Live 6M Rolling 4W Walk-Forward ({hits}/{total} windows)",
        }
    except Exception:
        return {"samples": 0, "hits": 0, "directional_accuracy_pct": 0.0, "avg_4w_alpha_pct": 0.0, "window_label": "Backtest unavailable"}


def chunk_into_passages(doc_id: str, text: str, max_chars: int = 380) -> List[Dict[str, str]]:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    passages, buf, idx = [], "", 1
    for s in sentences:
        if len(buf) + len(s) + 1 > max_chars and buf:
            passages.append({"passage_id": f"{doc_id}#P{idx}", "text": buf.strip()})
            idx += 1
            buf = s
        else:
            buf = f"{buf} {s}".strip()
    if buf:
        passages.append({"passage_id": f"{doc_id}#P{idx}", "text": buf.strip()})
    return passages[:4]


def compute_sentiment(texts: List[str]) -> Dict[str, Any]:
    pos_hits, neg_hits = 0, 0
    for t in texts:
        words = re.findall(r"[a-z]+", (t or "").lower())
        pos_hits += sum(1 for w in words if w in POS_WORDS)
        neg_hits += sum(1 for w in words if w in NEG_WORDS)
    total = pos_hits + neg_hits
    score = round((pos_hits - neg_hits) / total, 2) if total else 0.0
    label = "Positive" if score > 0.15 else ("Negative" if score < -0.15 else "Neutral / Mixed")
    return {"score": score, "label": label, "positive_signals": pos_hits, "negative_signals": neg_hits}


def parse_uploaded_filing(filename: str, content_bytes: bytes) -> Dict[str, Any]:
    if filename.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(content_bytes))
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:6])
    else:
        text = content_bytes.decode("utf-8", errors="ignore")
    return {
        "doc_id": "DOC-FILING-UPLOAD",
        "title": f"Uploaded Filing: {filename}",
        "doc_type": "FILING",
        "source_domain": "nseindia.com",
        "source_url": "",
        "corroborated": True,
        "text": text[:2400],
    }


def fetch_live_url(url: str) -> Tuple[str, str]:
    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "").lower() or "external-web"
    resp = requests.get(url, headers=HEADERS, timeout=4)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 35]
    text = " ".join(paras)[:1600] or soup.get_text(" ", strip=True)[:1600]
    return domain, text


def fetch_nse_corporate_filings(symbol: str) -> List[Dict[str, Any]]:
    clean_sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    docs: List[Dict[str, Any]] = []
    try:
        sess = requests.Session()
        sess.headers.update(HEADERS)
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
    except Exception:
        pass
    return docs


def scrape_screener_filing_ratios(symbol: str) -> List[Dict[str, Any]]:
    clean_sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    url = f"https://www.screener.in/company/{clean_sym}/consolidated/"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=2.8)
        if resp.status_code != 200:
            url = f"https://www.screener.in/company/{clean_sym}/"
            resp = requests.get(url, headers=HEADERS, timeout=2.2)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        ratios = []
        for li in soup.select("#top-ratios li"):
            n, v = li.select_one(".name"), li.select_one(".number")
            if n and v:
                ratios.append(f"{n.get_text(strip=True)}: {v.get_text(strip=True)}")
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
    except Exception:
        return []


def fetch_live_news(symbol: str, max_items: int = 3) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    sym = symbol.replace(".NS", "").replace(".BO", "").upper()
    query = quote_plus(f"{sym} NSE stock India")
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        resp = requests.get(rss_url, headers=HEADERS, timeout=2.5)
        parsed = feedparser.parse(resp.text)
        seen = set()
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
    except Exception:
        pass
    return docs


def fetch_live_research_bundle(ticker: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Fetches live NSE prices, Screener ratios, filings & news concurrently in ~2 seconds."""
    ticker = ticker.strip().upper()
    if not ticker.endswith(".NS") and not ticker.endswith(".BO"):
        ticker += ".NS"

    now = time.time()
    cached = BUNDLE_CACHE.get(ticker)
    if cached and (now - cached[0]) < 90:
        return cached[1], list(cached[2]), list(cached[3])

    peer_syms = [p for p in LIVE_WATCHLIST if p != ticker][:4]
    batch_syms = list(dict.fromkeys([ticker, "^NSEI"] + peer_syms))

    def _dl_prices():
        return yf.download(
            tickers=batch_syms,
            period="6mo",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=False,
            timeout=6,
        )

    def _get_info():
        try:
            return yf.Ticker(ticker).info or {}
        except Exception:
            return {}

    # Execute all 5 network sources in parallel so total wait = slowest single call (~2s)
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_prices = pool.submit(_dl_prices)
        f_info = pool.submit(_get_info)
        f_filings = pool.submit(fetch_nse_corporate_filings, ticker)
        f_screener = pool.submit(scrape_screener_filing_ratios, ticker)
        f_news = pool.submit(fetch_live_news, ticker, 3)

        batch_6m = f_prices.result()
        info = f_info.result()
        filing_docs = f_filings.result()
        screener_docs = f_screener.result()
        news_docs = f_news.result()

    hist_df = _extract_symbol_df(batch_6m, ticker)
    if hist_df.empty or "Close" not in hist_df:
        raise ValueError(f"No live NSE data returned for '{ticker}'. Try HDFCBANK.NS, RELIANCE.NS, TCS.NS, or INFY.NS.")

    nifty_df = _extract_symbol_df(batch_6m, "^NSEI")
    s_close_6m = _normalize_index(hist_df["Close"])
    n_close_6m = _normalize_index(nifty_df["Close"]) if (not nifty_df.empty and "Close" in nifty_df) else s_close_6m * 0.0

    s_close_3m = s_close_6m.tail(63)
    n_close_3m = n_close_6m.reindex(s_close_3m.index).ffill().bfill() if not n_close_6m.empty else None

    name = info.get("longName") or info.get("shortName") or ticker.replace(".NS", "")
    sector = info.get("sector") or PEER_SECTORS.get(ticker, "Indian Equity")
    close = safe_float(s_close_3m.iloc[-1])
    prev_1m = safe_float(s_close_3m.iloc[-21], close) if len(s_close_3m) >= 21 else safe_float(s_close_3m.iloc[0], close)
    first_3m = safe_float(s_close_3m.iloc[0], close)
    ret_1m = ((close / prev_1m) - 1.0) * 100.0 if prev_1m > 0 else 0.0
    ret_3m = ((close / first_3m) - 1.0) * 100.0 if first_3m > 0 else 0.0

    s_ret = s_close_3m.pct_change().dropna()
    ann_vol = safe_float(s_ret.std() * np.sqrt(252) * 100.0, 20.0) if len(s_ret) > 5 else 20.0

    nifty_ret_1m, beta = 0.0, 1.0
    if n_close_3m is not None and not n_close_3m.dropna().empty:
        n_clean = n_close_3m.dropna()
        if len(n_clean) >= 21:
            n_last = safe_float(n_clean.iloc[-1])
            n_prev = safe_float(n_clean.iloc[-21], n_last)
            nifty_ret_1m = ((n_last / n_prev) - 1.0) * 100.0 if n_prev > 0 else 0.0
        aligned = s_ret.to_frame("s").join(n_clean.pct_change().dropna().to_frame("m"), how="inner").dropna()
        if len(aligned) > 10 and safe_float(aligned["m"].var()) > 0:
            beta = float(np.clip(safe_float(aligned["s"].cov(aligned["m"]) / aligned["m"].var(), 1.0), 0.35, 2.2))

    s_base = safe_float(s_close_3m.iloc[0], 1.0) or 1.0
    chart_dates = [d.strftime("%d %b") for d in s_close_3m.index]
    stock_norm = [round((safe_float(v, s_base) / s_base) * 100.0, 2) for v in s_close_3m]
    if n_close_3m is not None and not n_close_3m.dropna().empty:
        n_base = safe_float(n_close_3m.dropna().iloc[0], 1.0) or 1.0
        nifty_norm = [round((safe_float(v, n_base) / n_base) * 100.0, 2) for v in n_close_3m.fillna(n_base)]
    else:
        nifty_norm = [100.0 for _ in stock_norm]

    backtest = compute_historical_backtest_accuracy(s_close_6m, n_close_6m)

    pe_raw = info.get("trailingPE")
    pe = round(safe_float(pe_raw), 2) if isinstance(pe_raw, (int, float)) and not math.isnan(pe_raw) and not math.isinf(pe_raw) else None
    mcap_raw = info.get("marketCap")
    mcap_cr = round(safe_float(mcap_raw) / 1e7, 1) if isinstance(mcap_raw, (int, float)) and safe_float(mcap_raw) > 0 else None
    yf_url = f"https://finance.yahoo.com/quote/{ticker}"

    docs: List[Dict[str, Any]] = [
        {
            "doc_id": f"DOC-MARKET-{ticker.replace('.NS', '')}",
            "title": f"Live NSE Market Data ({ticker})",
            "doc_type": "PRICE",
            "source_domain": "finance.yahoo.com",
            "source_url": yf_url,
            "corroborated": True,
            "text": (
                f"{name} ({ticker}, Sector: {sector}) latest NSE close is INR {close:.2f}. "
                f"1-month return is {ret_1m:+.2f}% compared to NIFTY 50 return of {nifty_ret_1m:+.2f}% "
                f"(relative strength {ret_1m - nifty_ret_1m:+.2f}%). 3-month return is {ret_3m:+.2f}%. "
                f"Annualized volatility is {ann_vol:.2f}% and live 3-month beta vs NIFTY 50 is {beta:.2f}."
            ),
        },
        {
            "doc_id": f"DOC-PROFILE-{ticker.replace('.NS', '')}",
            "title": f"Company Filing Profile ({ticker})",
            "doc_type": "FILING",
            "source_domain": "finance.yahoo.com",
            "source_url": yf_url,
            "corroborated": True,
            "text": (
                f"Valuation for {ticker}: Trailing P/E is {pe if pe is not None else 'N/A'}, "
                f"Market Cap is {f'INR {mcap_cr} Cr' if mcap_cr else 'N/A'}. "
                f"Summary: {(info.get('longBusinessSummary') or 'NSE listed Indian corporation.')[:280]}"
            ),
        },
    ]
    docs.extend(filing_docs)
    docs.extend(screener_docs)
    docs.extend(news_docs)

    sentiment = compute_sentiment([d["text"] for d in docs])
    metrics = {
        "ticker": ticker,
        "name": name,
        "sector": sector,
        "latest_close": round(close, 2),
        "ret_1m_pct": round(ret_1m, 2),
        "ret_3m_pct": round(ret_3m, 2),
        "nifty_ret_1m_pct": round(nifty_ret_1m, 2),
        "rel_strength_1m_pct": round(ret_1m - nifty_ret_1m, 2),
        "ann_vol_pct": round(ann_vol, 2),
        "beta": round(beta, 2),
        "pe_ratio": pe,
        "market_cap_cr": mcap_cr,
        "sentiment": sentiment,
        "backtest": backtest,
        "chart": {"dates": chart_dates, "stock_norm": stock_norm, "nifty_norm": nifty_norm},
    }

    peers: List[Dict[str, Any]] = []
    n_ret = n_close_6m.tail(63).pct_change().dropna() if not n_close_6m.empty else None
    for p_sym in peer_syms:
        pdf = _extract_symbol_df(batch_6m, p_sym)
        if pdf.empty or "Close" not in pdf:
            continue
        p_close = _normalize_index(pdf["Close"]).tail(63)
        if p_close.empty:
            continue
        p_beta = 1.0
        if n_ret is not None and not n_ret.empty:
            al = p_close.pct_change().dropna().to_frame("s").join(n_ret.to_frame("m"), how="inner").dropna()
            if len(al) > 10 and safe_float(al["m"].var()) > 0:
                p_beta = float(np.clip(safe_float(al["s"].cov(al["m"]) / al["m"].var(), 1.0), 0.4, 2.0))
        peers.append({
            "ticker": p_sym,
            "sector": PEER_SECTORS.get(p_sym, "Diversified"),
            "beta": round(p_beta, 2),
            "latest_close": round(safe_float(p_close.iloc[-1]), 2),
        })

    BUNDLE_CACHE[ticker] = (now, metrics, list(docs), list(peers))
    return metrics, docs, peers