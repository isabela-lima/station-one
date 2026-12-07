"""
Leitura da fatura do cartão Mercado Pago (PDF baixado do app).

Mesmo formato de saída de `bb_fatura` (compra = negativo, pagamento = positivo), para
o resto da importação tratar as duas iguais.
"""

import hashlib
import re
from collections import Counter
from datetime import date
from decimal import Decimal

from bb_fatura import Fatura, FaturaError, FaturaItem, _money, _read_text

_MONEY = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_TOTAL = re.compile(rf"Total a pagar.*?R\$\s*({_MONEY})", re.S)
_PREVIOUS = re.compile(rf"Total da fatura de \w+\s+R\$\s*({_MONEY})", re.I)
_DUE = re.compile(r"Vencimento:\s*(\d{2})/(\d{2})/(\d{4})")
_CLOSING = re.compile(r"Fechamento da fatura\s+(\d{2})/(\d{2})/(\d{4})")
_CARD = re.compile(r"Cart[aã]o\s+\w+\s+\[\*+(\d{4})\]")
_PAYMENT = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})\s+Pagamento da fatura.*?R\$\s*({_MONEY})\s*$")
_ITEM = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})\s+(.+?)\s{{2,}}(?:Parcela\s+(\d+)\s+de\s+(\d+)\s+)?R\$\s*({_MONEY})\s*$")


def is_mp_fatura(text: str) -> bool:
    return "Detalhes de consumo" in text and "Total a pagar" in text and "Mercado Pago" in text


def parse_mp_fatura(data: bytes) -> Fatura:
    return parse_mp_text(_read_text(data))


def _year(day: int, month: int, due: date) -> int:
    return due.year if (month, day) <= (due.month, due.day) else due.year - 1


def parse_mp_text(text: str) -> Fatura:
    if not is_mp_fatura(text):
        raise FaturaError("Não parece uma fatura do cartão Mercado Pago.")
    due_m, total_m, prev_m = _DUE.search(text), _TOTAL.search(text), _PREVIOUS.search(text)
    if not (due_m and total_m and prev_m):
        raise FaturaError("Fatura sem vencimento, total ou valor anterior legível.")
    due = date(int(due_m[3]), int(due_m[2]), int(due_m[1]))

    card = None
    items: list[FaturaItem] = []
    seen: Counter[str] = Counter()

    def add(day: int, month: int, desc: str, amount: Decimal, section: str | None, parc) -> None:
        when = date(_year(day, month, due), month, day)
        base = hashlib.sha1(f"mp|{card}|{when}|{desc}|{amount}|{parc}".encode()).hexdigest()[:32]
        seen[base] += 1
        items.append(
            FaturaItem(
                date=when, description=desc, country=None, amount=amount, section=section, card_last4=card,
                installment_num=int(parc[0]) if parc else None, installment_total=int(parc[1]) if parc else None,
                import_key=base if seen[base] == 1 else f"{base}#{seen[base]}",
            )
        )

    body = text.split("Detalhes de consumo", 1)[1]
    for line in body.splitlines():
        if card_m := _CARD.search(line):
            card = card_m[1]
            continue
        if pay := _PAYMENT.match(line):
            add(int(pay[1]), int(pay[2]), "Pagamento da fatura", _money(pay[3]), "Pagamentos/Créditos", None)
            continue
        if card and (m := _ITEM.match(line)):
            desc = re.sub(r"\s{2,}", " ", m[3]).strip()
            add(int(m[1]), int(m[2]), desc, -_money(m[6]), None, (m[4], m[5]) if m[4] else None)
    if not any(i.amount < 0 for i in items):
        raise FaturaError("Nenhum lançamento encontrado na fatura.")
    closing_m = _CLOSING.search(text)
    closing = date(int(closing_m[3]), int(closing_m[2]), int(closing_m[1])) if closing_m else None
    return Fatura(
        due=due, closing=closing, total=_money(total_m[1]), previous_balance=_money(prev_m[1]), items=items,
        issuer="mp",
    )
