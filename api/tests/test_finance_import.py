from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as pg_insert

from bb_fatura import parse_fatura_text
from finance_suggest import suggest
from models.finance import Transaction
from ofx_import import parse_ofx
from routers.finance.imports import _fatura_preview, _ofx_preview
from schemas.finance import TransactionCreate
from schemas.finance_import import ImportCommit
from test_bb_fatura import FATURA
from test_ofx_import import BB, NUBANK, NUBANK_CARD

D = Decimal


@pytest.mark.parametrize(
    "desc, amount, kwargs, expected",
    [
        ("BB Rende Fácil — Rende Facil", D("-728.79"), {"institution": "Banco do Brasil"}, ("transfer", "other")),
        ("Pagto cartão crédito", D("-3397.55"), {"institution": "Banco do Brasil"}, ("transfer", "other")),
        ("Pix Open Finance Envio — 31/10 13:04 Fulana", D("-1000"), {"institution": "Banco do Brasil"}, ("transfer", "other")),
        ("Pagamento recebido", D("2577.76"), {"institution": "Nubank", "is_card": True}, ("transfer", "other")),
        ("Pix - Enviado — 30/11 20:12 NU PAGAMENTOS S/A", D("-100"), {"institution": "Banco do Brasil"}, ("transfer", "other")),
        ("Compra de criptomoedas", D("-15"), {"institution": "Nubank"}, ("investment", "other")),
        ("Transferência recebida — 31/10 12:53 FULANA", D("4196.04"), {"institution": "Banco do Brasil"}, ("income", "salary")),
        # Nubank: "Transferência Recebida" é de pessoa para pessoa, não salário
        ("Transferência Recebida - Fulano - NU PAGAMENTOS", D("52.55"), {"institution": "Nubank"}, ("income", "extra_income")),
        ("Pix recebido de alguém", D("30"), {"institution": "Banco do Brasil"}, ("income", "extra_income")),
        ("Compra no débito - BURGER KING", D("-5.5"), {"institution": "Nubank"}, ("expense", "food")),
        ("Compra no débito via NuPay - EBW*Spotify", D("-31.9"), {"institution": "Nubank"}, ("expense", "subscriptions")),
        ("IOF - COMPRA NO EXTERIOR", D("-1.67"), {"is_card": True}, ("expense", "bills")),
        ("IFD*SUSHI BOULEVARD", D("-53.1"), {"is_card": True, "section": "Restaurantes"}, ("expense", "food")),
        ("DELL", D("-234.58"), {"is_card": True, "section": "Compras parceladas"}, ("expense", "shopping")),
        ("CASHBACK", D("25.54"), {"is_card": True}, ("expense", "other")),  # abate o gasto do cartão
        ("Mercadolivre*Mercadol - Parcela 9/10", D("-447.49"), {"is_card": True}, ("expense", "shopping")),
        ("SUPERMERCADO BOM PRECO", D("-80"), {}, ("expense", "food")),
        ("Qualquer coisa", D("-10"), {}, ("expense", "other")),
    ],
)
def test_suggest(desc, amount, kwargs, expected):
    assert suggest(desc, amount, **kwargs) == expected


def test_rows_carry_the_posted_date_and_months_are_listed():
    p = _ofx_preview(parse_ofx(BB))
    assert p.rows[0].date == date(2026, 12, 30) and p.rows[0].posted == date(2027, 1, 5)  # compra x lançamento


def test_bb_account_preview():
    p = _ofx_preview(parse_ofx(BB))
    assert (p.source, p.wallet.type, p.wallet.institution) == ("ofx-account", "cash", "Banco do Brasil")
    assert p.wallet.external_id == "ofx:1:11111-1"
    kinds = {r.description.split(" — ")[0]: r.kind for r in p.rows}
    assert kinds["BB Rende Fácil"] == "transfer"
    assert (p.ledger_balance, p.ledger_date) == (D("74.50"), date(2027, 1, 10))  # saldo que o banco informa


def test_nubank_account_ledger_balance_and_name():
    p = _ofx_preview(parse_ofx(NUBANK))
    assert p.wallet.name == "Nubank — conta"
    assert (p.ledger_balance, p.ledger_date) == (D("1000.00"), date(2026, 11, 30))


def test_nubank_card_preview():
    p = _ofx_preview(parse_ofx(NUBANK_CARD))
    assert (p.source, p.wallet.type) == ("ofx-card", "card")
    assert p.ledger_balance == Decimal("-457.49")  # no cartão, negativo = fatura a pagar
    refund, parcela, _ = p.rows
    assert refund.kind == "expense" and refund.amount > 0  # estorno abate o gasto
    assert parcela.installment_num == 9
    assert parcela.description == "Loja*Exemplo"  # o "Parcela 9/10" vai no selo, não no texto


def test_bb_fatura_preview_reconciles_and_maps_sections():
    p = _fatura_preview(parse_fatura_text(FATURA))
    assert p.wallet.external_id == "bb-card:1234" and p.wallet.type == "card"
    assert p.warnings == []
    assert p.ledger_balance == -parse_fatura_text(FATURA).total  # fatura a pagar até o vencimento
    by_desc = {r.description: r for r in p.rows}
    assert by_desc["PGTO. CASH AG. 0000 000000000 000"].kind == "transfer"
    assert by_desc["OPENROUTER, INC OPENROUTER.AI"].category == "subscriptions"
    assert by_desc["DELL ELDORADO DO"].category == "shopping"


def test_fatura_installments_are_dated_on_the_invoice_not_the_old_purchase():
    f = parse_fatura_text(FATURA)
    assert f.closing == date(2027, 1, 5)
    p = _fatura_preview(f)
    by_desc = {r.description: r for r in p.rows}
    assert by_desc["DELL ELDORADO DO"].date == date(2027, 1, 5)  # compra era de 20/11; a parcela é desta fatura
    assert by_desc["OPENROUTER, INC OPENROUTER.AI"].date == date(2027, 1, 10)  # compra à vista: data da compra
    assert any("parcela" in n for n in p.notes)


def test_fatura_preview_warns_when_items_do_not_match_total():
    broken = FATURA.replace("R$ 160,00", "R$ 999,00")
    assert parse_fatura_text(broken).difference != 0
    assert _fatura_preview(parse_fatura_text(broken)).warnings


def test_commit_needs_exactly_one_wallet_source():
    with pytest.raises(ValueError):
        ImportCommit(rows=[])
    with pytest.raises(ValueError):
        ImportCommit(
            wallet_id="00000000-0000-0000-0000-000000000001",
            new_wallet={"name": "x", "type": "cash"},
            rows=[],
        )


def test_transaction_kind_defaults_follow_the_amount_sign():
    assert TransactionCreate(wallet_id="00000000-0000-0000-0000-000000000001", amount=D("5"), category="other").kind is None
    default = Transaction.__table__.c.kind.default.arg
    class Ctx:  # o SQLAlchemy chama o default com o contexto da inserção
        def __init__(self, amount): self.amount = amount
        def get_current_parameters(self): return {"amount": self.amount}
    assert default(Ctx(D("10"))) == "income" and default(Ctx(D("-10"))) == "expense"


def test_import_insert_compiles_with_partial_unique_conflict_target():
    stmt = (
        pg_insert(Transaction)
        .values([dict(amount=D("1"), category="other", kind="expense", import_key="k")])
        .on_conflict_do_nothing(index_elements=["wallet_id", "import_key"], index_where=text("import_key is not null"))
        .returning(Transaction.id)
    )
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (wallet_id, import_key) WHERE import_key is not null DO NOTHING" in sql
