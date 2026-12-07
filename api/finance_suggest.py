"""
Sugestão de tipo (gasto/entrada/transferência/investimento) e categoria para um
lançamento importado. São palpites: a tela de revisão mostra e o usuário corrige.

Ordem: o que não é gasto nem renda primeiro (transferência, investimento), depois
salário, a categoria que o banco já deu à compra (fatura do BB) e, por fim, palavras-chave.
"""

import re
import unicodedata
from decimal import Decimal


def _norm(text: str) -> str:
    stripped = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn")


# Movimentação entre contas suas ou pagamento de fatura: mexe no saldo, não é gasto.
_TRANSFER = re.compile(
    r"rende facil|pagto cartao credito|pgto\. cash|pagamento recebido|open finance|"
    r"pagamento de fatura|pagamento da fatura|bradescard|mercado pago"
)
_INVESTMENT = re.compile(r"criptomoeda")
_IOF = re.compile(r"^iof\b|\biof - ")

# Categoria que o banco deu à compra na fatura do BB.
_SECTION = {
    "restaurantes": "food",
    "transporte": "transport",
    "viagens": "travel",
    "servicos": "subscriptions",
    "compras parceladas": "shopping",
}

_KEYWORDS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"ifood|ifd\*|restaurant|burger|mcdonald|sushi|delale|lanchonete|padaria|supermerc|mercadinho|atacad|hortifruti|assai|carrefour"), "food"),
    (re.compile(r"mercadolivre|mercado livre|amazon|magalu|shopee|aliexpress|shein|americanas"), "shopping"),
    (re.compile(r"\buber|\b99\b|auto posto|posto |estaciona"), "transport"),
    (re.compile(r"spotify|netflix|telecine|apple\.com/bill|microsoft|google|openrouter|paddle|youtube|prime"), "subscriptions"),
    (re.compile(r"farmacia|drogaria|drogasil|pacheco|raia"), "pharma"),
    (re.compile(r"\btim\b|claro|vivo|energia|celpa|agua|internet|boleto|multa contratual|juros de mora|encargos contratuais"), "bills"),
]


def suggest(
    description: str,
    amount: Decimal,
    *,
    institution: str = "",
    is_card: bool = False,
    section: str | None = None,
) -> tuple[str, str]:
    """(kind, category). `kind`: expense | income | transfer | investment."""
    text = _norm(description)
    inst = _norm(institution)

    if _TRANSFER.search(text):
        return "transfer", "other"
    # Pix do BB para o Nubank é você pagando o cartão/abastecendo a sua conta. Mas dentro do
    # extrato do Nubank, "NU PAGAMENTOS" é só o banco de outra pessoa.
    if "nu pagamentos" in text and "nubank" not in inst:
        return "transfer", "other"
    if _INVESTMENT.search(text):
        return "investment", "other"
    # Salário cai no BB como "Transferência recebida" (da conta salário), nunca como Pix.
    if amount > 0 and "brasil" in inst and "transferencia recebida" in text and "pix" not in text:
        return "income", "salary"
    if _IOF.search(text):
        return "expense", "bills"

    category = _SECTION.get(_norm(section or ""))
    if not category:
        category = next((cat for pattern, cat in _KEYWORDS if pattern.search(text)), "other")

    if amount > 0:
        # Estorno/cashback no cartão abate o gasto; entrada em conta é renda.
        return ("expense", category) if is_card else ("income", "extra_income" if category == "other" else category)
    return "expense", category
