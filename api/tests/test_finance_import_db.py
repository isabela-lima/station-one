"""
Gravação da importação contra um Postgres de verdade (migrações + ON CONFLICT + saldo ancorado).

Só roda com TEST_DATABASE_URL apontando para um banco DESCARTÁVEL — o teste recria as
tabelas wallets/transactions/balance_checkpoints nele. Ex.:
    TEST_DATABASE_URL=postgresql+asyncpg://localhost:5432/station_test pytest tests/test_finance_import_db.py
"""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from finance_balance import audit_wallet, wallet_balance
from routers.finance.imports import commit_import
from schemas.finance_import import ImportCommit

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="defina TEST_DATABASE_URL (banco descartável)")

API = Path(__file__).resolve().parent.parent
INIT = (API / "migrations" / "init.sql").read_text()
FK_AUTH = "REFERENCES auth.users(id) ON DELETE CASCADE"
MIGRATIONS = [
    (API / "supabase" / "migrations" / name).read_text().replace(FK_AUTH, "").replace(FK_AUTH.lower(), "")
    for name in ("20261206000000_finance_import.sql", "20261206010000_finance_balance_checkpoints.sql")
]

# O Supabase tem o schema auth; num Postgres comum a migração (RLS) precisa de um substituto mínimo.
AUTH_STUB = """
create schema if not exists auth;
create or replace function auth.uid() returns uuid language sql as 'select null::uuid';
"""


def _old_shape_ddl() -> str:
    """wallets/transactions como eram antes das migrações."""
    start = INIT.index("CREATE TABLE IF NOT EXISTS wallets")
    end = INIT.index("CREATE TABLE IF NOT EXISTS budgets")
    ddl = INIT[start:end].replace(FK_AUTH, "")
    return "drop table if exists balance_checkpoints, transactions, wallets cascade;\n" + ddl


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        raw = (await conn.get_raw_connection()).driver_connection  # protocolo simples: aceita vários comandos
        for sql in (AUTH_STUB, _old_shape_ddl(), *MIGRATIONS, *MIGRATIONS):  # 2x: migrações são idempotentes
            await raw.execute(sql)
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


def _row(key, amount, kind="expense", d="2026-11-03", posted=None, category="other"):
    return dict(key=key, date=d, posted=posted, description=f"lançamento {key}", amount=amount, kind=kind, category=category)


def _cp(as_of, balance):
    return {"as_of": as_of, "balance": balance}


async def _count(db, wallet_id):
    return (await db.execute(text("select count(*) from transactions where wallet_id = :w"), {"w": wallet_id})).scalar()


@pytest.mark.asyncio
async def test_first_import_creates_wallet_rows_and_anchors_balance_on_the_bank(db):
    uid = str(uuid4())
    out = await commit_import(
        uid, db,
        _body([_row("a", Decimal("-10.00"), posted="2026-11-03"), _row("b", Decimal("25.50"), "income", posted="2026-11-04")],
              checkpoint=_cp("2026-11-30", Decimal("1000.00"))),
    )
    assert (out.imported, out.skipped, out.checkpoint_saved) == (2, 0, True)
    assert out.balance == Decimal("1000.00")  # o saldo é o do banco, não a soma dos lançamentos


@pytest.mark.asyncio
async def test_importing_the_same_file_twice_adds_nothing(db):
    uid = str(uuid4())
    body = _body([_row("a", Decimal("-10"), posted="2026-11-03"), _row("b", Decimal("-5"), posted="2026-11-03")],
                 checkpoint=_cp("2026-11-30", Decimal("50")))
    first = await commit_import(uid, db, body)
    again = await commit_import(uid, db, body)
    assert again.wallet_id == first.wallet_id  # mesma carteira (external_id)
    assert (again.imported, again.skipped) == (0, 2)
    assert again.balance == first.balance == Decimal("50")
    assert await _count(db, first.wallet_id) == 2
    n = (await db.execute(text("select count(*) from balance_checkpoints where wallet_id = :w"), {"w": first.wallet_id})).scalar()
    assert n == 1  # mesmo dia: atualiza em vez de duplicar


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


def _nov(**kw):  # novembro: 300 no fim do mês, saiu 50 e entrou 20
    return _body([_row("n1", Decimal("-50"), d="2026-11-10", posted="2026-11-10"), _row("n2", Decimal("20"), "income", d="2026-11-20", posted="2026-11-20")],
                 checkpoint=_cp("2026-11-30", Decimal("300")), **kw)


def _dec(income="200"):  # dezembro: 300 → 500 (entrou 200)
    return _body([_row("d1", Decimal(income), "income", d="2026-12-05", posted="2026-12-05")], checkpoint=_cp("2026-12-31", Decimal("500")))


@pytest.mark.asyncio
@pytest.mark.parametrize("order", ["nov-dez", "dez-nov"])
async def test_import_order_does_not_change_the_balance(db, order):
    uid = str(uuid4())
    bodies = [_nov(), _dec()] if order == "nov-dez" else [_dec(), _nov()]
    last = None
    for body in bodies:
        last = await commit_import(uid, db, body)
    assert await wallet_balance(db, last.wallet_id) == Decimal("500")  # o saldo de 31/12, em qualquer ordem
    assert await audit_wallet(db, last.wallet_id) == []  # 300 → 500 está explicado pelos lançamentos


@pytest.mark.asyncio
async def test_audit_reports_missing_rows_between_two_bank_balances(db):
    uid = str(uuid4())
    await commit_import(uid, db, _nov())
    out = await commit_import(uid, db, _dec(income="150"))  # o banco diz +200, só temos +150
    gaps = await audit_wallet(db, out.wallet_id)
    assert [(g.start, g.end, g.missing) for g in gaps] == [(date(2026, 11, 30), date(2026, 12, 31), Decimal("50"))]


@pytest.mark.asyncio
async def test_rows_posted_after_the_checkpoint_move_the_balance(db):
    uid = str(uuid4())
    out = await commit_import(uid, db, _nov())
    # compra de 30/11 mas lançada pelo banco só em 02/12: não está no saldo de 30/11
    later = await commit_import(
        uid, db, ImportCommit(wallet_id=out.wallet_id, rows=[_row("late", Decimal("-30"), d="2026-11-30", posted="2026-12-02")])
    )
    assert later.balance == Decimal("270")


@pytest.mark.asyncio
async def test_wallet_without_checkpoint_is_the_plain_sum(db):
    out = await commit_import(str(uuid4()), db, _body([_row("a", Decimal("-10")), _row("b", Decimal("25.50"), "income")]))
    assert out.balance == Decimal("15.50")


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


@pytest.mark.asyncio
async def test_month_summary_and_month_filter(db):
    from routers.finance.summary import month_summary
    from routers.finance.transactions import list_transactions

    uid = str(uuid4())

    def row(key, d, amount, kind="expense", category="food"):
        return dict(key=key, date=d, description=key, amount=amount, kind=kind, category=category)

    out = await commit_import(
        uid, db,
        _body([
            row("nov-1", "2026-11-03", Decimal("-100"), category="food"),
            row("nov-2", "2026-11-20", Decimal("-40"), category="shopping"),
            row("nov-refund", "2026-11-21", Decimal("10"), category="shopping"),  # estorno abate o gasto
            row("nov-salary", "2026-11-30", Decimal("5000"), "income", "salary"),
            row("nov-transfer", "2026-11-30", Decimal("-999"), "transfer", "other"),  # não conta
            row("oct-1", "2026-10-31", Decimal("-7"), category="food"),
        ]),
    )
    s = await month_summary(uid, db, "2026-11")
    assert (s.spent, s.income) == (130.0, 5000.0)
    assert [(c.category, c.amount) for c in s.by_category] == [("food", 100.0), ("shopping", 30.0)]
    assert s.months == ["2026-11", "2026-10"]
    assert [(w.wallet_id, w.spent) for w in s.by_wallet] == [(out.wallet_id, 130.0)]

    nov = await list_transactions(uid, db, wallet_id=None, category=None, month="2026-11", limit=1000)
    assert len(nov) == 5 and all(t.date.month == 11 for t in nov)
