#!/usr/bin/env python3
"""Sanitize an RBC CSV export locally and list e-Transfer payee names with keyed hashes.

- Drops rows whose description columns match --drop-pattern (default: internal transfers,
  "ONLINE TRANSFER TO DEPOSIT ACCOUNT" and "ONLINE BANKING TRANSFER", case-insensitive).
- Masks account numbers in every remaining cell (e.g. the Account Number column).
- Optionally (--drop-acct-rows) also drops any row with an account number in its description.
- Replaces each e-Transfer payee name + reference id in the output with <P:hash>, so the
  sanitized file contains no names; rules in the app match on that tag.
- Prints a table of  HASH  COUNT  NAME  for e-Transfer/Interac rows, to YOUR terminal only.
- Hashes are HMAC-SHA256 with a secret key stored at ~/.config/budget-app/rule_key
  (created on first run, chmod 600). Never commit or share that key.

Usage:
  scrub_rbc.py IN.csv OUT.csv [--drop-pattern REGEX] [--drop-acct-rows] [--force] [--list-columns]
                   [--desc-cols "Description 1,Description 2"] [--name-col "Description 2"]
"""
import argparse
import csv
import hashlib
import hmac
import re
import secrets
import sys
from collections import Counter
from pathlib import Path

ACCT_PATTERNS = [
    re.compile(r"\d{5}-\d{3,}"),                 # transit-institution / transit-account
    re.compile(r"(?<![\d.])\d{6,}(?!\d|\.\d)"),  # other long digit runs (not decimal amounts)
]
INTERAC = re.compile(r"e-?transfer|interac", re.I)
# "E-TRANSFER SENT", "INTERAC e-Transfer received", ... ; whatever follows is the payee name + reference id
INTERAC_PREFIX = re.compile(
    r"(?:interac\s*)?e-?transfer\s*(?:(?:sent|received|request\w*|autodeposit|fulfill\w*|cancel\w*)\b\s*)*", re.I
)
DEFAULT_KEY_PATH = Path.home() / ".config" / "budget-app" / "rule_key"


def get_key(path: Path) -> bytes:
    if path.exists():
        return path.read_bytes().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32).encode()
    path.write_bytes(key)
    path.chmod(0o600)
    return key


def normalize(name: str) -> str:
    """Uppercase name tokens only. Any token containing a digit (reference ids) or other
    non-letter characters is dropped."""
    tokens = re.sub(r"[^A-Za-z0-9' -]+", " ", name).upper().split()
    return " ".join(t for t in tokens if re.fullmatch(r"[A-Z'-]+", t))


def tag(key: bytes, normalized: str) -> str:
    return hmac.new(key, normalized.encode(), hashlib.sha256).hexdigest()[:12]


def payee_tag(key: bytes, row: list[str], desc_idx: list[int], name_idx: int):
    """For an e-Transfer row return (name, column index, replacement text), or None."""
    for i in desc_idx:
        m = INTERAC_PREFIX.search(row[i])
        if not m:
            continue
        name = normalize(row[i][m.end():])
        if name:  # name lives in the same cell as "E-TRANSFER SENT"
            return name, i, f"{row[i][:m.end()].strip()} <P:{tag(key, name)}>"
        name = normalize(row[name_idx])
        if name:  # name lives in its own column
            return name, name_idx, f"<P:{tag(key, name)}>"
    return None


def mask(cell: str) -> tuple[str, bool]:
    hit = False
    for p in ACCT_PATTERNS:
        cell, n = p.subn("<NUM>", cell)
        hit = hit or n > 0
    return cell, hit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("infile")
    ap.add_argument("outfile", nargs="?")
    ap.add_argument("--drop-pattern", default=r"ONLINE TRANSFER TO DEPOSIT ACCOUNT|ONLINE BANKING TRANSFER", help="regex (case-insensitive) on description columns; matching rows are dropped")
    ap.add_argument("--drop-acct-rows", action="store_true", help="also drop rows with an account number in the description")
    ap.add_argument("--force", action="store_true", help="write output even if more than half the rows would be dropped")
    ap.add_argument("--list-columns", action="store_true", help="print header column names and exit")
    ap.add_argument("--desc-cols", default="Description 1,Description 2")
    ap.add_argument("--name-col", default="Description 2")
    ap.add_argument("--key-file", type=Path, default=DEFAULT_KEY_PATH)
    args = ap.parse_args()

    with open(args.infile, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        sys.exit("empty file")
    header = [h.strip() for h in rows[0]]

    if args.list_columns:
        for i, h in enumerate(header):
            print(f"{i}: {h}")
        return 0
    if not args.outfile:
        sys.exit("OUTFILE required")

    idx = {h.lower(): i for i, h in enumerate(header)}
    try:
        desc_idx = [idx[c.strip().lower()] for c in args.desc_cols.split(",")]
        name_idx = idx[args.name_col.strip().lower()]
    except KeyError as e:
        sys.exit(f"column not found: {e}  (use --list-columns, then --desc-cols/--name-col)")

    drop_re = re.compile(args.drop_pattern, re.I)
    key = get_key(args.key_file)
    names: Counter[str] = Counter()
    out_rows, dropped = [header], 0
    dropped_by: Counter[str] = Counter()

    for row in rows[1:]:
        if len(row) <= max(desc_idx + [name_idx]):
            out_rows.append([mask(c)[0] for c in row])
            continue
        masked = [mask(c)[0] for c in row]
        hit = payee_tag(key, row, desc_idx, name_idx)
        if hit:
            masked[hit[1]] = hit[2]  # applied after masking so the tag is never mangled
        drop_m = next((m for i in desc_idx if (m := drop_re.search(row[i]))), None)
        if drop_m:
            dropped_by[drop_m.group(0).upper()] += 1
        if drop_m or (
            args.drop_acct_rows and any(mask(row[i])[1] for i in desc_idx)
        ):
            dropped += 1
            continue
        if hit:
            names[hit[0]] += 1
        out_rows.append(masked)

    if dropped > (len(rows) - 1) / 2 and not args.force:
        sys.exit(f"refusing: would drop {dropped} of {len(rows) - 1} rows (check --desc-cols, or use --force)")

    with open(args.outfile, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(out_rows)

    print(f"rows in: {len(rows) - 1}  rows out: {len(out_rows) - 1}  dropped: {dropped}")
    for k, v in dropped_by.items():
        print(f"  dropped {v:>3} x {k}")
    print(f"{'HASH':<14}{'COUNT':>5}  NAME")
    for n in sorted(names):
        print(f"{tag(key, n):<14}{names[n]:>5}  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
