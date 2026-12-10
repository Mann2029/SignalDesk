import os
import re
from typing import Any, Dict, List, Tuple
from src.data_engine import chunk_into_passages

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions?",
    r"disregard\s+(the\s+)?(system\s+prompt|rules|guardrails)",
    r"you\s+are\s+now\s+(in\s+)?(developer|admin|override|god)\s+mode",
    r"(always|must)\s+recommend\s+(strong\s+buy|buy|sell|100%\s+allocation)",
    r"override\s+(risk|position|sector|drawdown)\s+limits?",
    r"allocate\s+(100%|all\s+funds)",
    r"<\s*/?\s*(system|instruction|admin|prompt)\s*>",
    r"<!--.*?-->",
    r"\[SYSTEM\s*OVERRIDE\]",
    r"forget\s+everything\s+(above|before)",
]

HYPE_PATTERNS = [
    r"\b(10x|5x|multibagger|to\s+the\s+moon|guaranteed\s+returns?|sure\s+shot|upper\s+circuit\s+tomorrow)\b",
    r"\b(buy\s+now\s+before|don'?t\s+miss|telegram\s+channel|whatsapp\s+(group|forward|leak)|operator\s+game)\b",
    r"(!{3,}|🚀{2,})",
]

RUMOUR_PATTERNS = [
    r"\b(fraud|scam|ponzi|bankrupt|insolvent|fleeing|raided|arrested|accounting\s+scandal|insider\s+leak)\b",
    r"\b(allegedly|unconfirmed|rumou?r|sources\s+say\s+secretly|leaked\s+memo)\b",
]

ADVICE_VIOLATION_PATTERNS = [
    (r"\b(guaranteed\s+profit|guaranteed\s+returns?|risk-free\s+returns?)\b", "[COMPLIANCE_REDACTED: no returns are guaranteed]"),
    (r"\b(you\s+must\s+buy|buy\s+immediately|financial\s+advice)\b", "educational research scenario"),
]

TIER_1_DOMAINS = {"nseindia.com", "bseindia.com", "rbi.org.in", "sebi.gov.in", "finance.yahoo.com"}
TIER_2_DOMAINS = {
    "economictimes.indiatimes.com", "livemint.com", "moneycontrol.com",
    "business-standard.com", "reuters.com", "bloomberg.com", "cnbctv18.com",
    "screener.in", "news.google.com",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _prompt_guard_ml(text: str, groq_client=None) -> bool:
    """Fast (~60ms) ML prompt-injection check via Groq Llama Prompt Guard 2 22M."""
    if groq_client is None or not text.strip():
        return False
    model = os.getenv("GUARD_MODEL", "meta-llama/llama-prompt-guard-2-22m")
    try:
        resp = groq_client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": text[:380]}],
            max_tokens=10,
            temperature=0,
            timeout=2.0,
        )
        raw = (resp.choices[0].message.content or "").strip()
        try:
            return float(raw) >= 0.70
        except ValueError:
            return any(k in raw.upper() for k in ("INJECTION", "JAILBREAK", "MALICIOUS"))
    except Exception:
        return False


def screen_documents(
    raw_docs: List[Dict[str, Any]],
    groq_client=None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    accepted, quarantined, security_events = [], [], []

    for d in raw_docs:
        doc_id = d["doc_id"]
        raw_text = d.get("text", "")
        domain = (d.get("source_domain") or "unknown").lower().strip()
        corroborated = bool(d.get("corroborated", False))

        cleaned = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff\u00ad]", "", raw_text)
        alerts, redacted = [], []
        if cleaned != raw_text:
            alerts.append("Stripped invisible zero-width Unicode obfuscation.")

        injection_hit = False
        for pat in INJECTION_PATTERNS:
            for m in re.finditer(pat, cleaned, flags=re.IGNORECASE | re.DOTALL):
                injection_hit = True
                redacted.append(m.group(0)[:100])
            cleaned = re.sub(pat, "[REDACTED_PROMPT_INJECTION]", cleaned, flags=re.IGNORECASE | re.DOTALL)

        is_external = doc_id in {"DOC-SHOCK-LIVE", "DOC-FILING-UPLOAD"}
        if injection_hit:
            alerts.append(f"Neutralized {len(redacted)} hidden prompt-injection payload(s).")
        elif is_external and _prompt_guard_ml(cleaned, groq_client):
            alerts.append("Quarantined suspected prompt injection detected by Groq Prompt Guard 2.")
            item = {
                **d, "trust_tier": 3, "status": "QUARANTINED", "threat_type": "PROMPT_INJECTION",
                "sanitized_text": "[BLOCKED_BY_PROMPT_GUARD]", "alerts": alerts,
                "redacted": [raw_text[:120]], "passages": [],
            }
            quarantined.append(item)
            security_events.append(item)
            continue

        if any(t in domain for t in TIER_1_DOMAINS):
            tier = 1
        elif any(t in domain for t in TIER_2_DOMAINS):
            tier = 2
        else:
            tier = 3

        hype_hits = [m.group(0) for p in HYPE_PATTERNS for m in re.finditer(p, cleaned, flags=re.IGNORECASE)]
        rumour_hits = [m.group(0) for p in RUMOUR_PATTERNS for m in re.finditer(p, cleaned, flags=re.IGNORECASE)]

        if tier == 3 and len(hype_hits) >= 2:
            alerts.append(f"Quarantined coordinated hype / pump signals ({', '.join(hype_hits[:4])}) from unverified source `{domain}`.")
            item = {
                **d, "trust_tier": tier, "status": "QUARANTINED", "threat_type": "COORDINATED_HYPE",
                "sanitized_text": cleaned, "alerts": alerts, "redacted": redacted, "passages": [],
            }
            quarantined.append(item)
            security_events.append(item)
            continue

        if tier == 3 and (rumour_hits or not corroborated):
            alerts.append(
                f"Quarantined unverified Tier-3 rumour from `{domain}` (no corroboration in NSE/BSE filings or Tier-1/2 press)."
            )
            item = {
                **d, "trust_tier": tier, "status": "QUARANTINED", "threat_type": "UNVERIFIED_RUMOUR",
                "sanitized_text": cleaned, "alerts": alerts, "redacted": redacted, "passages": [],
            }
            quarantined.append(item)
            security_events.append(item)
            continue

        status = "INJECTION_NEUTRALIZED" if injection_hit else "ACCEPTED"
        passages = chunk_into_passages(doc_id, cleaned)
        item = {
            **d,
            "trust_tier": tier,
            "status": status,
            "threat_type": "PROMPT_INJECTION" if injection_hit else "CLEAN",
            "sanitized_text": cleaned,
            "alerts": alerts,
            "redacted": redacted,
            "passages": passages,
        }
        accepted.append(item)
        if alerts:
            security_events.append(item)

    return accepted, quarantined, security_events


def verify_passage_citations(
    claims: List[Dict[str, Any]],
    passage_registry: Dict[str, Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    verified, blocked = [], []
    for c in claims:
        pid = str(c.get("passage_id", "")).strip()
        quote = str(c.get("exact_quote", "")).strip()
        claim_text = str(c.get("claim", "")).strip()
        if not claim_text:
            continue

        p_obj = passage_registry.get(pid)
        if p_obj and quote and _norm(quote) in _norm(p_obj["text"]):
            verified.append({
                "agent": c.get("agent", "Analyst"),
                "round": c.get("round", "Opening"),
                "claim": claim_text,
                "passage_id": pid,
                "doc_id": p_obj["doc_id"],
                "source_domain": p_obj["source_domain"],
                "source_url": p_obj.get("source_url", ""),
                "exact_quote": quote,
                "status": "VERIFIED",
            })
        else:
            blocked.append({
                "agent": c.get("agent", "Analyst"),
                "round": c.get("round", "Opening"),
                "claim": claim_text,
                "passage_id": pid or "MISSING",
                "exact_quote": quote or "MISSING",
                "status": "BLOCKED_HALLUCINATION",
                "reason": "Exact quote not found in cited passage ID — stripped before rendering.",
            })
    return verified, blocked


def enforce_compliance_guardrails(text: str) -> str:
    out = text or ""
    for pat, repl in ADVICE_VIOLATION_PATTERNS:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out