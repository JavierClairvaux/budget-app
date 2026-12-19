from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from app.database import Base, engine
from app.routers import auth, transactions, categories, budgets, summary, users, imports, rules
from app.importer import seed_ignore_defaults, seed_presets
from app.database import SessionLocal
from sqlalchemy import inspect
from sqlalchemy import text

import app.models  # noqa: F401  (register all models)

rules_table_is_new = not inspect(engine).has_table("category_rules")
Base.metadata.create_all(bind=engine)

# Lightweight migration: add `type` column to categories if missing (SQLite)
with engine.connect() as conn:
    cols = [r[1] for r in conn.execute(text("PRAGMA table_info(categories)")).fetchall()]
    if "type" not in cols:
        conn.execute(text("ALTER TABLE categories ADD COLUMN type VARCHAR NOT NULL DEFAULT 'expense'"))
        conn.commit()
    conn.execute(text("DROP TABLE IF EXISTS income_goals"))
    conn.commit()

    # Dedupe budgets and enforce uniqueness on (category_id, month)
    existing_indexes = [r[1] for r in conn.execute(text("PRAGMA index_list(budgets)")).fetchall()]
    if "uq_budget_category_month" not in existing_indexes:
        conn.execute(text("""
            DELETE FROM budgets
            WHERE id NOT IN (
                SELECT MIN(id) FROM budgets GROUP BY category_id, month
            )
        """))
        conn.execute(text(
            "CREATE UNIQUE INDEX uq_budget_category_month ON budgets(category_id, month)"
        ))
        conn.commit()

    # Import support: transactions.import_hash (dedupe) and transactions.pending
    tx_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(transactions)")).fetchall()]
    if "import_hash" not in tx_cols:
        conn.execute(text("ALTER TABLE transactions ADD COLUMN import_hash VARCHAR"))
    if "pending" not in tx_cols:
        conn.execute(text("ALTER TABLE transactions ADD COLUMN pending BOOLEAN NOT NULL DEFAULT 0"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_transactions_import_hash ON transactions(import_hash)"))
    conn.commit()

# Seed default rules once, when the rules table is first created
if rules_table_is_new:
    with SessionLocal() as _db:
        seed_ignore_defaults(_db)
        seed_presets(_db)

app = FastAPI(title="Family Budget App")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")

app.include_router(auth.router)
app.include_router(transactions.router)
app.include_router(categories.router)
app.include_router(budgets.router)
app.include_router(summary.router)
app.include_router(users.router)
app.include_router(imports.router)
app.include_router(imports.pending_router)
app.include_router(rules.router)
