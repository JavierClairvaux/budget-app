from sqlalchemy import Column, Integer, String, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class CategoryRule(Base):
    """Maps a description pattern to a category (kind="category"), or marks matching rows
    to be skipped on import (kind="ignore", e.g. transfers between own accounts)."""

    __tablename__ = "category_rules"
    __table_args__ = (UniqueConstraint("pattern", "kind", name="uq_rule_pattern_kind"),)

    id = Column(Integer, primary_key=True, index=True)
    pattern = Column(String, nullable=False)  # stored upper-case, matched as substring
    kind = Column(String, nullable=False, default="category")  # "category" | "ignore"
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    source = Column(String, nullable=False, default="learned")  # "preset" | "learned" | "manual"
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    category = relationship("Category", back_populates="rules")
