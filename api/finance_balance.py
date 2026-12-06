"""
Saldo de uma conta, ancorado no que o banco informa.

Saldo atual = saldo do checkpoint mais recente + lançamentos lançados DEPOIS dele.
Sem checkpoint (conta digitada à mão), é a soma de tudo. Importar meses fora de ordem
não muda o resultado: o que vale é a data de cada saldo do banco.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select

from deps import DB
from models.finance import BalanceCheckpoint, Transaction

ZERO = Decimal("0")


def _posted(t=Transaction):
    return func.coalesce(t.posted_on, t.date)


async def wallet_balance(db: DB, wallet_id: UUID) -> Decimal:
    cp = (
        await db.execute(
            select(BalanceCheckpoint)
            .where(BalanceCheckpoint.wallet_id == wallet_id)
            .order_by(BalanceCheckpoint.as_of.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    q = select(func.coalesce(func.sum(Transaction.amount), 0)).where(Transaction.wallet_id == wallet_id)
    if cp:
        q = q.where(_posted() > cp.as_of)
    total = (await db.execute(q)).scalar() or ZERO
    return (cp.balance if cp else ZERO) + total


@dataclass(frozen=True)
class Gap:
    start: date  # checkpoint anterior
    end: date  # checkpoint seguinte
    missing: Decimal  # quanto o banco mexeu a mais do que os lançamentos importados explicam


async def audit_wallet(db: DB, wallet_id: UUID) -> list[Gap]:
    """Entre dois saldos do banco, os lançamentos importados têm que somar a diferença.
    Se não somam, falta (ou sobra) lançamento naquele intervalo."""
    cps = (
        await db.execute(
            select(BalanceCheckpoint).where(BalanceCheckpoint.wallet_id == wallet_id).order_by(BalanceCheckpoint.as_of)
        )
    ).scalars().all()
    gaps: list[Gap] = []
    for a, b in zip(cps, cps[1:]):
        explained = (
            await db.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    Transaction.wallet_id == wallet_id, _posted() > a.as_of, _posted() <= b.as_of
                )
            )
        ).scalar() or ZERO
        missing = (b.balance - a.balance) - explained
        if abs(missing) >= Decimal("0.005"):
            gaps.append(Gap(a.as_of, b.as_of, missing))
    return gaps


async def reserve_now(db: DB, wallet) -> Decimal | None:
    """Rende Fácil hoje = o informado − o que foi aplicado (+resgatado) depois da data informada.
    Aplicação sai da conta (negativo) e entra na reserva; por isso o sinal invertido."""
    if wallet.reserve_balance is None or wallet.reserve_as_of is None:
        return None
    moved = (
        await db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.wallet_id == wallet.id,
                Transaction.description.ilike("%rende f_cil%"),
                _posted() > wallet.reserve_as_of,
            )
        )
    ).scalar() or ZERO
    return wallet.reserve_balance - moved


async def wallet_state(db: DB, wallet_id: UUID) -> tuple[Decimal, date | None, list[Gap]]:
    """(saldo atual, data do último saldo do banco, buracos entre saldos do banco)"""
    as_of = (
        await db.execute(select(func.max(BalanceCheckpoint.as_of)).where(BalanceCheckpoint.wallet_id == wallet_id))
    ).scalar()
    return await wallet_balance(db, wallet_id), as_of, await audit_wallet(db, wallet_id)
