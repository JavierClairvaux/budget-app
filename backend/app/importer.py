"""RBC CSV parsing, cleaning and classification.

Error messages here intentionally never include row contents, only row numbers and
column names, so they are safe to paste into a bug report.
"""
import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.cleaning import DEFAULT_IGNORE, clean_description, mask_accounts  # noqa: F401
from app.models.category import Category
from app.models.category_rule import CategoryRule
from app.models.transaction import TransactionType

REQUIRED_COLUMNS = ["transaction date", "description 1", "cad$"]

DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y")


class ImportFormatError(ValueError):
    pass


@dataclass
class ParsedRow:
    line: int
    date: date
    amount: float          # always positive
    type: TransactionType
    description: str       # cleaned, safe to store
    import_hash: str


def _parse_date(s: str) -> Optional[date]:
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _parse_amount(s: str) -> Optional[float]:
    s = s.strip().replace(",", "").replace("$", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_csv(raw: bytes) -> tuple[list[ParsedRow], list[str]]:
    """Returns (rows, row_errors). Raises ImportFormatError if the header is unusable."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    reader = csv.reader(io.StringIO(text))
    try:
        header = [h.strip().lower() for h in next(reader)]
    except StopIteration:
        raise ImportFormatError("file is empty")
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ImportFormatError(f"missing column(s): {', '.join(missing)}")
    idx = {h: i for i, h in enumerate(header)}

    def cell(row, name):
        i = idx.get(name)
        return row[i] if i is not None and i < len(row) else ""

    rows, errors, seen = [], [], Counter()
    for line, row in enumerate(reader, start=2):
        if not any(c.strip() for c in row):
            continue
        d = _parse_date(cell(row, "transaction date"))
        if d is None:
            errors.append(f"row {line}: unrecognized date in 'Transaction Date'")
            continue
        amount = _parse_amount(cell(row, "cad$"))
        if amount is None:
            amount = _parse_amount(cell(row, "usd$"))
        if amount is None or amount == 0:
            errors.append(f"row {line}: no usable amount in 'CAD$'/'USD$'")
            continue

        d1, d2 = cell(row, "description 1"), cell(row, "description 2")
        key = "|".join([
            d.isoformat(), f"{amount:.2f}", cell(row, "account type").strip().upper(),
            " ".join(d1.split()).upper(), " ".join(d2.split()).upper(),
        ])
        seen[key] += 1  # identical same-day rows stay distinct; re-imports hash identically
        digest = hashlib.sha256(f"{key}#{seen[key]}".encode()).hexdigest()

        rows.append(ParsedRow(
            line=line, date=d, amount=abs(amount),
            type=TransactionType.expense if amount < 0 else TransactionType.income,
            description=clean_description(d1, d2), import_hash=digest,
        ))
    return rows, errors


class Classifier:
    """Loads rules once; longest matching pattern wins. A category rule only applies when the
    category type matches the transaction type."""

    def __init__(self, db: Session):
        rules = db.query(CategoryRule).all()
        self.ignore = [r.pattern for r in rules if r.kind == "ignore"]
        cats = {c.id: c for c in db.query(Category).all()}
        self.rules = sorted(
            ((r.pattern, cats[r.category_id]) for r in rules
             if r.kind == "category" and r.category_id in cats),
            key=lambda x: len(x[0]), reverse=True,
        )

    def is_ignored(self, description: str) -> bool:
        d = description.upper()
        return any(p in d for p in self.ignore)

    def category_for(self, description: str, tx_type) -> Optional[Category]:
        d = description.upper()
        tx_type = getattr(tx_type, "value", tx_type)
        for pattern, cat in self.rules:
            if pattern in d and cat.type == tx_type:
                return cat
        return None


# (pattern, candidate category names - first one that exists wins)
PRESETS = [
    ("SAVE ON FOODS", ["Groceries", "Grocery"]), ("SAFEWAY", ["Groceries", "Grocery"]),
    ("COSTCO", ["Costco", "Groceries", "Grocery"]), ("SUPERSTORE", ["Groceries", "Grocery"]),
    ("LOBLAWS", ["Groceries", "Grocery"]), ("NO FRILLS", ["Groceries", "Grocery"]),
    ("FRESHCO", ["Groceries", "Grocery"]), ("WALMART", ["Groceries", "Grocery", "Shopping"]),
    ("T&T", ["Groceries", "Grocery"]), ("THRIFTY FOODS", ["Groceries", "Grocery"]),
    ("DOLLARAMA", ["Household", "Shopping", "House Needs"]),
    ("STARBUCKS", ["Dining", "Restaurants", "Eating Out", "Going Out"]), ("TIM HORTONS", ["Dining", "Restaurants", "Eating Out", "Going Out"]),
    ("MCDONALD", ["Dining", "Restaurants", "Eating Out", "Going Out"]), ("A&W", ["Dining", "Restaurants", "Eating Out", "Going Out"]),
    ("SUBWAY", ["Dining", "Restaurants", "Eating Out", "Going Out"]), ("DOORDASH", ["Dining", "Restaurants", "Eating Out", "Going Out"]),
    ("SKIPTHEDISHES", ["Dining", "Restaurants", "Eating Out", "Going Out"]), ("UBER EATS", ["Dining", "Restaurants", "Eating Out", "Going Out"]),
    ("COMPASS", ["Transport", "Transportation", "Transit"]), ("TRANSLINK", ["Transport", "Transportation", "Transit"]),
    ("PETRO-CANADA", ["Transport", "Transportation", "Gas", "Fuel"]), ("SHELL", ["Transport", "Transportation", "Gas", "Fuel"]),
    ("CHEVRON", ["Transport", "Transportation", "Gas", "Fuel"]), ("ESSO", ["Transport", "Transportation", "Gas", "Fuel"]),
    ("PARKING", ["Transport", "Transportation"]),
    ("ICBC", ["Insurance", "Car Insurance", "Auto"]), ("EQUITABLE LIFE", ["Insurance", "Life Insurance"]),
    ("BLUE CROSS", ["Health", "Medical"]), ("SHOPPERS DRUG MART", ["Health", "Medical"]),
    ("LONDON DRUGS", ["Health", "Medical", "Shopping"]), ("PHARMASAVE", ["Health", "Medical"]),
    ("BC HYDRO", ["Utilities", "Bills"]), ("FORTISBC", ["Utilities", "Bills"]),
    ("TELUS", ["Utilities", "Bills", "Phone", "Cell Phone"]), ("SHAW", ["Utilities", "Bills", "Internet"]),
    ("ROGERS", ["Utilities", "Bills", "Phone", "Cell Phone"]), ("FIDO", ["Utilities", "Bills", "Phone", "Cell Phone"]),
    ("KOODO", ["Utilities", "Bills", "Phone", "Cell Phone"]),
    ("NETFLIX", ["Subscriptions", "Entertainment"]), ("SPOTIFY", ["Subscriptions", "Entertainment"]),
    ("DISNEY", ["Subscriptions", "Entertainment"]),
    ("OVERDRAFT INTEREST", ["Bank Fees", "Fees", "Banking"]), ("MONTHLY FEE", ["Bank Fees", "Fees", "Banking"]),
    ("PAYROLL", ["Salary", "Income", "Paycheque", "Paycheck"]),
    ("FED-PROV/TERR", ["Government", "Benefits", "Government Benefits", "Income"]),
]


def seed_ignore_defaults(db: Session) -> int:
    n = 0
    for p in DEFAULT_IGNORE:
        if not db.query(CategoryRule).filter_by(pattern=p, kind="ignore").first():
            db.add(CategoryRule(pattern=p, kind="ignore", source="preset"))
            n += 1
    db.commit()
    return n


def seed_presets(db: Session) -> int:
    """Create preset rules for categories that exist. Never overwrites an existing pattern."""
    # Names are compared trimmed and case-insensitively ("Groceries " matches "Groceries")
    by_name = {" ".join(c.name.split()).lower(): c for c in db.query(Category).all()}
    n = 0
    for pattern, names in PRESETS:
        cat = next((by_name[x.lower()] for x in names if x.lower() in by_name), None)
        if cat is None:
            continue
        if db.query(CategoryRule).filter_by(pattern=pattern, kind="category").first():
            continue
        db.add(CategoryRule(pattern=pattern, kind="category", category_id=cat.id, source="preset"))
        n += 1
    db.commit()
    return n
