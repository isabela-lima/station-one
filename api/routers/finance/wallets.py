from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from deps import CurrentUser, DB
from finance_balance import reserve_now, wallet_balance, wallet_state
from models.finance import Transaction, Wallet
from schemas.finance import (
    CategoryType,
    TransactionCreate,
    TransactionOut,
    WalletCreate,
    WalletGap,
    ReserveSet,
    WalletOut,
    WalletSuggestion,
)

# Wallet suggestion rules
CATEGORY_WALLET_MAP: dict[CategoryType, str] = {
    "food": "vr",
    "transport": "vr",
    "pharma": "vr",
    "health": "cash",
    "personal": "cash",
    "debt": "inflow",
    "savings": "cash",
    "other": "cash",
}

CATEGORY_REASONS: dict[CategoryType, str] = {
    "food": "Use o VR para preservar o saldo líquido.",
    "transport": "Uber e transporte saem do VR — benefício disponível.",
    "pharma": "Farmácia e remédios têm cobertura pelo VR.",
    "health": "Gasto de saúde planejado — use o saldo líquido.",
    "personal": "Personal está no orçamento da Wallet Líquida.",
    "debt": "Use o Inflow Extra para quitar dívidas sem comprometer o mensal.",
    "savings": "Reserva sai do saldo líquido.",
    "other": "Sem sugestão específica — use a Wallet Líquida.",
}

router = APIRouter(prefix="/finance/wallets", tags=["finance"])


async def wallet_out(db: DB, w: Wallet) -> WalletOut:
    """Carteira com saldo ancorado no banco e os buracos que o histórico ainda tem."""
    balance, as_of, gaps = await wallet_state(db, w.id)
    out = WalletOut.model_validate(w)
    reserve = await reserve_now(db, w)
    out.reserve = reserve
    out.balance, out.balance_as_of = balance + (reserve or Decimal("0")), as_of
    out.gaps = [WalletGap(start=g.start, end=g.end, missing=g.missing) for g in gaps]
    return out


@router.get("", response_model=list[WalletOut])
async def list_wallets(user_id: CurrentUser, db: DB):
    result = await db.execute(
        select(Wallet).where(Wallet.user_id == UUID(user_id)).order_by(Wallet.created_at.asc())
    )
    wallets = result.scalars().all()
    # inject computed balance
    output = []
    for w in wallets:
        out = await wallet_out(db, w)
        output.append(out)
    return output


@router.post("", response_model=WalletOut, status_code=status.HTTP_201_CREATED)
async def create_wallet(user_id: CurrentUser, db: DB, body: WalletCreate):
    wallet = Wallet(user_id=UUID(user_id), **body.model_dump())
    db.add(wallet)
    await db.flush()
    await db.refresh(wallet)
    out = WalletOut.model_validate(wallet)
    out.balance = Decimal("0")
    return out


@router.put("/{wallet_id}/reserve", response_model=WalletOut)
async def set_reserve(user_id: CurrentUser, db: DB, wallet_id: UUID, body: ReserveSet):
    wallet = (
        await db.execute(select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == UUID(user_id)))
    ).scalar_one_or_none()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    # `body.balance` é o saldo que o app do banco mostra; o que sobra além da conta é o Rende Fácil.
    reserve = body.balance - await wallet_balance(db, wallet.id)
    if reserve < 0:
        raise HTTPException(status_code=422, detail="Esse saldo é menor que o da conta: confira o valor.")
    wallet.reserve_balance, wallet.reserve_as_of = reserve, body.as_of
    await db.flush()
    return await wallet_out(db, wallet)


@router.get("/{wallet_id}/balance")
async def get_wallet_balance(user_id: CurrentUser, db: DB, wallet_id: UUID):
    result = await db.execute(
        select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == UUID(user_id))
    )
    wallet = result.scalar_one_or_none()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    balance = await _compute_balance(db, wallet_id)
    return {"wallet_id": wallet_id, "balance": balance, "currency": wallet.currency}


@router.get("/suggest", response_model=WalletSuggestion)
async def suggest_wallet(
    user_id: CurrentUser,
    db: DB,
    category: CategoryType = Query(...),
):
    suggested_type = CATEGORY_WALLET_MAP.get(category, "cash")
    reason = CATEGORY_REASONS.get(category, "Use a Wallet Líquida.")
    return WalletSuggestion(
        category=category,
        suggested_wallet_type=suggested_type,
        reason=reason,
    )


async def _compute_balance(db: DB, wallet_id: UUID) -> Decimal:
    return await wallet_balance(db, wallet_id)
