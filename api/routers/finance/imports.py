from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, UploadFile, status
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from bb_fatura import Fatura, FaturaError, parse_fatura
from deps import CurrentUser, DB
from finance_suggest import suggest
from models.finance import Transaction, Wallet
from ofx_import import OFXError, OFXStatement, parse_ofx
from schemas.finance_import import ImportCommit, ImportPreview, ImportResult, ImportRow, WalletMatch

router = APIRouter(prefix="/finance/import", tags=["finance"])

MAX_BYTES = 10 * 1024 * 1024


def _institution(org: str | None) -> str:
    org = (org or "").strip()
    if "nu pagamentos" in org.lower():
        return "Nubank"
    return org.title() if org.isupper() else (org or "Banco")


def _ofx_preview(s: OFXStatement) -> ImportPreview:
    inst = _institution(s.org)
    is_card = s.account_type == "CREDITCARD"
    rows = []
    for t in s.transactions:
        kind, category = suggest(t.description, t.amount, institution=inst, is_card=is_card)
        rows.append(
            ImportRow(
                key=t.import_key, date=t.date, description=t.description, amount=t.amount,
                kind=kind, category=category,
                installment_num=t.installment_num, installment_total=t.installment_total,
            )
        )
    if is_card:
        wallet = WalletMatch(
            id=None, name=f"{inst} — cartão", type="card", emoji="💳", institution=inst,
            external_id=f"ofx-card:{s.org}:{s.account_id}",
        )
        source, title = "ofx-card", f"{inst} · fatura do cartão"
    else:
        wallet = WalletMatch(
            id=None, name=f"{inst} — conta", type="cash", emoji="🏦", institution=inst,
            external_id=f"ofx:{s.bank_id or s.org}:{s.account_id}",
        )
        source, title = "ofx-account", f"{inst} · extrato da conta"

    opening = None
    opening_date = None
    if not is_card and s.ledger_balance is not None:
        # Saldo do app = soma dos lançamentos; o que faltar para chegar no saldo do banco
        # é o que já havia antes do período do extrato.
        opening = s.ledger_balance - s.total
        opening_date = (s.start or min(r.date for r in rows) if rows else None)
        opening_date = opening_date - timedelta(days=1) if opening_date else None
    return ImportPreview(
        source=source, title=title, period_start=s.start, period_end=s.end,
        wallet=wallet, opening_balance=opening, opening_date=opening_date, rows=rows,
    )


def _fatura_preview(f: Fatura) -> ImportPreview:
    last4 = next((i.card_last4 for i in f.items if i.card_last4), "0000")
    rows = []
    for i in f.items:
        kind, category = suggest(i.description, i.amount, institution="Banco do Brasil", is_card=True, section=i.section)
        rows.append(
            ImportRow(
                key=i.import_key, date=i.date, description=i.description, amount=i.amount,
                kind=kind, category=category, section=i.section,
                installment_num=i.installment_num, installment_total=i.installment_total,
            )
        )
    warnings = []
    if f.difference != 0:
        warnings.append(
            f"Os lançamentos lidos não fecham com o total da fatura (diferença de R$ {f.difference:.2f}). "
            "Confira antes de confirmar."
        )
    return ImportPreview(
        source="bb-fatura", title=f"BB · fatura com vencimento em {f.due:%d/%m/%Y}",
        period_start=min(r.date for r in rows), period_end=f.due,
        wallet=WalletMatch(
            id=None, name=f"BB Ourocard {last4}", type="card", emoji="💳",
            institution="Banco do Brasil", external_id=f"bb-card:{last4}",
        ),
        warnings=warnings, rows=rows,
    )


async def _attach_existing(db: DB, uid: UUID, preview: ImportPreview) -> None:
    """Liga a carteira já existente (mesmo external_id) e marca o que já foi importado."""
    wallet = (
        await db.execute(
            select(Wallet).where(Wallet.user_id == uid, Wallet.external_id == preview.wallet.external_id)
        )
    ).scalar_one_or_none()
    if not wallet:
        return
    preview.wallet.id = wallet.id
    preview.wallet.name, preview.wallet.emoji = wallet.name, wallet.emoji
    have = set(
        (
            await db.execute(
                select(Transaction.import_key).where(
                    Transaction.wallet_id == wallet.id,
                    Transaction.import_key.in_([r.key for r in preview.rows]),
                )
            )
        ).scalars()
    )
    for r in preview.rows:
        r.duplicate = r.key in have
    # Saldo inicial só vale na primeira importação (carteira sem lançamento nenhum).
    count = (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.wallet_id == wallet.id))).scalar()
    if count:
        preview.opening_balance = preview.opening_date = None


@router.post("/preview", response_model=ImportPreview)
async def preview_import(user_id: CurrentUser, db: DB, file: UploadFile):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo grande demais (máx. 10 MB).")
    try:
        if data[:5] == b"%PDF-":
            preview = _fatura_preview(parse_fatura(data))
        else:
            preview = _ofx_preview(parse_ofx(data))
    except (OFXError, FaturaError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    await _attach_existing(db, UUID(user_id), preview)
    return preview


@router.post("/commit", response_model=ImportResult)
async def commit_import(user_id: CurrentUser, db: DB, body: ImportCommit):
    uid = UUID(user_id)
    created = False
    if body.wallet_id:
        wallet = (
            await db.execute(select(Wallet).where(Wallet.id == body.wallet_id, Wallet.user_id == uid))
        ).scalar_one_or_none()
        if not wallet:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Carteira não encontrada.")
    else:
        spec = body.new_wallet
        wallet = None
        if spec.external_id:  # mesmo arquivo importado em outra aba: reaproveita
            wallet = (
                await db.execute(select(Wallet).where(Wallet.user_id == uid, Wallet.external_id == spec.external_id))
            ).scalar_one_or_none()
        if not wallet:
            wallet = Wallet(user_id=uid, **spec.model_dump())
            db.add(wallet)
            await db.flush()
            created = True

    had_transactions = (
        False if created
        else bool((await db.execute(select(func.count()).select_from(Transaction).where(Transaction.wallet_id == wallet.id))).scalar())
    )

    values = [
        dict(
            user_id=uid, wallet_id=wallet.id, amount=r.amount, currency=wallet.currency,
            category=r.category, kind=r.kind, description=r.description, date=r.date,
            import_key=r.key, installment_num=r.installment_num, total_installments=r.installment_total,
        )
        for r in body.rows
    ]
    imported = 0
    if values:
        stmt = (
            pg_insert(Transaction)
            .values(values)
            .on_conflict_do_nothing(index_elements=["wallet_id", "import_key"], index_where=text("import_key is not null"))
            .returning(Transaction.id)
        )
        imported = len((await db.execute(stmt)).all())

    opening_added = False
    if body.opening_balance and body.opening_date and not had_transactions:
        stmt = (
            pg_insert(Transaction)
            .values(
                user_id=uid, wallet_id=wallet.id, amount=body.opening_balance, currency=wallet.currency,
                category="other", kind="adjustment", description="Saldo inicial", date=body.opening_date,
                import_key=f"opening:{wallet.id}",
            )
            .on_conflict_do_nothing(index_elements=["wallet_id", "import_key"], index_where=text("import_key is not null"))
            .returning(Transaction.id)
        )
        opening_added = bool((await db.execute(stmt)).first())

    return ImportResult(
        wallet_id=wallet.id, imported=imported, skipped=len(values) - imported, opening_balance_added=opening_added
    )
