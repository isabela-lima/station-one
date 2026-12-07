"""
Leitura da fatura do cartão do Banco do Brasil (PDF "Ourocard"), como baixada do app.

Só lê e normaliza, como `ofx_import`. Convenção de sinal igual à do OFX:
compra = negativo, pagamento/estorno/cashback = positivo. (No PDF é o contrário.)

O PDF traz a categoria que o próprio banco deu à compra (Restaurantes, Serviços,
Transporte, Viagens...), guardada em `section`: já ajuda a categorizar.
"""

import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from pypdf import PdfReader
from pypdf.errors import PyPdfError


class FaturaError(ValueError):
    """Arquivo que não é uma fatura do BB legível."""


@dataclass(frozen=True)
class FaturaItem:
    date: date
    description: str
    country: str | None
    amount: Decimal  # compra negativa; pagamento/estorno positivo
    section: str | None  # categoria do banco; "Pagamentos/Créditos" para créditos
    card_last4: str | None
    installment_num: int | None
    installment_total: int | None
    import_key: str

    @property
    def is_credit(self) -> bool:
        return self.amount > 0


@dataclass(frozen=True)
class Fatura:
    due: date
    closing: date | None  # "Fatura fechada em"
    total: Decimal  # "Total da Fatura": o que foi cobrado/pago
    previous_balance: Decimal
    items: list[FaturaItem] = field(default_factory=list)
    issuer: str = "bb"  # bb | mp

    @property
    def items_sum(self) -> Decimal:
        return sum((i.amount for i in self.items), Decimal("0"))

    @property
    def difference(self) -> Decimal:
        """0 quando os itens lidos fecham com o total impresso na fatura."""
        return self.previous_balance + (-self.items_sum) - self.total


_MONEY = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_ITEM = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})\s+(.+?)\s+(?:([A-Z]{{2}})\s+)?R\$\s*({_MONEY})\s*$")
_CARD = re.compile(r"\(Cartão\s+(\d{4})\)")
_PARC = re.compile(r"\s*\bPARC\s+(\d+)/(\d+)\b\s*", re.I)
_PREVIOUS = re.compile(rf"SALDO FATURA ANTERIOR\s+(?:[A-Z]{{2}}\s+)?R\$\s*({_MONEY})")
_TOTAL = re.compile(rf"Total da Fatura\s+R\$\s*({_MONEY})")
_DUE = re.compile(r"Vencimento.*?(\d{2})/(\d{2})/(\d{4})", re.S)
_CLOSING = re.compile(r"Fatura fechada em\s+(\d{2})/(\d{2})/(\d{4})")
_NOISE = re.compile(r"^(Página\s+\d+/\d+|\*\*\*|Cotação do Dólar|Data\s+Descrição|Total da Fatura|SALDO FATURA)", re.I)


def _money(value: str) -> Decimal:
    return Decimal(value.replace(".", "").replace(",", "."))


def _read_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(p.extract_text(extraction_mode="layout") or "" for p in reader.pages)
    except (PyPdfError, ValueError, KeyError) as exc:
        raise FaturaError("Não consegui ler este PDF.") from exc


def _year(day: int, month: int, due: date) -> int:
    # A fatura só lista compras até o vencimento: mês/dia depois dele é do ano anterior
    # (fatura de janeiro com compra de 28/12).
    return due.year if (month, day) <= (due.month, due.day) else due.year - 1


def parse_fatura(data: bytes) -> Fatura:
    return parse_fatura_text(_read_text(data))


def parse_fatura_text(text: str) -> Fatura:
    if "Total da Fatura" not in text or "Lançamentos nesta fatura" not in text:
        raise FaturaError("Não parece uma fatura de cartão do BB.")

    due_m = _DUE.search(text)
    total_m = _TOTAL.search(text)
    prev_m = _PREVIOUS.search(text)
    if not (due_m and total_m and prev_m):
        raise FaturaError("Fatura sem vencimento, total ou saldo anterior legível.")
    due = date(int(due_m[3]), int(due_m[2]), int(due_m[1]))

    body = text.split("Lançamentos nesta fatura", 1)[1]
    items: list[FaturaItem] = []
    seen: Counter[str] = Counter()
    section: str | None = None
    card: str | None = None
    for line in body.splitlines():
        if not line.strip():
            continue
        if card_m := _CARD.search(line):
            card = card_m[1]
            continue
        m = _ITEM.match(line)
        if not m:
            stripped = line.strip()
            # Linha sem data e sem valor = título de seção ("Restaurantes", ...).
            if "R$" not in stripped and not _NOISE.match(stripped) and len(stripped) < 40:
                section = stripped
            continue
        day, month = int(m[1]), int(m[2])
        printed = _money(m[5])
        desc = re.sub(r"\s{2,}", " ", m[3]).strip()
        parc = _PARC.search(desc)
        if parc:
            desc = re.sub(r"\s{2,}", " ", _PARC.sub(" ", desc)).strip()
        when = date(_year(day, month, due), month, day)
        base = hashlib.sha1(f"{card}|{when}|{desc}|{printed}".encode()).hexdigest()[:32]
        seen[base] += 1
        items.append(
            FaturaItem(
                date=when,
                description=desc,
                country=m[4],
                amount=-printed,
                section=section,
                card_last4=card,
                installment_num=int(parc[1]) if parc else None,
                installment_total=int(parc[2]) if parc else None,
                import_key=base if seen[base] == 1 else f"{base}#{seen[base]}",
            )
        )

    if not items:
        raise FaturaError("Nenhum lançamento encontrado na fatura.")
    closing_m = _CLOSING.search(text)
    closing = date(int(closing_m[3]), int(closing_m[2]), int(closing_m[1])) if closing_m else None
    return Fatura(due=due, closing=closing, total=_money(total_m[1]), previous_balance=_money(prev_m[1]), items=items)
