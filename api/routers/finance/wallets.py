from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from deps import CurrentUser, DB
from finance_balance import reserve_now, wallet_balance, wallet_state
from crypto_quotes import COINS, history, quotes_brl, today_br
from models.finance import BalanceCheckpoint, Transaction, Wallet, WalletHolding
from schemas.finance import (
    CategoryType,
    TransactionCreate,
    TransactionOut,
    WalletCreate,
    WalletGap,
    ReserveSet,
    HoldingOut,
    GoalSet,
    HoldingSet,
    ValueSet,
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
    if w.type == "invest":
        return await _invest_out(db, w, out)
    reserve = await reserve_now(db, w)
    out.reserve = reserve
    out.balance, out.balance_as_of = balance + (reserve or Decimal("0")), as_of
    out.gaps = [] if w.type == "card" else [WalletGap(start=g.start, end=g.end, missing=g.missing) for g in gaps]
    return out


async def _invest_out(db: DB, w: Wallet, out: WalletOut) -> WalletOut:
    rows = (await db.execute(select(WalletHolding).where(WalletHolding.wallet_id == w.id))).scalars().all()
    prices = await quotes_brl()
    hist = await history(db) if rows else {}
    today = today_br()
    total = Decimal("0")
    for h in sorted(rows, key=lambda x: x.symbol):
        price = prices.get(h.symbol)
        value = (h.quantity * price).quantize(Decimal("0.01")) if price is not None else None
        total += value or Decimal("0")
        past = [(d, p) for d, p in hist.get(h.symbol, {}).items() if d < today]
        change = None
        if price is not None and past:
            prev = max(past)[1]
            change = ((price / prev - 1) * 100).quantize(Decimal("0.01"))
        out.holdings.append(
            HoldingOut(symbol=h.symbol, name=COINS[h.symbol][1], quantity=h.quantity, price=price, value=value, change_pct=change)
        )
    manual, as_of, _ = await wallet_state(db, w.id)  # valor informado à mão (cofre, renda fixa...)
    out.balance, out.balance_as_of = total + manual, as_of
    out.monthly_goal = w.monthly_goal
    if w.monthly_goal is not None:
        first = today_br().replace(day=1)
        base = (
            await db.execute(
                select(BalanceCheckpoint.balance)
                .where(BalanceCheckpoint.wallet_id == w.id, BalanceCheckpoint.as_of < first)
                .order_by(BalanceCheckpoint.as_of.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if base is not None:
            out.saved_this_month = total + manual - base
    if not rows:
        return out
    days = sorted({d for h in rows for d in hist.get(h.symbol, {})})
    out.value_history = [
        sum((h.quantity * hist[h.symbol][d] for h in rows), Decimal("0")).quantize(Decimal("0.01"))
        for d in days
        if all(d in hist.get(h.symbol, {}) for h in rows)
    ]
    # investido = o que saiu da conta para comprar cripto, menos o que voltou das vendas
    net = (
        await db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0))
            .join(Wallet, Wallet.id == Transaction.wallet_id)
            .where(
                Wallet.user_id == w.user_id,
                Wallet.institution == w.institution,
                Wallet.type == "cash",
                Transaction.description.ilike("%criptomoeda%"),
            )
        )
    ).scalar() or Decimal("0")
    out.invested = -net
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


@router.put("/{wallet_id}/value", response_model=WalletOut)
async def set_value(user_id: CurrentUser, db: DB, wallet_id: UUID, body: ValueSet):
    """Carteira sem extrato (cofre, VR): o usuário informa o saldo de hoje; gastos depois dele abatem."""
    wallet = (
        await db.execute(select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == UUID(user_id)))
    ).scalar_one_or_none()
    if not wallet or wallet.type not in ("invest", "vr"):
        raise HTTPException(status_code=404, detail="Wallet not found")
    cp = (
        await db.execute(
            select(BalanceCheckpoint).where(BalanceCheckpoint.wallet_id == wallet_id, BalanceCheckpoint.as_of == body.as_of)
        )
    ).scalar_one_or_none()
    if cp:
        cp.balance = body.value
    else:
        db.add(
            BalanceCheckpoint(user_id=UUID(user_id), wallet_id=wallet_id, as_of=body.as_of, balance=body.value, source="manual")
        )
    await db.flush()
    return await wallet_out(db, wallet)


@router.put("/{wallet_id}/goal", response_model=WalletOut)
async def set_goal(user_id: CurrentUser, db: DB, wallet_id: UUID, body: GoalSet):
    wallet = (
        await db.execute(select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == UUID(user_id)))
    ).scalar_one_or_none()
    if not wallet or wallet.type != "invest":
        raise HTTPException(status_code=404, detail="Wallet not found")
    if body.monthly is not None and body.monthly <= 0:
        raise HTTPException(status_code=422, detail="A meta precisa ser maior que zero.")
    wallet.monthly_goal = body.monthly
    await db.flush()
    return await wallet_out(db, wallet)


@router.put("/{wallet_id}/holdings", response_model=WalletOut)
async def set_holding(user_id: CurrentUser, db: DB, wallet_id: UUID, body: HoldingSet):
    """Carteira de investimento: quanto de cada moeda o usuário tem (o valor vem da cotação)."""
    wallet = (
        await db.execute(select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == UUID(user_id)))
    ).scalar_one_or_none()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found")
    symbol = body.symbol.upper()
    if symbol not in COINS or (body.quantity is None) == (body.value_brl is None):
        raise HTTPException(status_code=422, detail="Informe a moeda e a quantidade (ou o valor em reais).")
    quantity = body.quantity
    if quantity is None:
        price = (await quotes_brl()).get(symbol)
        if not price:
            raise HTTPException(status_code=503, detail="Sem cotação agora: informe a quantidade de moedas.")
        quantity = body.value_brl / price
    if quantity < 0:
        raise HTTPException(status_code=422, detail="Quantidade inválida.")
    h = (
        await db.execute(select(WalletHolding).where(WalletHolding.wallet_id == wallet_id, WalletHolding.symbol == symbol))
    ).scalar_one_or_none()
    if h:
        h.quantity = quantity
    else:
        db.add(WalletHolding(user_id=UUID(user_id), wallet_id=wallet_id, symbol=symbol, quantity=quantity))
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
