from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, literal_column, select

from deps import CurrentUser, DB
from models.finance import Transaction
from routers.finance.transactions import month_range
from schemas.finance_summary import CategoryTotal, MonthSummary, WalletTotal

router = APIRouter(prefix="/finance/summary", tags=["finance"])


@router.get("", response_model=MonthSummary)
async def month_summary(
    user_id: CurrentUser,
    db: DB,
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),  # AAAA-MM
):
    """Gastos e renda do mês (transferências, investimentos e ajustes ficam de fora)."""
    uid = UUID(user_id)
    start, end = month_range(month)

    rows = await db.execute(
        select(Transaction.wallet_id, Transaction.kind, Transaction.category, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == uid,
            Transaction.date.between(start, end),
            Transaction.kind.in_(("expense", "income")),
        )
        .group_by(Transaction.wallet_id, Transaction.kind, Transaction.category)
    )
    spent = income = 0.0
    by_cat: dict[str, float] = defaultdict(float)
    by_wallet: dict[UUID | None, WalletTotal] = {}
    for wallet_id, kind, category, total in rows.all():
        value = float(total or 0)
        w = by_wallet.setdefault(wallet_id, WalletTotal(wallet_id=wallet_id, spent=0, income=0))
        if kind == "expense":
            spent += -value
            w.spent += -value
            by_cat[category] += -value
        else:
            income += value
            w.income += value

    # Formato inline (não parâmetro): o Postgres só aceita agrupar por expressões idênticas.
    month_of = func.to_char(Transaction.date, literal_column("'YYYY-MM'"))
    months = await db.execute(
        select(month_of).where(Transaction.user_id == uid).group_by(month_of).order_by(month_of.desc())
    )
    return MonthSummary(
        month=month,
        spent=round(spent, 2),
        income=round(income, 2),
        by_category=[
            CategoryTotal(category=c, amount=round(a, 2))
            for c, a in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)
            if a > 0
        ],
        by_wallet=[WalletTotal(wallet_id=w.wallet_id, spent=round(w.spent, 2), income=round(w.income, 2)) for w in by_wallet.values()],
        months=list(months.scalars()),
    )
