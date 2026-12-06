"""Cotação de criptomoedas em reais (CoinGecko, sem cadastro), com cache curto."""

import asyncio
import logging
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from database import AsyncSessionLocal
from models.finance import CryptoQuote

COINS = {"BTC": ("bitcoin", "Bitcoin"), "ETH": ("ethereum", "Ethereum")}
_TTL = 60
_FAIL_TTL = 30  # depois de uma falha, não tenta de novo por um tempo (não trava as telas)
_cache: tuple[float, dict[str, Decimal]] | None = None
_failed_at = 0.0


async def quotes_brl() -> dict[str, Decimal]:
    """{'BTC': preço em R$, ...}; vazio se a cotação não estiver disponível."""
    global _cache, _failed_at
    if _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1]
    if time.monotonic() - _failed_at < _FAIL_TTL:
        return _cache[1] if _cache else {}
    ids = ",".join(cid for cid, _ in COINS.values())
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(
                "https://api.coingecko.com/api/v3/simple/price", params={"ids": ids, "vs_currencies": "brl"}
            )
            r.raise_for_status()
            data = r.json()
        out = {sym: Decimal(str(data[cid]["brl"])) for sym, (cid, _) in COINS.items() if cid in data}
    except (httpx.HTTPError, ValueError, KeyError):
        _failed_at = time.monotonic()
        return _cache[1] if _cache else {}  # usa a última boa se a rede falhar
    _cache = (time.monotonic(), out)
    return out


def today_br() -> date:
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


async def snapshot() -> None:
    """Grava (ou atualiza) a cotação de hoje. Chamado de tempos em tempos pela API."""
    prices = await quotes_brl()
    if not prices:
        return
    day = today_br()
    async with AsyncSessionLocal() as db:
        for symbol, price in prices.items():
            stmt = insert(CryptoQuote).values(symbol=symbol, day=day, price_brl=price)
            await db.execute(
                stmt.on_conflict_do_update(index_elements=["symbol", "day"], set_={"price_brl": stmt.excluded.price_brl})
            )
        await db.commit()


async def snapshot_loop(every_seconds: int = 6 * 3600) -> None:
    while True:
        try:
            await snapshot()
        except Exception:  # rede/banco fora do ar: tenta de novo no próximo ciclo
            logging.getLogger("station_one").warning("não consegui gravar a cotação de cripto", exc_info=True)
        await asyncio.sleep(every_seconds)


async def history(db, days: int = 30) -> dict[str, dict[date, Decimal]]:
    """{'BTC': {dia: preço}, ...} dos últimos `days` dias."""
    since = today_br() - timedelta(days=days)
    rows = (await db.execute(select(CryptoQuote).where(CryptoQuote.day >= since))).scalars().all()
    out: dict[str, dict[date, Decimal]] = {}
    for r in rows:
        out.setdefault(r.symbol, {})[r.day] = r.price_brl
    return out
