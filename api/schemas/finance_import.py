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
    posted: Date | None = None  # quando o banco lançou (a `date` pode ser a da compra)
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
    source: Literal["ofx-account", "ofx-card", "bb-fatura", "mp-fatura", "bradescard-fatura"]
    title: str
    period_start: Date | None
    period_end: Date | None
    wallet: WalletMatch
    ledger_balance: Decimal | None = None  # saldo que o banco informa no extrato (só conta)
    ledger_date: Date | None = None
    months: list[str] = []  # meses (AAAA-MM) que o arquivo cobre
    notes: list[str] = []  # avisos informativos (período já importado, saldo de referência)
    warnings: list[str] = []  # problemas (buraco entre períodos, fatura que não fecha)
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
    posted: Date | None = None


class Checkpoint(BaseModel):
    as_of: Date
    balance: Decimal


class ImportCommit(BaseModel):
    wallet_id: UUID | None = None
    new_wallet: WalletCreate | None = None
    rows: list[CommitRow] = Field(max_length=3000)
    checkpoint: Checkpoint | None = None  # saldo do banco no extrato: ancora o saldo da conta

    @model_validator(mode="after")
    def _one_wallet(self):
        if (self.wallet_id is None) == (self.new_wallet is None):
            raise ValueError("Informe wallet_id ou new_wallet (um dos dois).")
        return self


class ImportResult(BaseModel):
    wallet_id: UUID
    imported: int
    skipped: int  # já existiam
    checkpoint_saved: bool
    balance: Decimal  # saldo atual da carteira depois de importar
