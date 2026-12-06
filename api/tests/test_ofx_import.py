from datetime import date
from decimal import Decimal

import pytest

from ofx_import import OFXError, parse_ofx

# Amostras sintéticas no formato real de cada banco (sem dados pessoais).

BB = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX>
  <SIGNONMSGSRSV1><SONRS><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS>
    <FI><ORG>Banco do Brasil</ORG><FID>1</FID></FI></SONRS></SIGNONMSGSRSV1>
  <BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STMTRS>
    <CURDEF>BRL</CURDEF>
    <BANKACCTFROM><BANKID>1</BANKID><BRANCHID>0000-0</BRANCHID><ACCTID>11111-1</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM>
    <BANKTRANLIST>
      <DTSTART>20261201000000[-3:BRT]</DTSTART>
      <DTEND>20270110000000[-3:BRT]</DTEND>
      <STMTTRN>
        <TRNTYPE>DEBIT</TRNTYPE>
        <DTPOSTED>20270105000000[-3:BRT]</DTPOSTED>
        <TRNAMT>-12.00</TRNAMT>
        <FITID>20270105112000</FITID>
        <NAME>Compra com Cartão</NAME>
        <MEMO>30/12 16:55 BURGER KING</MEMO>
      </STMTTRN>
      <STMTTRN>
        <TRNTYPE>DEBIT</TRNTYPE>
        <DTPOSTED>20270105000000[-3:BRT]</DTPOSTED>
        <TRNAMT>-14.00</TRNAMT>
        <FITID>20270105114000</FITID>
        <NAME>Pix - Enviado</NAME>
        <MEMO>03/01 10:00 LOJA A</MEMO>
      </STMTTRN>
      <STMTTRN>
        <TRNTYPE>DEBIT</TRNTYPE>
        <DTPOSTED>20270105000000[-3:BRT]</DTPOSTED>
        <TRNAMT>-14.00</TRNAMT>
        <FITID>20270105114000</FITID>
        <NAME>Pix - Enviado</NAME>
        <MEMO>03/01 11:00 LOJA B</MEMO>
      </STMTTRN>
      <STMTTRN>
        <TRNTYPE>CREDIT</TRNTYPE>
        <DTPOSTED>20270106000000[-3:BRT]</DTPOSTED>
        <TRNAMT>100.50</TRNAMT>
        <FITID>20270106100500</FITID>
        <NAME>BB Rende Fácil</NAME>
        <MEMO>Rende Facil</MEMO>
      </STMTTRN>
    </BANKTRANLIST>
    <LEDGERBAL><BALAMT>74.50</BALAMT><DTASOF>20270110000000[-3:BRT]</DTASOF></LEDGERBAL>
  </STMTRS></STMTTRNRS></BANKMSGSRSV1>
</OFX>
""".encode("cp1252")

NUBANK = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:UTF-8
CHARSET:NONE
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE
<OFX>
<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS>
<FI><ORG>NU PAGAMENTOS S.A.</ORG><FID>260</FID></FI></SONRS></SIGNONMSGSRSV1>
<BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STMTRS>
<CURDEF>BRL</CURDEF>
<BANKACCTFROM><BANKID>0260</BANKID><BRANCHID>1</BRANCHID><ACCTID>22222222-2</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM>
<BANKTRANLIST>
<DTSTART>20261101000000[-3:BRT]</DTSTART>
<DTEND>20261130000000[-3:BRT]</DTEND>
<STMTTRN>
<TRNTYPE>DEBIT</TRNTYPE>
<DTPOSTED>20261103000000[-3:BRT]</DTPOSTED>
<TRNAMT>-157.00</TRNAMT>
<FITID>6ae9b7df-c423-4a29-b24d-0bfa5518b26b</FITID>
<MEMO>Transferência enviada pelo Pix - Fulano de Tal (Transferência enviada)</MEMO>
</STMTTRN>
<STMTTRN>
<TRNTYPE>CREDIT</TRNTYPE>
<DTPOSTED>20261103000000[-3:BRT]</DTPOSTED>
<TRNAMT>448.09</TRNAMT>
<FITID>6ae9b854-4c22-4682-b2be-6cab5aef19af</FITID>
<MEMO>Venda de criptomoedas</MEMO>
</STMTTRN>
</BANKTRANLIST>
<LEDGERBAL><BALAMT>1000.00</BALAMT><DTASOF>20261130000000[-3:BRT]</DTASOF></LEDGERBAL>
</STMTRS></STMTTRNRS></BANKMSGSRSV1>
</OFX>
""".encode("utf-8")


def test_bb_cp1252_accents_account_and_balance():
    s = parse_ofx(BB)
    assert s.org == "Banco do Brasil"
    assert (s.bank_id, s.account_id, s.account_type, s.currency) == ("1", "11111-1", "CHECKING", "BRL")
    assert (s.start, s.end) == (date(2026, 12, 1), date(2027, 1, 10))
    assert s.ledger_balance == Decimal("74.50")
    assert len(s.transactions) == 4
    assert s.transactions[0].name == "Compra com Cartão"  # acento íntegro (cp1252)
    assert s.total == Decimal("60.50")


def test_bb_purchase_date_comes_from_memo_and_handles_year_rollover():
    first, second = parse_ofx(BB).transactions[:2]
    # lançada em 05/01/2027, compra em 30/12 → ano anterior
    assert first.posted == date(2027, 1, 5)
    assert first.occurred_on == date(2026, 12, 30)
    assert first.date == date(2026, 12, 30)
    assert second.occurred_on == date(2027, 1, 3)


def test_bb_without_timestamp_in_memo_falls_back_to_posted():
    rende = parse_ofx(BB).transactions[3]
    assert rende.occurred_on is None
    assert rende.date == rende.posted == date(2027, 1, 6)


def test_bb_fitid_collision_still_gets_distinct_keys():
    a, b = parse_ofx(BB).transactions[1:3]
    assert a.fitid == b.fitid  # o BB repete o FITID (data + valor)
    assert a.import_key != b.import_key


def test_identical_rows_in_one_file_get_ordinal_and_are_stable_across_runs():
    row = (
        "<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261103</DTPOSTED><TRNAMT>-5.00</TRNAMT>"
        "<FITID>x</FITID><MEMO>Café</MEMO></STMTTRN>"
    )
    raw = BB.decode("cp1252").replace("<STMTTRN>", row + row + "<STMTTRN>", 1).encode("cp1252")
    keys = [t.import_key for t in parse_ofx(raw).transactions]
    assert len(keys) == len(set(keys)) == 6
    assert [t.import_key for t in parse_ofx(raw).transactions] == keys


def test_nubank_utf8_and_uuid_fitid():
    s = parse_ofx(NUBANK)
    assert s.org == "NU PAGAMENTOS S.A."
    assert s.account_id == "22222222-2"
    assert s.ledger_balance == Decimal("1000.00")
    pix, venda = s.transactions
    assert pix.amount == Decimal("-157.00") and pix.kind == "DEBIT"
    assert pix.description == "Transferência enviada pelo Pix - Fulano de Tal (Transferência enviada)"
    assert pix.occurred_on is None
    assert venda.amount == Decimal("448.09")
    # saldo anterior ao período = saldo final − soma dos lançamentos
    assert s.ledger_balance - s.total == Decimal("708.91")


def test_description_does_not_repeat_name_inside_memo():
    t = parse_ofx(BB).transactions[0]
    assert t.description == "Compra com Cartão — 30/12 16:55 BURGER KING"


@pytest.mark.parametrize("raw", [b"", b"nao e um ofx", b"<OFX><CREDITCARDMSGSRSV1></CREDITCARDMSGSRSV1></OFX>"])
def test_rejects_non_statements(raw):
    with pytest.raises(OFXError):
        parse_ofx(raw)


NUBANK_CARD = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
ENCODING:USASCII
CHARSET:1252
<OFX>
<SIGNONMSGSRSV1><SONRS><FI><ORG>NU PAGAMENTOS S.A.</ORG></FI></SONRS></SIGNONMSGSRSV1>
<CREDITCARDMSGSRSV1><CCSTMTTRNRS><CCSTMTRS>
<CURDEF>BRL</CURDEF>
<CCACCTFROM><ACCTID>5f4d1e68-0000-0000-0000-000000000000</ACCTID></CCACCTFROM>
<BANKTRANLIST>
<DTSTART>20261124000000[-3:BRT]</DTSTART>
<DTEND>20261225000000[-3:BRT]</DTEND>
<STMTTRN><TRNTYPE>CREDIT</TRNTYPE><DTPOSTED>20261129000000[-3:BRT]</DTPOSTED><TRNAMT>3.97</TRNAMT>
<FITID>a-1</FITID><MEMO>Crédito de "APPLE.COM/BILL" (Apple)</MEMO></STMTTRN>
<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261124000000[-3:BRT]</DTPOSTED><TRNAMT>-447.49</TRNAMT>
<FITID>a-2</FITID><MEMO>Loja*Exemplo - Parcela 9/10</MEMO></STMTTRN>
<STMTTRN><TRNTYPE>DEBIT</TRNTYPE><DTPOSTED>20261130000000[-3:BRT]</DTPOSTED><TRNAMT>-10.00</TRNAMT>
<FITID>a-3</FITID><MEMO>App da Sorte</MEMO></STMTTRN>
</BANKTRANLIST>
<LEDGERBAL><BALAMT>-457.49</BALAMT><DTASOF>20261225000000[-3:BRT]</DTASOF></LEDGERBAL>
</CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1>
</OFX>
""".encode("utf-8")  # o cabeçalho diz 1252, mas o Nubank manda UTF-8 de verdade


def test_credit_card_statement_with_lying_charset_and_installments():
    s = parse_ofx(NUBANK_CARD)
    assert s.account_type == "CREDITCARD"
    assert s.account_id.startswith("5f4d1e68")
    assert s.transactions[0].description == 'Crédito de "APPLE.COM/BILL" (Apple)'  # sem mojibake
    parcela, avista = s.transactions[1], s.transactions[2]
    assert (parcela.installment_num, parcela.installment_total) == (9, 10)
    assert avista.installment_num is None
