from uuid import UUID

from pydantic import BaseModel


class CategoryTotal(BaseModel):
    category: str
    amount: float  # gasto líquido (estornos abatem), sempre positivo


class WalletTotal(BaseModel):
    wallet_id: UUID | None
    spent: float
    income: float


class MonthSummary(BaseModel):
    month: str  # AAAA-MM
    spent: float  # só kind=expense (estornos abatem)
    income: float  # só kind=income
    by_category: list[CategoryTotal]
    by_wallet: list[WalletTotal]
    months: list[str]  # meses que têm lançamentos, do mais recente ao mais antigo
