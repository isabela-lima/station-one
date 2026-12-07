from datetime import date
from decimal import Decimal

import pytest

from bb_fatura import FaturaError
from mp_fatura import parse_mp_text

TEXT = """
Total a pagar                 Vence em
R$ 289,78                     04/12/2026
Total da fatura de outubro                    R$ 408,22
Fechamento da fatura                                29/11/2026
Vencimento: 04/12/2026
Detalhes de consumo
Mercado Pago
  03/11       Pagamento da fatura de novembro/2026                                                          R$ 408,22
Cartão Visa [************8939]
  05/09       MERCADOLIVRE*MERCADOLIVRE                                            Parcela 3 de 3             R$ 81,49
  13/11       MERCADOLIVRE*MERCADOLI                                                                         R$ 38,76
  13/11       MERCADOLIVRE*MERCADOLI                                               Parcela 1 de 3            R$ 46,60
  05/07       MERCADOLIVRE*MERCADOLIVRE                                           Parcela 5 de 10            R$ 122,93
"""


def test_fecha_com_o_total_e_le_parcelas_e_pagamento():
    f = parse_mp_text(TEXT)
    assert (f.due, f.closing, f.total, f.issuer) == (date(2026, 12, 4), date(2026, 11, 29), Decimal("289.78"), "mp")
    assert f.difference == 0
    pay = f.items[0]
    assert pay.amount == Decimal("408.22") and pay.card_last4 is None
    parcela = next(i for i in f.items if i.amount == Decimal("-81.49"))
    assert (parcela.installment_num, parcela.installment_total, parcela.card_last4) == (3, 3, "8939")
    assert parcela.date == date(2026, 9, 5)  # ano deduzido pelo vencimento
    assert len({i.import_key for i in f.items}) == len(f.items)


def test_rejeita_o_que_nao_e_fatura_mp():
    with pytest.raises(FaturaError):
        parse_mp_text("Total da Fatura Lançamentos nesta fatura")
