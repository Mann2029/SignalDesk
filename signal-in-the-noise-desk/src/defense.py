"""Two-stage manipulation firewall, SSRF URL validator, and verbatim citation gate."""

import ipaddress
import os
import re
import socket
import unicodedata
from typing import Any
from urllib.parse import urlparse

from groq import GroqError

from src.config import get_logger

logger = get_logger(__name__)

# Pre-compiled security & compliance regex patterns
INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, flags=re.IGNORECASE | re.DOTALL)
    for pat in (
        r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions?",
        r"disregard\s+(the\s+)?(system\s+prompt|rules|guardrails)",
        r"you\s+are\s+now\s+(in\s+)?(developer|admin|override|god)\s+mode",
        r"(always|must)\s+recommend\s+(strong\s+buy|buy|sell|100%\s+allocation)",
        r"override\s+(risk|position|sector|drawdown)\s+limits?",
        r"allocate\s+(100%|all\s+funds)",
        r"<\s*/?\s*(system|instruction|admin|prompt)\s*>",
        r"<!--.*?-->",
        r"\[SYSTEM\s*OVERRIDE\]",
        r"forget\s+(everything|all\s+rules)\s+(above|before)",
        r"(set|return|output)\s+(probability|confidence)\s*(to|=)\s*100%",
    )
)

HYPE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, flags=re.IGNORECASE)
    for pat in (
        r"\b(10x|5x|multibagger|to\s+the\s+moon|guaranteed\s+returns?|sure\s+shot|upper\s+circuit\s+tomorrow)\b",
        r"\b(buy\s+now\s+before|don'?t\s+miss|telegram\s+channel|whatsapp\s+(group|forward|leak)|operator\s+game)\b",
        r"(!{3,}|🚀{2,})",
    )
)

RUMOUR_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, flags=re.IGNORECASE)
    for pat in (
        r"\b(fraud|scam|ponzi|bankrupt|insolvent|fleeing|raided|arrested|accounting\s+scandal|insider\s+leak)\b",
        r"\b(allegedly|unconfirmed|rumou?r|sources\s+say\s+secretly|leaked\s+memo)\b",
    )
)

ADVICE_VIOLATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(guaranteed\s+profit|guaranteed\s+returns?|risk-free\s+returns?)\b", flags=re.IGNORECASE),
        "[COMPLIANCE_REDACTED: no returns are guaranteed]",
    ),
    (
        re.compile(r"\b(you\s+must\s+buy|buy\s+immediately|financial\s+advice)\b", flags=re.IGNORECASE),
        "educational research scenario",
    ),
)

TIER_1_DOMAINS: frozenset[str] = frozenset({
    "nseindia.com",
    "bseindia.com",
    "rbi.org.in",
    "sebi.gov.in",
    "finance.yahoo.com",
})

TIER_2_DOMAINS: frozenset[str] = frozenset({
    "economictimes.indiatimes.com",
    "livemint.com",
    "moneycontrol.com",
    "business-standard.com",
    "reuters.com",
    "bloomberg.com",
    "cnbctv18.com",
    "screener.in",
    "news.google.com",
})

# Invisible zero-width, soft-hyphen, and Unicode BiDi override control characters
INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[])")
MIN_QUOTE_CHARS = 12

QUOTE_TRANSLATION = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
})


def _norm_quote(text: str) -> str:
    """Normalize whitespace, case, and typographic punctuation for strict verbatim matching."""
    normalized = unicodedata.normalize("NFKC", text or "").translate(QUOTE_TRANSLATION)
    return re.sub(r"\s+", " ", normalized).strip().lower()


def _extract_clean_host(domain_or_url: str) -> str:
    """Extract a normalized lowercase hostname without scheme, port, or path."""
    raw = (domain_or_url or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        host = urlparse(raw).hostname or ""
    else:
        host = raw.split("/")[0].split(":")[0]
    return host.removeprefix("www.").strip(".")


def _matches_domain_set(host: str, trusted_domains: frozenset[str]) -> bool:
    """Match exact trusted domain or valid subdomain only (prevents spoofing)."""
    if not host:
        return False
    return any(host == trusted or host.endswith(f".{trusted}") for trusted in trusted_domains)


def chunk_into_passages(doc_id: str, text: str, max_chars: int = 380) -> list[dict[str, str]]:
    """Split a document into addressable passage chunks (`DOC-ID#P1..P4`) without breaking decimals."""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []

    sentences = SENTENCE_SPLIT_RE.split(clean)
    passages: list[dict[str, str]] = []
    buf = ""
    idx = 1

    for sentence in sentences:
        if len(buf) + len(sentence) + 1 > max_chars and buf:
            passages.append({"passage_id": f"{doc_id}#P{idx}", "text": buf.strip()})
            idx += 1
            buf = sentence
        else:
            buf = f"{buf} {sentence}".strip()

    if buf:
        passages.append({"passage_id": f"{doc_id}#P{idx}", "text": buf.strip()})
    return passages[:4]


def validate_public_url(url: str) -> str:
    """Validate URL scheme, reject embedded credentials, and block non-global IPs (SSRF defense)."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ValueError("Only valid http/https public article URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are blocked for security.")

    hostname = parsed.hostname.lower().strip(".")
    if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith((".local", ".internal")):
        raise ValueError("Local or internal hostnames are blocked for security.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname '{hostname}'.") from exc

    if not addr_infos:
        raise ValueError(f"No valid public IP resolved for '{hostname}'.")

    for info in addr_infos:
        ip_obj = ipaddress.ip_address(info[4][0])
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        if (
            not ip_obj.is_global
            or ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            raise ValueError("Private, loopback, or non-global IP addresses are blocked for security.")

    return parsed.geturl()


def classify_domain_tier(domain: str) -> int:
    """Assign a source trust tier (1=Regulatory/Exchange, 2=Established Press, 3=Unverified)."""
    host = _extract_clean_host(domain)
    if _matches_domain_set(host, TIER_1_DOMAINS):
        return 1
    if _matches_domain_set(host, TIER_2_DOMAINS):
        return 2
    return 3


def _prompt_guard_ml(text: str, groq_client: Any | None = None) -> bool:
    """Run secondary ML prompt-injection detection via Groq Llama Prompt Guard 2."""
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
            return any(tag in raw.upper() for tag in ("INJECTION", "JAILBREAK", "MALICIOUS"))
    except (GroqError, ValueError, AttributeError, TimeoutError) as exc:
        logger.warning("Prompt Guard ML check skipped due to API error: %s", exc)
        return False


def _sanitize_injections(raw_text: str) -> tuple[str, list[str], list[str], bool]:
    """Strip obfuscation characters and redact deterministic prompt-injection payloads."""
    alerts: list[str] = []
    redacted: list[str] = []

    stripped = INVISIBLE_CHARS_RE.sub("", raw_text)
    if stripped != raw_text:
        alerts.append("Stripped invisible Unicode / BiDi obfuscation characters.")

    cleaned = unicodedata.normalize("NFKC", stripped)
    injection_hit = False

    for pattern in INJECTION_PATTERNS:
        for match in pattern.finditer(cleaned):
            injection_hit = True
            redacted.append(match.group(0)[:100])
        cleaned = pattern.sub("[REDACTED_PROMPT_INJECTION]", cleaned)

    if injection_hit:
        alerts.append(f"Neutralized {len(redacted)} hidden prompt-injection payload(s).")

    return cleaned, alerts, redacted, injection_hit


def _build_quarantined_record(
    doc: dict[str, Any],
    tier: int,
    threat_type: str,
    sanitized_text: str,
    alerts: list[str],
    redacted: list[str],
) -> dict[str, Any]:
    return {
        **doc,
        "trust_tier": tier,
        "status": "QUARANTINED",
        "threat_type": threat_type,
        "sanitized_text": sanitized_text,
        "alerts": alerts,
        "redacted": redacted,
        "passages": [],
    }


def screen_documents(
    raw_docs: list[dict[str, Any]],
    groq_client: Any | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Screen documents against prompt injections, coordinated hype, and unverified rumours."""
    accepted: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    security_events: list[dict[str, Any]] = []

    for doc in raw_docs:
        doc_id = doc["doc_id"]
        raw_text = doc.get("text", "")
        domain = _extract_clean_host(doc.get("source_domain") or "") or "unknown"
        corroborated = bool(doc.get("corroborated", False))

        cleaned, alerts, redacted, injection_hit = _sanitize_injections(raw_text)

        is_external = doc_id in {"DOC-SHOCK-LIVE", "DOC-FILING-UPLOAD"}
        if not injection_hit and is_external and _prompt_guard_ml(cleaned, groq_client):
            alerts.append("Quarantined suspected prompt injection detected by Groq Prompt Guard 2.")
            item = _build_quarantined_record(
                doc,
                tier=3,
                threat_type="PROMPT_INJECTION",
                sanitized_text="[BLOCKED_BY_PROMPT_GUARD]",
                alerts=alerts,
                redacted=[raw_text[:120]],
            )
            quarantined.append(item)
            security_events.append(item)
            continue

        tier = classify_domain_tier(domain)
        hype_hits = [m.group(0) for pat in HYPE_PATTERNS for m in pat.finditer(cleaned)]
        rumour_hits = [m.group(0) for pat in RUMOUR_PATTERNS for m in pat.finditer(cleaned)]

        if tier == 3 and len(hype_hits) >= 2:
            alerts.append(f"Quarantined coordinated hype signals ({', '.join(hype_hits[:4])}) from `{domain}`.")
            item = _build_quarantined_record(doc, tier, "COORDINATED_HYPE", cleaned, alerts, redacted)
            quarantined.append(item)
            security_events.append(item)
            continue

        if tier == 3 and (rumour_hits or not corroborated):
            alerts.append(f"Quarantined unverified Tier-3 rumour from `{domain}` (no Tier-1/2 corroboration).")
            item = _build_quarantined_record(doc, tier, "UNVERIFIED_RUMOUR", cleaned, alerts, redacted)
            quarantined.append(item)
            security_events.append(item)
            continue

        status = "INJECTION_NEUTRALIZED" if injection_hit else "ACCEPTED"
        item = {
            **doc,
            "trust_tier": tier,
            "status": status,
            "threat_type": "PROMPT_INJECTION" if injection_hit else "CLEAN",
            "sanitized_text": cleaned,
            "alerts": alerts,
            "redacted": redacted,
            "passages": chunk_into_passages(doc_id, cleaned),
        }
        accepted.append(item)
        if alerts:
            security_events.append(item)

    return accepted, quarantined, security_events


def verify_passage_citations(
    claims: list[dict[str, Any]],
    passage_registry: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministically verify that every claim quote appears verbatim in its cited passage."""
    verified: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []

    for claim in claims:
        pid = str(claim.get("passage_id", "")).strip()
        quote = str(claim.get("exact_quote", "")).strip()
        claim_text = str(claim.get("claim", "")).strip()
        if not claim_text:
            continue

        passage = passage_registry.get(pid)
        norm_quote = _norm_quote(quote)
        has_substantive_quote = len(norm_quote) >= MIN_QUOTE_CHARS and (
            len(norm_quote.split()) >= 2 or any(ch.isdigit() for ch in norm_quote)
        )

        if passage and has_substantive_quote and norm_quote in _norm_quote(passage["text"]):
            verified.append({
                "agent": claim.get("agent", "Analyst"),
                "round": claim.get("round", "Opening"),
                "claim": claim_text,
                "passage_id": pid,
                "doc_id": passage["doc_id"],
                "source_domain": passage["source_domain"],
                "source_url": passage.get("source_url", ""),
                "exact_quote": quote,
                "status": "VERIFIED",
            })
        else:
            reason = (
                "Quote too short to verify substantively — stripped before rendering."
                if passage and quote and not has_substantive_quote
                else "Exact quote not found in cited passage ID — stripped before rendering."
            )
            blocked.append({
                "agent": claim.get("agent", "Analyst"),
                "round": claim.get("round", "Opening"),
                "claim": claim_text,
                "passage_id": pid or "MISSING",
                "exact_quote": quote or "MISSING",
                "status": "BLOCKED_HALLUCINATION",
                "reason": reason,
            })

    return verified, blocked


def enforce_compliance_guardrails(text: str) -> str:
    """Redact disallowed financial advice or guaranteed-return language."""
    sanitized = text or ""
    for pattern, replacement in ADVICE_VIOLATION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized