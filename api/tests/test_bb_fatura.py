from datetime import date
from decimal import Decimal

import pytest

from bb_fatura import FaturaError, parse_fatura, parse_fatura_text

# Texto sintético no layout da fatura do BB (sem dados pessoais).
FATURA = """
   Vencimento                                  Resumo da fatura
   15/01/2027
   Fatura fechada em   05/01/2027
   Valor  R$100,00
 Lançamentos nesta fatura
   Pessoa Teste  (Cartão 1234)
   Data   Descrição                                                      País      Valor
              SALDO FATURA ANTERIOR                                       BR   R$ 200,00
              Pagamentos/Créditos
   05/12      PGTO. CASH AG. 0000 000000000 000                           BR   R$ -200,00
   06/12      CASHBACK                                                    BR   R$ -1,50
              Restaurantes
   28/12      IFD*LANCHONETE BELEM                                        BR   R$ 40,00
   03/01      IFD*LANCHONETE BELEM                                        BR   R$ 40,00
   03/01      IFD*LANCHONETE BELEM                                        BR   R$ 40,00
              Página 2/4
              Serviços
   10/01      OPENROUTER, INC       OPENROUTER.AI                         NY   R$ 10,00
              *** 1,00 DOLAR AMERICANO
              Cotação do Dólar de 10/01: R$ 10,0000
              Outros lançamentos
   11/01      IOF - COMPRA NO EXTERIOR                                         R$ 0,35
              Compras parceladas
   20/11      DELL       PARC 02/12 ELDORADO DO                       BR   R$ 31,15
      Total da Fatura                                                          R$ 160,00
"""


def test_header_totals_and_reconciliation():
    f = parse_fatura_text(FATURA)
    assert f.due == date(2027, 1, 15)
    assert f.previous_balance == Decimal("200.00")
    assert len(f.items) == 8
    # saldo anterior + compras − créditos = total impresso
    assert f.difference == 0


def test_signs_credits_positive_purchases_negative():
    f = parse_fatura_text(FATURA)
    pgto, cashback, first = f.items[:3]
    assert pgto.amount == Decimal("200.00") and pgto.is_credit
    assert cashback.amount == Decimal("1.50")
    assert first.amount == Decimal("-40.00") and not first.is_credit


def test_year_rolls_back_for_dates_after_due_month_day():
    f = parse_fatura_text(FATURA)
    by_desc = {(i.date.day, i.date.month): i.date for i in f.items}
    assert by_desc[(28, 12)] == date(2026, 12, 28)  # fatura de janeiro, compra de dezembro
    assert by_desc[(3, 1)] == date(2027, 1, 3)
    assert by_desc[(20, 11)] == date(2026, 11, 20)


def test_sections_page_footer_and_dollar_notes_do_not_leak():
    f = parse_fatura_text(FATURA)
    sections = {i.section for i in f.items}
    assert sections == {"Pagamentos/Créditos", "Restaurantes", "Serviços", "Outros lançamentos", "Compras parceladas"}


def test_installments_and_country():
    f = parse_fatura_text(FATURA)
    dell = f.items[-1]
    assert (dell.installment_num, dell.installment_total) == (2, 12)
    assert dell.description == "DELL ELDORADO DO"
    openrouter = next(i for i in f.items if "OPENROUTER" in i.description)
    assert openrouter.country == "NY"
    iof = next(i for i in f.items if i.description.startswith("IOF"))
    assert iof.country is None and iof.amount == Decimal("-0.35")


def test_identical_lines_get_distinct_stable_keys():
    f = parse_fatura_text(FATURA)
    same = [i for i in f.items if i.date == date(2027, 1, 3)]
    assert len(same) == 2 and same[0].import_key != same[1].import_key
    assert [i.import_key for i in parse_fatura_text(FATURA).items] == [i.import_key for i in f.items]


@pytest.mark.parametrize("raw", [b"", b"%PDF-1.4 lixo"])
def test_rejects_non_pdf(raw):
    with pytest.raises(FaturaError):
        parse_fatura(raw)


def test_rejects_text_that_is_not_a_fatura():
    with pytest.raises(FaturaError):
        parse_fatura_text("só um texto qualquer")
