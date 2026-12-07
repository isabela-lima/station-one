"""
Saúde financeira: poucos números que dizem se o orçamento fecha, se há colchão e quanto do
futuro já está comprometido. Faixas são referências comuns de educação financeira, não
recomendação de produto.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from crypto_quotes import today_br
from deps import CurrentUser, DB
from models.finance import Transaction, Wallet, WalletHolding
from routers.finance.wallets import wallet_out
from schemas.finance_health import Commitment, Health, Indicator

router = APIRouter(prefix="/finance/health", tags=["finance"])


def _brl(v: Decimal | float) -> str:
    return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _add_months(month: str, k: int) -> str:
    y, m = int(month[:4]), int(month[5:7])
    idx = y * 12 + (m - 1) + k
    return f"{idx // 12}-{idx % 12 + 1:02d}"


@router.get("", response_model=Health)
async def health(user_id: CurrentUser, db: DB):
    uid = UUID(user_id)
    this_month = today_br().strftime("%Y-%m")
    txs = (
        await db.execute(
            select(Transaction).where(Transaction.user_id == uid, Transaction.kind.in_(("expense", "income")))
        )
    ).scalars().all()

    spent: dict[str, Decimal] = defaultdict(Decimal)
    income: dict[str, Decimal] = defaultdict(Decimal)
    for t in txs:
        m = t.date.strftime("%Y-%m")
        if t.kind == "expense":
            spent[m] += -t.amount
        else:
            income[m] += t.amount
    # média dos últimos 3 meses fechados (se só houver o mês atual, usa ele)
    closed = sorted(m for m in set(spent) | set(income) if m < this_month)[-3:]
    window = closed or [this_month]
    n = len(window)
    avg_spent = sum((spent[m] for m in window), Decimal("0")) / n
    avg_income = sum((income[m] for m in window), Decimal("0")) / n

    out: list[Indicator] = []

    # 1. taxa de poupança
    if avg_income > 0:
        rate = (avg_income - avg_spent) / avg_income * 100
        status = "good" if rate >= 10 else "warn" if rate >= 0 else "bad"
        out.append(Indicator(id="savings", label="Quanto sobra da renda", value=f"{rate:.0f}%", status=status,
                             detail=f"Média de {n} mês(es): entram {_brl(avg_income)} e saem {_brl(avg_spent)}. Referência comum: guardar pelo menos 10%."))

    # 2. colchão (carteiras de investimento sem cotação, ex.: cofre de emergência)
    wallets = (await db.execute(select(Wallet).where(Wallet.user_id == uid, Wallet.type == "invest"))).scalars().all()
    held = {h.wallet_id for h in (await db.execute(select(WalletHolding).where(WalletHolding.user_id == uid))).scalars()}
    cushion = Decimal("0")
    for w in wallets:
        if w.id not in held and "cripto" not in w.name.lower():
            cushion += (await wallet_out(db, w)).balance
    if avg_spent > 0:
        months = cushion / avg_spent
        status = "good" if months >= 6 else "warn" if months >= 3 else "bad"
        out.append(Indicator(id="cushion", label="Reserva de emergência", value=f"{months:.1f} meses", status=status,
                             detail=f"{_brl(cushion)} cobrem {months:.1f} mês(es) do seu gasto médio de {_brl(avg_spent)}. Referência comum: de 3 a 6 meses."))

    # 3. parcelas já assumidas (da última parcela vista de cada compra parcelada)
    latest: dict[tuple, Transaction] = {}
    for t in txs:
        if t.kind == "expense" and t.total_installments and t.installment_num and t.installment_num < t.total_installments:
            key = (t.wallet_id, (t.description or "").lower(), t.amount)
            if key not in latest or t.installment_num > latest[key].installment_num:
                latest[key] = t
    by_month: dict[str, Decimal] = defaultdict(Decimal)
    for t in latest.values():
        base = t.date.strftime("%Y-%m")
        for k in range(1, t.total_installments - t.installment_num + 1):
            m = _add_months(base, k)
            if m >= this_month:
                by_month[m] += -t.amount
    commitments = [Commitment(month=m, amount=float(v)) for m, v in sorted(by_month.items())][:6]
    total = float(sum(by_month.values(), Decimal("0")))
    if by_month:
        nxt = by_month.get(this_month) or by_month[min(by_month)]
        share = f" ({float(nxt / avg_income * 100):.0f}% da renda média)" if avg_income > 0 else ""
        status = "info"
        if avg_income > 0:
            pct = float(nxt / avg_income * 100)
            status = "good" if pct < 15 else "warn" if pct < 30 else "bad"
        out.append(Indicator(id="installments", label="Parcelas já assumidas", value=_brl(nxt) + "/mês", status=status,
                             detail=f"Compras parceladas que ainda vão cobrar{share}. Total que falta pagar: {_brl(total)}."))

    # 4. juros e multas nos últimos 3 meses
    since = _add_months(this_month, -3)
    fees = Decimal("0")
    for t in txs:
        if t.kind == "expense" and t.date.strftime("%Y-%m") >= since and any(
            w in (t.description or "").lower() for w in ("multa", "juros", "encargo", "iof")
        ):
            fees += -t.amount
    out.append(Indicator(id="fees", label="Juros e multas (3 meses)", value=_brl(fees), status="good" if fees == 0 else "warn",
                         detail="Dinheiro pago sem comprar nada. O ideal é zero: pague faturas e boletos até o vencimento."))

    return Health(indicators=out, commitments=commitments, commitments_total=round(total, 2))
