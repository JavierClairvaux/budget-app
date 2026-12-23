from pydantic import BaseModel
from typing import List, Literal, Optional
from app.schemas.category import CategoryOut


class RuleCreate(BaseModel):
    pattern: str
    kind: Literal["category", "ignore"] = "category"
    category_id: Optional[int] = None


class RuleUpdate(BaseModel):
    pattern: Optional[str] = None
    category_id: Optional[int] = None


class RuleOut(BaseModel):
    id: int
    pattern: str
    kind: str
    source: str
    category: Optional[CategoryOut] = None

    model_config = {"from_attributes": True}


class RuleReset(BaseModel):
    scope: Literal["learned", "presets"]


class ResolvePending(BaseModel):
    description: str
    type: Literal["expense", "income"]
    category_id: int
    remember: bool = False
    pattern: Optional[str] = None


class PendingGroup(BaseModel):
    description: str
    type: Literal["expense", "income"]
    skip_pattern: Optional[str] = None  # admin only: also skip matching rows on future imports


class DeletePending(BaseModel):
    groups: List[PendingGroup]
