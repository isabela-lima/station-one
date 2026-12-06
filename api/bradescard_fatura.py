"""
Leitura da fatura do cartão Bradescard (Amazon Mastercard), PDF "Fatura mensal".

Mesma saída de `bb_fatura` (compra = negativo, pagamento = positivo). No PDF o crédito
vem com "-" depois do valor ("123,91 -"). Multa, juros e encargos de atraso aparecem como
lançamentos e entram como despesa.
"""

import hashlib
import re
from collections import Counter
from datetime import date

from bb_fatura import Fatura, FaturaError, FaturaItem, _money, _read_text

_MONEY = r"\d{1,3}(?:\.\d{3})*,\d{2}"
_TOTAL = re.compile(rf"Total da fatura.*?R\$\s*({_MONEY})\s+(\d{{2}})/(\d{{2}})/(\d{{4}})", re.S)
_PREVIOUS = re.compile(rf"Saldo anterior\s+R\$\s*({_MONEY})")
_CARD = re.compile(r"\.\*{4}\.(\d{4})")
_ITEM = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})\s+(.*?\S)\s{{2,}}({_MONEY})(\s+-)?(?=\s|$)")
_PARC = re.compile(r"\s*\((\d{2})/(\d{2})\)\s*$")


def is_bradescard_fatura(text: str) -> bool:
    return "Fatura mensal" in text and "Saldo anterior" in text and "Lançamentos" in text


def parse_bradescard_fatura(data: bytes) -> Fatura:
    return parse_bradescard_text(_read_text(data))


def parse_bradescard_text(text: str) -> Fatura:
    if not is_bradescard_fatura(text):
        raise FaturaError("Não parece uma fatura Bradescard.")
    total_m, prev_m = _TOTAL.search(text), _PREVIOUS.search(text)
    if not (total_m and prev_m):
        raise FaturaError("Fatura sem total, vencimento ou saldo anterior legível.")
    due = date(int(total_m[4]), int(total_m[3]), int(total_m[2]))
    card_m = _CARD.search(text)
    card = card_m[1] if card_m else None

    body = text.split("Lançamentos", 1)[1].split("Parcelamento da fatura", 1)[0]
    items: list[FaturaItem] = []
    seen: Counter[str] = Counter()
    for line in body.splitlines():
        m = _ITEM.match(line)
        if not m:
            continue
        day, month = int(m[1]), int(m[2])
        desc = re.sub(r"\s{2,}", " ", m[3]).strip()
        parc = _PARC.search(desc)
        if parc:
            desc = _PARC.sub("", desc).strip()
        value = _money(m[4])
        amount = value if m[5] else -value
        year = due.year if (month, day) <= (due.month, due.day) else due.year - 1
        when = date(year, month, day)
        base = hashlib.sha1(f"bc|{card}|{when}|{desc}|{amount}".encode()).hexdigest()[:32]
        seen[base] += 1
        items.append(
            FaturaItem(
                date=when, description=desc, country=None, amount=amount,
                section="Pagamentos/Créditos" if m[5] else None, card_last4=card,
                installment_num=int(parc[1]) if parc else None, installment_total=int(parc[2]) if parc else None,
                import_key=base if seen[base] == 1 else f"{base}#{seen[base]}",
            )
        )
    if not any(i.amount < 0 for i in items):
        raise FaturaError("Nenhum lançamento encontrado na fatura.")
    return Fatura(
        due=due, closing=None, total=_money(total_m[1]), previous_balance=_money(prev_m[1]), items=items, issuer="bc"
    )
