"""Cotação de criptomoedas em reais (CoinGecko, sem cadastro), com cache curto."""

import time
from decimal import Decimal

import httpx

COINS = {"BTC": ("bitcoin", "Bitcoin"), "ETH": ("ethereum", "Ethereum")}
_TTL = 60
_cache: tuple[float, dict[str, Decimal]] | None = None


async def quotes_brl() -> dict[str, Decimal]:
    """{'BTC': preço em R$, ...}; vazio se a cotação não estiver disponível."""
    global _cache
    if _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1]
    ids = ",".join(cid for cid, _ in COINS.values())
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://api.coingecko.com/api/v3/simple/price", params={"ids": ids, "vs_currencies": "brl"}
            )
            r.raise_for_status()
            data = r.json()
        out = {sym: Decimal(str(data[cid]["brl"])) for sym, (cid, _) in COINS.items() if cid in data}
    except (httpx.HTTPError, ValueError, KeyError):
        return _cache[1] if _cache else {}  # usa a última boa se a rede falhar
    _cache = (time.monotonic(), out)
    return out
