from datetime import date
from decimal import Decimal

import pytest

from bb_fatura import FaturaError
from bradescard_fatura import parse_bradescard_text
from finance_suggest import suggest

TEXT = """
Fatura mensal
AMAZON MASTERCARD PLATINUM  5373.63**.****.3014
  Total da fatura       Vencimento
 R$ 376,57              05/12/2026
Saldo anterior                       R$ 123,91
       Lançamentos                                                       Total parcelado
  22/06     AMAZONMKTPLC*ANDRESSAV SAO PAULO(05/05)                                   64,52
  05/11     MULTA CONTRATUAL DE ATRASO                                                                    2,48
  06/11     PAGAMENTO RECEBIDO - OBRIGADO                                                       123,91 -
  13/11     DL          *UberRides Sao Paulo     BRA                                                           309,57
Parcelamento da fatura
  01/01     NAO DEVE ENTRAR                                                  1,00
"""


def test_fecha_com_o_total_credito_com_sinal_e_parcela():
    f = parse_bradescard_text(TEXT)
    assert (f.due, f.total, f.issuer) == (date(2026, 12, 5), Decimal("376.57"), "bc")
    assert f.difference == 0 and len(f.items) == 4
    parc, multa, pago, uber = f.items
    assert (parc.amount, parc.installment_num, parc.installment_total) == (Decimal("-64.52"), 5, 5)
    assert pago.amount == Decimal("123.91")
    assert multa.amount == Decimal("-2.48")
    assert suggest(pago.description, pago.amount, institution="Bradescard", is_card=True)[0] == "transfer"
    assert suggest(multa.description, multa.amount, institution="Bradescard", is_card=True) == ("expense", "bills")
    assert suggest(uber.description, uber.amount, institution="Bradescard", is_card=True)[1] == "transport"


def test_rejeita_outro_pdf():
    with pytest.raises(FaturaError):
        parse_bradescard_text("qualquer coisa")


def test_preview_das_tres_faturas_monta_carteira_e_saldo():
    from bb_fatura import Fatura
    from mp_fatura import parse_mp_text
    from routers.finance.imports import _fatura_preview
    from tests.test_mp_fatura import TEXT as MP

    bc = _fatura_preview(parse_bradescard_text(TEXT))
    mp = _fatura_preview(parse_mp_text(MP))
    assert (bc.source, bc.wallet.name, bc.wallet.external_id) == ("bradescard-fatura", "Amazon Prime 3014", "bradescard:3014")
    assert (mp.source, mp.wallet.external_id) == ("mp-fatura", "mp-card:8939")
    assert bc.ledger_balance == Decimal("-376.57") and bc.warnings == []
