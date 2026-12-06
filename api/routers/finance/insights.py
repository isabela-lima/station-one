"""
Leituras do mês a partir dos próprios lançamentos: onde o dinheiro foi, o que pesa e o
que dá para cortar. Só descreve os dados; não recomenda produto financeiro.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select

from deps import CurrentUser, DB
from models.finance import Transaction, Wallet
from routers.finance.transactions import month_range
from routers.finance.wallets import wallet_out
from schemas.finance_insights import Insight, Insights

router = APIRouter(prefix="/finance/insights", tags=["finance"])

CATEGORY_LABELS = {
    "food": "Alimentação", "transport": "Transporte", "shopping": "Compras", "subscriptions": "Assinaturas",
    "bills": "Contas", "leisure": "Lazer", "travel": "Viagens", "pharma": "Farmácia", "health": "Saúde",
    "personal": "Pessoal", "other": "Outros", "debt": "Dívidas", "savings": "Poupança",
}
_FEE_WORDS = ("multa", "juros", "encargo", "iof")
SMALL = Decimal("30")


def _brl(v: Decimal | float) -> str:
    return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _prev(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


async def _expenses(db: DB, uid: UUID, month: str) -> list[Transaction]:
    start, end = month_range(month)
    rows = await db.execute(
        select(Transaction).where(
            Transaction.user_id == uid, Transaction.date.between(start, end), Transaction.kind.in_(("expense", "income"))
        )
    )
    return list(rows.scalars())


@router.get("", response_model=Insights)
async def month_insights(user_id: CurrentUser, db: DB, month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    uid = UUID(user_id)
    txs = await _expenses(db, uid, month)
    prev = await _expenses(db, uid, _prev(month))
    exp = [t for t in txs if t.kind == "expense"]
    spent = -sum((t.amount for t in exp), Decimal("0"))
    income = sum((t.amount for t in txs if t.kind == "income"), Decimal("0"))
    items: list[Insight] = []

    # 1. quanto sobrou da renda
    if income > 0:
        saved = income - spent
        rate = saved / income * 100
        if saved >= 0:
            items.append(Insight(id="savings", tone="good" if rate >= 10 else "info",
                                 title=f"Sobrou {rate:.0f}% da renda do mês",
                                 detail=f"Entrou {_brl(income)}, saiu {_brl(spent)}: sobraram {_brl(saved)}."))
        else:
            items.append(Insight(id="savings", tone="warn", title="Você gastou mais do que entrou",
                                 detail=f"Entrou {_brl(income)} e saiu {_brl(spent)}: faltaram {_brl(-saved)}."))

    # 2. o que cresceu em relação ao mês anterior
    def by_cat(rows: list[Transaction]) -> dict[str, Decimal]:
        out: dict[str, Decimal] = defaultdict(Decimal)
        for t in rows:
            if t.kind == "expense":
                out[t.category] += -t.amount
        return out

    now_c, old_c = by_cat(txs), by_cat(prev)
    grew = sorted(
        ((c, v - old_c[c]) for c, v in now_c.items() if old_c.get(c) and v - old_c[c] >= 50 and v >= old_c[c] * Decimal("1.2")),
        key=lambda x: x[1], reverse=True,
    )[:2]
    for c, diff in grew:
        items.append(Insight(id=f"grew-{c}", tone="warn",
                             title=f"{CATEGORY_LABELS.get(c, c)} subiu {_brl(diff)} vs. mês anterior",
                             detail=f"Foi de {_brl(old_c[c])} para {_brl(now_c[c])}."))

    # 3. juros, multas e IOF
    fees = -sum((t.amount for t in exp if any(w in (t.description or "").lower() for w in _FEE_WORDS)), Decimal("0"))
    if fees > 0:
        items.append(Insight(id="fees", tone="warn", title=f"{_brl(fees)} em juros, multas e IOF",
                             detail="Dinheiro que não comprou nada. Pagar a fatura no vencimento zera isso."))

    # 4. gastos pequenos que somam
    small = [t for t in exp if -t.amount <= SMALL]
    small_total = -sum((t.amount for t in small), Decimal("0"))
    if len(small) >= 8 and spent > 0:
        items.append(Insight(id="small", tone="info",
                             title=f"{len(small)} gastos de até {_brl(SMALL)} somaram {_brl(small_total)}",
                             detail=f"É {small_total / spent * 100:.0f}% do que você gastou no mês: pequenos, mas frequentes."))

    # 5. assinaturas
    subs = [t for t in exp if t.category == "subscriptions"]
    if subs:
        total = -sum((t.amount for t in subs), Decimal("0"))
        items.append(Insight(id="subs", tone="info", title=f"Assinaturas: {_brl(total)} no mês ({len(subs)} cobranças)",
                             detail=f"Mantendo esse ritmo, são {_brl(total * 12)} por ano. Vale rever as que você não usa."))

    # 6. dinheiro parado em conta corrente (só o número, sem recomendar produto)
    wallets = (await db.execute(select(Wallet).where(Wallet.user_id == uid, Wallet.type == "cash"))).scalars().all()
    cash = sum(((await wallet_out(db, w)).balance for w in wallets), Decimal("0"))
    if spent > 0 and cash > 0:
        months = cash / spent
        items.append(Insight(id="cash", tone="info", title=f"{_brl(cash)} em conta corrente",
                             detail=f"Cobre cerca de {months:.1f} mês(es) do seu gasto atual."))

    # 7. meta de guardar por mês (ex.: cofre de emergência)
    for w in (await db.execute(select(Wallet).where(Wallet.user_id == uid, Wallet.type == "invest", Wallet.monthly_goal.is_not(None)))).scalars():
        out = await wallet_out(db, w)
        goal = out.monthly_goal or Decimal("0")
        if goal <= 0:
            continue
        saved = out.saved_this_month
        if saved is None:
            items.append(Insight(id=f"goal-{w.id}", tone="info", title=f"Meta: guardar {_brl(goal)}/mês em {w.name}",
                                 detail="Atualize o valor do cofre no início do mês (e depois de cada depósito) para eu acompanhar."))
            continue
        left = goal - saved
        if left <= 0:
            items.append(Insight(id=f"goal-{w.id}", tone="good", title=f"Meta do mês batida em {w.name}",
                                 detail=f"Você guardou {_brl(saved)} (meta {_brl(goal)})."))
            continue
        today = date.today()
        weeks = max((month_range(month)[1] - today).days // 7, 1) if month == today.strftime("%Y-%m") else 1
        detail = f"Faltam {_brl(left)}: cerca de {_brl(left / weeks)} por semana até o fim do mês."
        biggest = sorted(((c, v) for c, v in now_c.items() if c not in ("bills", "debt")), key=lambda x: x[1], reverse=True)[:1]
        if biggest:
            c, v = biggest[0]
            detail += f" Cortar 15% de {CATEGORY_LABELS.get(c, c)} liberaria {_brl(v * Decimal('0.15'))}."
        if income > 0 and income - spent < left:
            detail += f" Neste mês só sobraram {_brl(max(income - spent, Decimal('0')))}: a meta pede reduzir gasto."
        items.append(Insight(id=f"goal-{w.id}", tone="warn", title=f"Você guardou {_brl(saved)} de {_brl(goal)} em {w.name}", detail=detail))

    if not items:
        items.append(Insight(id="empty", tone="info", title="Ainda não há dados suficientes neste mês"))
    return Insights(month=month, items=items)
