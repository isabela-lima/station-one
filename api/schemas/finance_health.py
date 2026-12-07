from typing import Literal

from pydantic import BaseModel


class Indicator(BaseModel):
    id: str
    label: str
    value: str  # já formatado (ex.: "12%", "2,1 meses")
    status: Literal["good", "warn", "bad", "info"]
    detail: str


class Commitment(BaseModel):
    month: str  # AAAA-MM
    amount: float


class Health(BaseModel):
    indicators: list[Indicator]
    commitments: list[Commitment]  # parcelas já assumidas, mês a mês
    commitments_total: float
