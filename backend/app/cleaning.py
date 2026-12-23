"""Pure text cleaning for bank descriptions (no database or web dependencies, so it can be
used by standalone scripts too)."""
import re

ACCT_PATTERNS = [
    re.compile(r"\d{5}-\d{3,}"),                 # transit-institution / transit-account
    re.compile(r"(?<![\d.])\d{6,}(?!\d|\.\d)"),  # other long digit runs (not decimal amounts)
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PURCHASE_PREFIX = re.compile(r"^(?:CONTACTLESS\s+)?INTERAC\s+PURCHASE\s*-?\s*", re.I)
ETRANSFER_PREFIX = re.compile(
    r"^(?:INTERAC\s*)?E-?TRANSFER\s*(?:(?:SENT|RECEIVED|REQUEST\w*|AUTODEPOSIT|FULFILL\w*|CANCEL\w*)\b\s*)*",
    re.I,
)
# Transfers between your own accounts: skipped on import
DEFAULT_IGNORE = ["ONLINE TRANSFER TO DEPOSIT ACCOUNT", "ONLINE BANKING TRANSFER"]


def mask_accounts(text: str) -> str:
    """Remove account/transit numbers and email addresses."""
    text = EMAIL.sub("", text)
    for p in ACCT_PATTERNS:
        text = p.sub("", text)
    return text


def clean_description(desc1: str, desc2: str = "") -> str:
    text = mask_accounts(" ".join(x.strip() for x in (desc1, desc2) if x and x.strip()))
    text = " ".join(text.split())

    m = ETRANSFER_PREFIX.match(text)
    if m:
        label = " ".join(m.group(0).upper().split()) or "E-TRANSFER"
        label = label.replace("INTERAC ", "")
        first = next((t for t in text[m.end():].split() if re.fullmatch(r"[A-Za-z'-]+", t)), "")
        return f"{label} {first.title()}".strip()

    stripped = PURCHASE_PREFIX.sub("", text)
    # drop store/terminal numbers ("#1234", "-5678", "4506"); words like "6TH" stay
    stripped = re.sub(r"[-#]?\b\d+\b", " ", stripped)
    cleaned = " ".join(t for t in stripped.split() if t not in {"-", "#", "*"})
    return (cleaned or " ".join(text.split()) or "UNKNOWN")[:200]
