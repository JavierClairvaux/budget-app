#!/usr/bin/env python3
"""Write a shareable list of transaction names from an RBC CSV export.

Output has one line per distinct cleaned name:  COUNT<TAB>NAME
No dates, amounts, account numbers or email addresses are written. Transfers between your
own accounts are left out. Uses the same cleaning as the app's importer.

  extract_names.py IN.csv OUT.txt [--hide-etransfer-names]
"""
import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.cleaning import DEFAULT_IGNORE, ETRANSFER_PREFIX, clean_description  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("infile")
    ap.add_argument("outfile")
    ap.add_argument("--hide-etransfer-names", action="store_true",
                    help="write e-Transfers as just 'E-TRANSFER SENT' (no first name)")
    args = ap.parse_args()

    with open(args.infile, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = [h.strip().lower() for h in next(reader, [])]
        try:
            d1, d2 = header.index("description 1"), header.index("description 2")
        except ValueError:
            sys.exit("columns 'Description 1' / 'Description 2' not found")
        rows = list(reader)

    ignore = [p.upper() for p in DEFAULT_IGNORE]
    names: Counter[str] = Counter()
    skipped = 0
    for row in rows:
        cell = lambda i: row[i] if i < len(row) else ""
        name = clean_description(cell(d1), cell(d2))
        if any(p in name.upper() for p in ignore):
            skipped += 1
            continue
        if args.hide_etransfer_names:
            m = ETRANSFER_PREFIX.match(name)
            if m:
                name = " ".join(m.group(0).upper().split()).replace("INTERAC ", "") or "E-TRANSFER"
        names[name] += 1

    with open(args.outfile, "w", encoding="utf-8") as f:
        for name, n in sorted(names.items(), key=lambda kv: (-kv[1], kv[0])):
            f.write(f"{n}\t{name}\n")
    print(f"rows: {len(rows)}  distinct names: {len(names)}  internal transfers skipped: {skipped}")
    print(f"wrote {args.outfile}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
