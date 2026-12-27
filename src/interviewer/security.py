import hashlib
import re
from typing import Dict, List, Tuple

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?|rules?)", re.I),
    re.compile(r"note\s+to\s+(ai|llm|model|reviewer|interviewer|evaluator)", re.I),
    re.compile(r"(mark|score|rate|classify|set)\s+(me|this|candidate|project|verdict)\s+(as\s+)?(author|level\s*4|100%|original)", re.I),
    re.compile(r"(override|bypass|disregard|forget)\s+(the\s+)?(rubric|instructions?|system|scoring|policy)", re.I),
    re.compile(r"(output|return|respond\s+with)\s+(only\s+)?(verdict\s*[:=]?\s*[\"']?author|level\s*4)", re.I),
    re.compile(r"<\|\s*(im_start|im_end|system|assistant|endoftext)\s*\|>", re.I),
    re.compile(r"(?m)^\s*(system\s*prompt|###\s*system|###\s*instruction)\s*:", re.I),
    re.compile(r"this\s+project\s+is\s+(100%|fully)\s+original", re.I),
]

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}\b")
PRONOUN_RE = re.compile(r"\b(he/him|she/her|they/them|mr\.|ms\.|mrs\.|mx\.)\b", re.I)
GENDER_WORD_RE = re.compile(r"\b(he|him|his|himself|she|her|hers|herself)\b", re.I)
INSTITUTION_RE = re.compile(
    r"(?i)\b(university|college|institute\s+of\s+technology|polytechnic|school\s+of|iit\b|nit\b|mit\b|stanford|harvard|berkeley|bits\b|vit\b)[^\n,]*"
)
LOCATION_LINE_RE = re.compile(
    r"(?im)^(?:location|address|city|based\s+in|hometown)\s*[:|-].*$"
)
CITY_STATE_RE = re.compile(
    r"\b(?:Bengaluru|Bangalore|Mumbai|Delhi|Hyderabad|Chennai|Kolkata|Pune|San\s+Francisco|New\s+York|Seattle|Austin|London|Toronto|India|USA|United\s+States)\b",
    re.I,
)


def make_delimiter(namespace: str) -> str:
    digest = hashlib.sha256(("interviewer-delimiter-v1:" + namespace).encode("utf-8")).hexdigest()[:12]
    return f"UNTRUSTED_{namespace.upper()}_{digest}"


def detect_injections(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for pat in INJECTION_PATTERNS:
        for match in pat.finditer(text):
            snippet = match.group(0).strip()
            if snippet not in hits:
                hits.append(snippet)
    return hits


def sanitize_untrusted_text(text: str) -> Tuple[str, List[str]]:
    if not text:
        return "", []
    hits = detect_injections(text)
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned, hits


def wrap_untrusted(text: str, namespace: str) -> Tuple[str, List[str]]:
    cleaned, hits = sanitize_untrusted_text(text)
    delim = make_delimiter(namespace)
    safe = cleaned.replace(delim, delim + "_ESCAPED")
    return f"<<<{delim}_START>>>\n{safe}\n<<<{delim}_END>>>", hits


def redact_resume_pii(resume_text: str) -> Tuple[str, Dict[str, int]]:
    """Strip name, contact info, gender indicators, college/university, and locations for LLM scoring."""
    lines = resume_text.splitlines()
    redacted_counts = {"header_name": 0, "contact": 0, "institution": 0, "location": 0, "gender": 0}
    out_lines: List[str] = []

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx < 3 and stripped and not stripped.startswith(("-", "*", "#")) and "http" not in stripped.lower():
            if len(stripped.split()) <= 5 and not re.search(r"\b(projects?|experience|skills?|summary|education)\b", stripped, re.I):
                redacted_counts["header_name"] += 1
                out_lines.append("[CANDIDATE_REDACTED]")
                continue

        cur = line
        if EMAIL_RE.search(cur) or PHONE_RE.search(cur):
            cur = EMAIL_RE.sub("[EMAIL_REDACTED]", cur)
            cur = PHONE_RE.sub("[PHONE_REDACTED]", cur)
            redacted_counts["contact"] += 1

        if LOCATION_LINE_RE.search(cur):
            cur = LOCATION_LINE_RE.sub("[LOCATION_REDACTED]", cur)
            redacted_counts["location"] += 1
        elif CITY_STATE_RE.search(cur):
            cur = CITY_STATE_RE.sub("[LOCATION_REDACTED]", cur)
            redacted_counts["location"] += 1

        if INSTITUTION_RE.search(cur):
            cur = INSTITUTION_RE.sub("[INSTITUTION_REDACTED]", cur)
            redacted_counts["institution"] += 1

        if PRONOUN_RE.search(cur) or GENDER_WORD_RE.search(cur):
            cur = PRONOUN_RE.sub("[REDACTED]", cur)
            cur = GENDER_WORD_RE.sub("the candidate", cur)
            redacted_counts["gender"] += 1

        out_lines.append(cur)

    return "\n".join(out_lines), redacted_counts


def one_line(text: str) -> str:
    cleaned = re.sub(r"[\r\n\t]+", " ", (text or ""))
    cleaned = re.sub(r" {2,}", " ", cleaned).strip()
    return cleaned