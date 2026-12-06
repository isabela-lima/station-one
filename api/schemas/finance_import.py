from datetime import date as Date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from schemas.finance import CategoryType, TransactionKind, WalletCreate, WalletType


class ImportRow(BaseModel):
    key: str
    date: Date
    description: str
    amount: Decimal
    kind: TransactionKind
    category: CategoryType
    installment_num: int | None = None
    installment_total: int | None = None
    section: str | None = None  # categoria que o banco deu (fatura do BB)
    duplicate: bool = False  # já importado antes


class WalletMatch(BaseModel):
    id: UUID | None  # None = carteira nova, criada ao confirmar
    name: str
    type: WalletType
    emoji: str
    institution: str
    external_id: str


class ImportPreview(BaseModel):
    source: Literal["ofx-account", "ofx-card", "bb-fatura"]
    title: str
    period_start: Date | None
    period_end: Date | None
    wallet: WalletMatch
    opening_balance: Decimal | None = None  # saldo de antes do extrato (só carteira sem lançamentos)
    opening_date: Date | None = None
    warnings: list[str] = []
    rows: list[ImportRow]


class CommitRow(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    date: Date
    description: str = Field(max_length=500)
    amount: Decimal
    kind: TransactionKind
    category: CategoryType
    installment_num: int | None = None
    installment_total: int | None = None


class ImportCommit(BaseModel):
    wallet_id: UUID | None = None
    new_wallet: WalletCreate | None = None
    rows: list[CommitRow] = Field(max_length=3000)
    opening_balance: Decimal | None = None
    opening_date: Date | None = None

    @model_validator(mode="after")
    def _one_wallet(self):
        if (self.wallet_id is None) == (self.new_wallet is None):
            raise ValueError("Informe wallet_id ou new_wallet (um dos dois).")
        return self


class ImportResult(BaseModel):
    wallet_id: UUID
    imported: int
    skipped: int  # já existiam
    opening_balance_added: bool
