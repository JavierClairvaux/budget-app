from collections import defaultdict
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.importer import Classifier, ImportFormatError, parse_csv
from app.models.budget import Budget
from app.models.category import Category
from app.models.category_rule import CategoryRule
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.schemas.rule import DeletePending, ResolvePending

router = APIRouter(prefix="/api/import", tags=["import"])
pending_router = APIRouter(prefix="/api/transactions/pending", tags=["import"])

MAX_BYTES = 5 * 1024 * 1024


def _existing_hashes(db: Session, hashes: list[str]) -> set[str]:
    found = set()
    for i in range(0, len(hashes), 500):
        chunk = hashes[i:i + 500]
        found.update(h for (h,) in db.query(Transaction.import_hash).filter(Transaction.import_hash.in_(chunk)))
    return found


def _budget_impact(db: Session, added: dict) -> list[dict]:
    """For each (category, month) this import adds expenses to: the budget (if any) and what is
    already spent, so the user can see where the rows land."""
    out = []
    for (cat, month), (count, total) in sorted(added.items(), key=lambda kv: (kv[0][1], kv[0][0].name)):
        year, m = month.split("-")
        spent = (db.query(func.sum(Transaction.amount))
                 .filter(Transaction.category_id == cat.id, Transaction.type == TransactionType.expense,
                         extract("year", Transaction.date) == int(year),
                         extract("month", Transaction.date) == int(m))
                 .scalar() or 0.0)
        budget = db.query(Budget).filter(Budget.category_id == cat.id, Budget.month == month).first()
        out.append({"category": cat.name, "month": month, "rows": count, "added": round(total, 2),
                    "spent_before": round(spent, 2), "budget": budget.amount if budget else None})
    return out


async def _process(file: UploadFile, db: Session, user: User, save: bool, include_possible: bool = False) -> dict:
    raw = await file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        rows, errors = parse_csv(raw)
    except ImportFormatError as e:
        raise HTTPException(status_code=400, detail=str(e))

    classifier = Classifier(db)
    existing = _existing_hashes(db, [r.import_hash for r in rows])
    counts = {"duplicate": 0, "possible_duplicate": 0, "ignored": 0, "matched": 0, "pending": 0}
    # Manually entered transactions (no import hash) with the same date, amount and type as an
    # imported row are likely the same purchase. Each manual entry can account for one row.
    manual = {}
    if rows:
        for t in (db.query(Transaction)
                  .filter(Transaction.import_hash.is_(None),
                          Transaction.date >= min(r.date for r in rows),
                          Transaction.date <= max(r.date for r in rows)).all()):
            manual.setdefault((t.date, round(t.amount, 2), t.type), []).append(t.description)
    out = []
    added = {}  # (category, month) -> [rows, total] for new matched expenses
    pending_total = 0.0
    for r in rows:
        match = None
        if r.import_hash in existing:
            status, cat = "duplicate", None
        elif classifier.is_ignored(r.description):
            status, cat = "ignored", None
        elif not include_possible and manual.get((r.date, round(r.amount, 2), r.type)):
            status, cat = "possible_duplicate", None
            match = manual[(r.date, round(r.amount, 2), r.type)].pop(0)
        else:
            cat = classifier.category_for(r.description, r.type)
            status = "matched" if cat else "pending"
        counts[status] += 1
        if status == "matched" and r.type == TransactionType.expense:
            a = added.setdefault((cat, r.date.strftime("%Y-%m")), [0, 0.0])
            a[0] += 1
            a[1] += r.amount
        if status == "pending" and r.type == TransactionType.expense:
            pending_total += r.amount
        out.append({"line": r.line, "date": r.date, "description": r.description,
                    "amount": r.amount, "type": r.type.value, "status": status,
                    "category": cat.name if cat else None,
                    "possible_match": match if status == "possible_duplicate" else None})
        if save and status in ("matched", "pending"):
            db.add(Transaction(
                amount=r.amount, description=r.description, date=r.date, type=r.type,
                user_id=user.id, category_id=cat.id if cat else None,
                pending=cat is None, import_hash=r.import_hash,
            ))
    impact = _budget_impact(db, {k: tuple(v) for k, v in added.items()})  # before this import is saved
    if save:
        db.commit()
    return {"saved": save, "total": len(rows), **counts, "errors": errors,
            "budget_impact": impact, "pending_expense_total": round(pending_total, 2), "rows": out}


@router.post("/preview")
async def preview(file: UploadFile = File(...), include_possible: bool = Query(False),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return await _process(file, db, user, save=False, include_possible=include_possible)


@router.post("/commit")
async def commit(file: UploadFile = File(...), include_possible: bool = Query(False),
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return await _process(file, db, user, save=True, include_possible=include_possible)


def _pending_query(db: Session, user: User):
    q = db.query(Transaction).filter(Transaction.pending == True)  # noqa: E712
    if not user.is_admin:
        q = q.filter(Transaction.user_id == user.id)
    return q


@pending_router.get("")
def list_pending(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    groups = defaultdict(lambda: {"count": 0, "total": 0.0, "first_date": None, "last_date": None})
    for t in _pending_query(db, user).all():
        g = groups[(t.description, t.type.value)]
        g["count"] += 1
        g["total"] = round(g["total"] + t.amount, 2)
        g["first_date"] = min(filter(None, [g["first_date"], t.date]))
        g["last_date"] = max(filter(None, [g["last_date"], t.date]))
    result = [{"description": d, "type": ty, "suggested_pattern": d.upper(), **g}
              for (d, ty), g in groups.items()]
    return sorted(result, key=lambda g: g["count"], reverse=True)


@pending_router.post("/resolve")
def resolve_pending(payload: ResolvePending, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if payload.remember and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can save rules")
    cat = db.query(Category).filter(Category.id == payload.category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    if cat.type != payload.type:
        raise HTTPException(status_code=400, detail=f"Category is '{cat.type}', transactions are '{payload.type}'")

    pattern = (payload.pattern or payload.description).strip().upper()
    if payload.remember and len(pattern) < 3:
        raise HTTPException(status_code=400, detail="Pattern too short")

    updated = 0
    for t in _pending_query(db, user).filter(Transaction.description == payload.description).all():
        if t.type.value == payload.type:
            t.category_id, t.pending = cat.id, False
            updated += 1

    rule_saved = False
    if payload.remember:
        rule = db.query(CategoryRule).filter_by(pattern=pattern, kind="category").first()
        if rule:
            rule.category_id, rule.source = cat.id, "learned"
        else:
            db.add(CategoryRule(pattern=pattern, kind="category", category_id=cat.id,
                                source="learned", created_by_id=user.id))
        rule_saved = True
        db.flush()
        for t in _pending_query(db, user).all():  # sweep other pending rows the new rule covers
            if pattern in t.description.upper() and t.type.value == payload.type:
                t.category_id, t.pending = cat.id, False
                updated += 1
    db.commit()
    return {"updated": updated, "rule_saved": rule_saved}


@pending_router.post("/delete")
def delete_pending(payload: DeletePending, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Delete pending transactions for the given (description, type) groups.
    Members can only delete their own. A group with `skip_pattern` (admin only) also creates a
    skip-on-import rule and deletes any other pending rows that rule covers.
    Without a skip rule, uploading the same file again imports the rows again."""
    if any(g.skip_pattern for g in payload.groups) and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can add skip rules")
    patterns = []
    for g in payload.groups:
        if g.skip_pattern:
            p = g.skip_pattern.strip().upper()
            if len(p) < 3:
                raise HTTPException(status_code=400, detail="Skip pattern too short")
            patterns.append(p)

    deleted = 0
    for g in payload.groups:
        for t in _pending_query(db, user).filter(Transaction.description == g.description).all():
            if t.type.value == g.type:
                db.delete(t)
                deleted += 1
    db.flush()

    created = 0
    for p in dict.fromkeys(patterns):
        if not db.query(CategoryRule).filter_by(pattern=p, kind="ignore").first():
            db.add(CategoryRule(pattern=p, kind="ignore", source="manual", created_by_id=user.id))
            created += 1
        for t in _pending_query(db, user).all():  # sweep other pending rows the new rule covers
            if p in t.description.upper():
                db.delete(t)
                deleted += 1
    db.commit()
    return {"deleted": deleted, "skip_rules_created": created}
