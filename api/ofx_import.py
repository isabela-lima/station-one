"""
Leitura de extratos OFX (BB, Nubank e qualquer banco que exporte OFX 1.x/SGML).

Só lê e normaliza: não toca no banco. Quem importa decide o que gravar.

Pontos que os extratos reais mostraram:
- A codificação varia e o cabeçalho não é confiável: o BB vem em cp1252; o Nubank em UTF-8
  (o cartão dele declara `CHARSET:1252` e é UTF-8 mesmo).
- O FITID do BB NÃO é único: é a data + o valor ("2026110304196040"), então dois
  lançamentos do mesmo valor no mesmo dia colidem. Por isso `import_key` mistura
  o FITID com o resto dos campos, e repetidos idênticos ganham um ordinal.
- No BB, a data real da compra vem no início do MEMO ("06/11 14:55 MCDONALD39S");
  a DTPOSTED é a data em que o banco lançou (pode ser dias depois).
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation


class OFXError(ValueError):
    """Arquivo que não é um extrato OFX legível."""


@dataclass(frozen=True)
class OFXTransaction:
    fitid: str
    posted: date  # DTPOSTED: quando o banco lançou
    amount: Decimal  # + entrada, - saída
    name: str | None
    memo: str | None
    kind: str | None  # TRNTYPE (CREDIT/DEBIT/...)
    occurred_on: date | None  # data real, quando o MEMO traz (BB)
    import_key: str  # chave estável para não importar duas vezes
    installment_num: int | None = None  # "Parcela 9/10" (cartão do Nubank)
    installment_total: int | None = None

    @property
    def description(self) -> str:
        """Texto único para exibir/categorizar: NAME e MEMO sem repetição."""
        parts = [p for p in (self.name, self.memo) if p]
        if len(parts) == 2 and parts[1].lower().startswith(parts[0].lower()):
            parts = parts[1:]
        return " — ".join(parts)

    @property
    def date(self) -> date:
        return self.occurred_on or self.posted


@dataclass(frozen=True)
class OFXStatement:
    org: str | None
    bank_id: str | None
    branch_id: str | None
    account_id: str
    account_type: str | None
    currency: str
    start: date | None
    end: date | None
    ledger_balance: Decimal | None
    ledger_date: date | None
    transactions: list[OFXTransaction] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((t.amount for t in self.transactions), Decimal("0"))


# ─── Decodificação e leitura de tags ──────────────────────

def decode_ofx(data: bytes) -> str:
    # O cabeçalho mente: o cartão do Nubank declara CHARSET:1252 mas vem em UTF-8.
    # UTF-8 estrito primeiro (texto cp1252 com acento quase nunca é UTF-8 válido),
    # e cp1252 como alternativa (BB).
    for enc in ("utf-8", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")  # nunca falha


_TAG = re.compile(r"<([A-Za-z0-9.]+)>([^<\r\n]*)")


def _fields(block: str) -> dict[str, str]:
    """Primeira ocorrência de cada tag-folha do bloco (SGML, fechadas ou não)."""
    out: dict[str, str] = {}
    for tag, value in _TAG.findall(block):
        value = value.strip()
        if value and tag.upper() not in out:
            out[tag.upper()] = value
    return out


def _date(value: str | None) -> date | None:
    if not value:
        return None
    m = re.match(r"(\d{4})(\d{2})(\d{2})", value)
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _amount(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None


# "06/11 14:55 MCDONALD39S" → (6, 11)
_MEMO_WHEN = re.compile(r"^\s*(\d{2})/(\d{2})\s+\d{2}:\d{2}\b")


def _occurred_on(memo: str | None, posted: date) -> date | None:
    m = _MEMO_WHEN.match(memo or "")
    if not m:
        return None
    day, month = int(m[1]), int(m[2])
    # O memo não traz o ano: a compra nunca é depois do lançamento, então um mês
    # "maior" que o do lançamento só pode ser do ano anterior (compra em dez, lançada em jan).
    year = posted.year - 1 if month > posted.month else posted.year
    try:
        return date(year, month, day)
    except ValueError:
        return None


# "Mercadolivre*Mercadol - Parcela 9/10"
_INSTALLMENT = re.compile(r"\s*-?\s*parcela\s+(\d+)\s*/\s*(\d+)\s*$", re.I)


def _installment(memo: str | None) -> tuple[int, int] | None:
    m = _INSTALLMENT.search(memo or "")
    return (int(m[1]), int(m[2])) if m else None


def _key(account_id: str, t: dict[str, str], posted: date, amount: Decimal) -> str:
    raw = "|".join(
        [account_id, t.get("FITID", ""), posted.isoformat(), str(amount), t.get("NAME", ""), t.get("MEMO", "")]
    )
    return hashlib.sha1(raw.encode()).hexdigest()[:32]


# ─── Entrada principal ───────────────────────────────────

_STMTTRN = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", re.S | re.I)


def parse_ofx(data: bytes) -> OFXStatement:
    text = decode_ofx(data)
    if "<OFX>" not in text.upper():
        raise OFXError("Não parece um arquivo OFX.")

    stmt = re.search(r"<(CC)?STMTRS>", text, re.I)
    if not stmt:
        raise OFXError("Este OFX não tem extrato de conta nem de cartão (talvez seja de investimentos).")
    is_card = bool(stmt.group(1))
    head_end = stmt.start()
    header = _fields(text[:head_end])
    body = text[head_end:]

    tran_list = body.upper().find("<BANKTRANLIST>")
    acct = _fields(body[: tran_list if tran_list >= 0 else len(body)])
    account_id = acct.get("ACCTID")
    if not account_id:
        raise OFXError("OFX sem número de conta (ACCTID).")

    list_part = body[tran_list:] if tran_list >= 0 else ""
    list_head = _fields(list_part.split("<STMTTRN>", 1)[0])

    transactions: list[OFXTransaction] = []
    seen: Counter[str] = Counter()
    for block in _STMTTRN.findall(list_part):
        t = _fields(block)
        posted = _date(t.get("DTPOSTED"))
        amount = _amount(t.get("TRNAMT"))
        if posted is None or amount is None:
            raise OFXError(f"Lançamento ilegível no OFX: {block.strip()[:80]!r}")
        base = _key(account_id, t, posted, amount)
        seen[base] += 1  # idênticos no mesmo arquivo viram ...#2, ...#3
        key = base if seen[base] == 1 else f"{base}#{seen[base]}"
        memo = t.get("MEMO")
        inst = _installment(memo)
        transactions.append(
            OFXTransaction(
                fitid=t.get("FITID", ""),
                posted=posted,
                amount=amount,
                name=t.get("NAME"),
                memo=memo,
                kind=t.get("TRNTYPE"),
                occurred_on=_occurred_on(memo, posted),
                import_key=key,
                installment_num=inst[0] if inst else None,
                installment_total=inst[1] if inst else None,
            )
        )

    ledger = _fields(body.split("<LEDGERBAL>", 1)[1].split("</LEDGERBAL>", 1)[0]) if "<LEDGERBAL>" in body else {}
    return OFXStatement(
        org=header.get("ORG"),
        bank_id=acct.get("BANKID"),
        branch_id=acct.get("BRANCHID"),
        account_id=account_id,
        account_type="CREDITCARD" if is_card else acct.get("ACCTTYPE"),
        currency=acct.get("CURDEF") or _fields(body[:200]).get("CURDEF") or "BRL",
        start=_date(list_head.get("DTSTART")),
        end=_date(list_head.get("DTEND")),
        ledger_balance=_amount(ledger.get("BALAMT")),
        ledger_date=_date(ledger.get("DTASOF")),
        transactions=transactions,
    )
