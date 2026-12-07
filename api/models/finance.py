import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base

CATEGORY_CHOICES = (
    "food", "transport", "health", "personal", "debt", "savings", "pharma", "other",
    "salary", "extra_income", "subscriptions", "shopping", "leisure", "bills", "travel",
)
WALLET_TYPE_CHOICES = ("cash", "vr", "inflow", "card", "invest")
# Só expense/income entram em gastos e renda; o resto mexe no saldo sem contar como um nem outro.
KIND_CHOICES = ("expense", "income", "transfer", "investment", "adjustment")


def _kind_from_amount(context) -> str:
    return "income" if context.get_current_parameters()["amount"] > 0 else "expense"


class Wallet(Base):
    __tablename__ = "wallets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(String(10), nullable=False)  # cash | vr | inflow | card | invest
    emoji: Mapped[str] = mapped_column(String(10), default="💵")
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    institution: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)  # conta/cartão no arquivo importado
    reserve_balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # Rende Fácil, informado pelo usuário
    reserve_as_of: Mapped[date | None] = mapped_column(Date)
    monthly_goal: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # quanto guardar por mês (investimento)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    transactions: Mapped[list["Transaction"]] = relationship("Transaction", back_populates="wallet", foreign_keys="Transaction.wallet_id")


class CryptoQuote(Base):
    __tablename__ = "crypto_quotes"

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    price_brl: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class WalletHolding(Base):
    __tablename__ = "wallet_holdings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    wallet_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("wallets.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # + income, - expense
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False, default=_kind_from_amount)
    import_key: Mapped[str | None] = mapped_column(Text)
    posted_on: Mapped[date | None] = mapped_column(Date)  # quando o banco lançou (date pode ser a da compra)
    description: Mapped[str | None] = mapped_column(Text)
    suggested_wallet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("wallets.id"))
    date: Mapped[date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("transactions.id"))
    installment_num: Mapped[int | None] = mapped_column(Integer)
    total_installments: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    wallet: Mapped["Wallet | None"] = relationship("Wallet", back_populates="transactions", foreign_keys=[wallet_id])
    suggested_wallet: Mapped["Wallet | None"] = relationship("Wallet", foreign_keys=[suggested_wallet_id])


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("wallets.id"))
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    limit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    period: Mapped[str] = mapped_column(String(10), default="monthly")


class Debt(Base):
    __tablename__ = "debts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    original_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    current_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    monthly_payment: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HealthLog(Base):
    __tablename__ = "health_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    trained: Mapped[bool] = mapped_column(Boolean, default=False)
    hrv_score: Mapped[int | None] = mapped_column(Integer)   # futuro: Apple Watch
    energy_level: Mapped[int | None] = mapped_column(Integer)  # 1-5
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BalanceCheckpoint(Base):
    """Saldo informado pelo banco num extrato, numa data. Ancora o saldo da conta."""

    __tablename__ = "balance_checkpoints"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    wallet_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    source: Mapped[str] = mapped_column(Text, default="import")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
