"""
Gravação da importação contra um Postgres de verdade (migração + ON CONFLICT).

Só roda com TEST_DATABASE_URL apontando para um banco DESCARTÁVEL — o teste
recria as tabelas wallets/transactions nele. Ex.:
    TEST_DATABASE_URL=postgresql+asyncpg://localhost:5432/station_test pytest tests/test_finance_import_db.py
"""

import os
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from routers.finance.imports import commit_import
from schemas.finance_import import ImportCommit

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="defina TEST_DATABASE_URL (banco descartável)")

API = Path(__file__).resolve().parent.parent
INIT = (API / "migrations" / "init.sql").read_text()
MIGRATION = (API / "supabase" / "migrations" / "20261206000000_finance_import.sql").read_text()


def _old_shape_ddl() -> str:
    """wallets/transactions como eram antes da migração (sem a tabela auth.users do Supabase)."""
    start = INIT.index("CREATE TABLE IF NOT EXISTS wallets")
    end = INIT.index("CREATE TABLE IF NOT EXISTS budgets")
    ddl = INIT[start:end].replace("REFERENCES auth.users(id) ON DELETE CASCADE", "")
    return "drop table if exists transactions, wallets cascade;\n" + ddl


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        for stmt in (_old_shape_ddl(), MIGRATION, MIGRATION):  # migração duas vezes: é idempotente
            for part in re.split(r";\s*\n", stmt):
                if part.strip():
                    await conn.execute(text(part))
    async with AsyncSession(engine) as session:
        yield session
        await session.rollback()
    await engine.dispose()


def _body(rows, **extra):
    return ImportCommit(
        new_wallet={"name": "Nubank — conta", "type": "cash", "external_id": "ofx:0260:1", "institution": "Nubank"},
        rows=rows,
        **extra,
    )


def _row(key, amount, kind="expense"):
    return dict(key=key, date="2026-11-03", description=f"lançamento {key}", amount=amount, kind=kind, category="other")


async def _count(db, wallet_id):
    return (await db.execute(text("select count(*) from transactions where wallet_id = :w"), {"w": wallet_id})).scalar()


@pytest.mark.asyncio
async def test_first_import_creates_wallet_rows_and_opening_balance(db):
    uid = str(uuid4())
    body = _body(
        [_row("a", Decimal("-10.00")), _row("b", Decimal("25.50"), "income")],
        opening_balance=Decimal("100.00"),
        opening_date=date(2026, 10, 31),
    )
    out = await commit_import(uid, db, body)
    assert (out.imported, out.skipped, out.opening_balance_added) == (2, 0, True)
    balance = (await db.execute(text("select sum(amount) from transactions where wallet_id = :w"), {"w": out.wallet_id})).scalar()
    assert balance == Decimal("115.50")  # saldo inicial + lançamentos


@pytest.mark.asyncio
async def test_importing_the_same_file_twice_adds_nothing(db):
    uid = str(uuid4())
    body = _body([_row("a", Decimal("-10")), _row("b", Decimal("-5"))], opening_balance=Decimal("50"), opening_date=date(2026, 10, 31))
    first = await commit_import(uid, db, body)
    again = await commit_import(uid, db, body)
    assert again.wallet_id == first.wallet_id  # mesma carteira (external_id)
    assert (again.imported, again.skipped, again.opening_balance_added) == (0, 2, False)
    assert await _count(db, first.wallet_id) == 3  # 2 lançamentos + saldo inicial, uma vez só


@pytest.mark.asyncio
async def test_overlapping_file_only_adds_the_new_rows(db):
    uid = str(uuid4())
    first = await commit_import(uid, db, _body([_row("a", Decimal("-1")), _row("b", Decimal("-2"))]))
    second = await commit_import(uid, db, ImportCommit(wallet_id=first.wallet_id, rows=[_row("b", Decimal("-2")), _row("c", Decimal("-3"))]))
    assert (second.imported, second.skipped) == (1, 1)


@pytest.mark.asyncio
async def test_another_users_wallet_is_not_reachable(db):
    owner = await commit_import(str(uuid4()), db, _body([_row("a", Decimal("-1"))]))
    with pytest.raises(Exception) as exc:
        await commit_import(str(uuid4()), db, ImportCommit(wallet_id=owner.wallet_id, rows=[_row("z", Decimal("-1"))]))
    assert getattr(exc.value, "status_code", None) == 404


@pytest.mark.asyncio
async def test_manual_transaction_kind_follows_sign_and_constraint_rejects_unknown(db):
    from models.finance import Transaction, Wallet

    uid = uuid4()
    wallet = Wallet(user_id=uid, name="x", type="card")  # tipo 'card' agora é aceito
    db.add(wallet)
    await db.flush()
    income = Transaction(user_id=uid, wallet_id=wallet.id, amount=Decimal("5"), category="other")
    expense = Transaction(user_id=uid, wallet_id=wallet.id, amount=Decimal("-5"), category="other")
    db.add_all([income, expense])
    await db.flush()
    assert (income.kind, expense.kind) == ("income", "expense")
    with pytest.raises(Exception):
        await db.execute(text("update transactions set kind = 'banana' where id = :i"), {"i": income.id})
