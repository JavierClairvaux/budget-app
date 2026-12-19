from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.importer import Classifier, seed_presets
from app.models.category import Category
from app.models.category_rule import CategoryRule
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.rule import RuleCreate, RuleOut, RuleReset, RuleUpdate

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _admin(user: User):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")


def _check_category(db: Session, category_id):
    if category_id is None or not db.query(Category).filter(Category.id == category_id).first():
        raise HTTPException(status_code=400, detail="Valid category_id required")


@router.get("", response_model=List[RuleOut])
def list_rules(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.query(CategoryRule).order_by(CategoryRule.kind, CategoryRule.pattern).all()


@router.post("", response_model=RuleOut, status_code=201)
def create_rule(payload: RuleCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _admin(user)
    pattern = payload.pattern.strip().upper()
    if len(pattern) < 3:
        raise HTTPException(status_code=400, detail="Pattern too short")
    if payload.kind == "category":
        _check_category(db, payload.category_id)
    if db.query(CategoryRule).filter_by(pattern=pattern, kind=payload.kind).first():
        raise HTTPException(status_code=400, detail="Rule already exists")
    rule = CategoryRule(pattern=pattern, kind=payload.kind, source="manual", created_by_id=user.id,
                        category_id=payload.category_id if payload.kind == "category" else None)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, payload: RuleUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _admin(user)
    rule = db.query(CategoryRule).filter(CategoryRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Not found")
    if payload.pattern is not None:
        pattern = payload.pattern.strip().upper()
        if len(pattern) < 3:
            raise HTTPException(status_code=400, detail="Pattern too short")
        rule.pattern = pattern
    if payload.category_id is not None:
        if rule.kind != "category":
            raise HTTPException(status_code=400, detail="Ignore rules have no category")
        _check_category(db, payload.category_id)
        rule.category_id = payload.category_id
    if payload.pattern is not None or payload.category_id is not None:
        rule.source = "manual"
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _admin(user)
    rule = db.query(CategoryRule).filter(CategoryRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(rule)
    db.commit()


@router.post("/reset")
def reset_rules(payload: RuleReset, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """learned: delete remembered/manual category rules. presets: delete and re-create presets.
    Already-categorized transactions are never changed. Ignore rules are never touched."""
    _admin(user)
    sources = ["learned", "manual"] if payload.scope == "learned" else ["preset"]
    deleted = (db.query(CategoryRule)
               .filter(CategoryRule.kind == "category", CategoryRule.source.in_(sources))
               .delete(synchronize_session=False))
    db.commit()
    created = seed_presets(db) if payload.scope == "presets" else 0
    return {"deleted": deleted, "created": created}


@router.post("/presets")
def apply_presets(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Add preset rules for categories that exist now (e.g. after creating new categories)."""
    _admin(user)
    return {"created": seed_presets(db)}


@router.post("/apply-pending")
def apply_to_pending(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Re-run current rules over pending transactions."""
    _admin(user)
    classifier = Classifier(db)
    updated = 0
    for t in db.query(Transaction).filter(Transaction.pending == True).all():  # noqa: E712
        cat = classifier.category_for(t.description, t.type)
        if cat:
            t.category_id, t.pending = cat.id, False
            updated += 1
    db.commit()
    return {"updated": updated}
