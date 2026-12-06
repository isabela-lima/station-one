from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, UploadFile, status
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from bb_fatura import Fatura, FaturaError, _read_text, parse_fatura_text
from bradescard_fatura import is_bradescard_fatura, parse_bradescard_text
from mp_fatura import is_mp_fatura, parse_mp_text
from deps import CurrentUser, DB
from finance_suggest import suggest
from finance_balance import wallet_balance
from models.finance import BalanceCheckpoint, Transaction, Wallet
from ofx_import import _INSTALLMENT, OFXError, OFXStatement, parse_ofx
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
        desc = _INSTALLMENT.sub("", t.description) if t.installment_num else t.description
        rows.append(
            ImportRow(
                key=t.import_key, date=t.date, description=desc, amount=t.amount,
                kind=kind, category=category, posted=t.posted,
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

    return ImportPreview(
        source=source, title=title, period_start=s.start, period_end=s.end, wallet=wallet,
        ledger_balance=s.ledger_balance,  # no cartão: negativo = fatura a pagar
        ledger_date=s.ledger_date,
        rows=rows,
    )


_ISSUERS = {
    "bb": ("Banco do Brasil", "BB", "BB Ourocard {last4}", "bb-card", "bb-fatura"),
    "bc": ("Bradescard", "Amazon Prime", "Amazon Prime {last4}", "bradescard", "bradescard-fatura"),
    "mp": ("Mercado Pago", "Mercado Pago", "Mercado Pago {last4}", "mp-card", "mp-fatura"),
}


def _fatura_preview(f: Fatura) -> ImportPreview:
    institution, short, wallet_name, ext, source = _ISSUERS[f.issuer]
    last4 = next((i.card_last4 for i in f.items if i.card_last4), "0000")
    rows = []
    ref = f.closing or f.due  # parcela é cobrada nesta fatura: a data da compra original (jul, ago...) é antiga
    for i in f.items:
        kind, category = suggest(i.description, i.amount, institution=institution, is_card=True, section=i.section)
        rows.append(
            ImportRow(
                key=i.import_key, date=ref if i.installment_num else i.date, description=i.description, amount=i.amount,
                kind=kind, category=category, section=i.section,
                installment_num=i.installment_num, installment_total=i.installment_total,
            )
        )
    notes = []
    n_parc = sum(1 for i in f.items if i.installment_num)
    if n_parc:
        notes.append(
            f"{n_parc} parcela{'s' if n_parc > 1 else ''} foi datada na fatura ({ref:%d/%m/%Y}), "
            "e não na compra original: assim cai no mês em que é cobrada."
        )
    warnings = []
    if f.difference != 0:
        warnings.append(
            f"Os lançamentos lidos não fecham com o total da fatura (diferença de R$ {f.difference:.2f}). "
            "Confira antes de confirmar."
        )
    return ImportPreview(
        source=source, title=f"{short} · fatura com vencimento em {f.due:%d/%m/%Y}",
        period_start=min(r.date for r in rows), period_end=f.due,
        wallet=WalletMatch(
            id=None, name=wallet_name.format(last4=last4), type="card", emoji="💳",
            institution=institution, external_id=f"{ext}:{last4}",
        ),
        notes=notes, warnings=warnings, rows=rows,
        ledger_balance=-f.total, ledger_date=f.due,  # fatura a pagar até o vencimento
    )


def _br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _brl(v: Decimal) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


async def _attach_existing(db: DB, uid: UUID, preview: ImportPreview) -> None:
    """Liga a carteira já existente (mesmo external_id), marca o que já foi importado e
    situa o arquivo no tempo: o que a conta já cobre, buracos e qual saldo vale."""
    preview.months = sorted({r.date.strftime("%Y-%m") for r in preview.rows})
    first = last = None
    latest = None

    wallet = (
        await db.execute(
            select(Wallet).where(Wallet.user_id == uid, Wallet.external_id == preview.wallet.external_id)
        )
    ).scalar_one_or_none()
    if wallet:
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
        first, last = (
            await db.execute(
                select(func.min(Transaction.date), func.max(Transaction.date)).where(Transaction.wallet_id == wallet.id)
            )
        ).one()
        latest = (
            await db.execute(
                select(BalanceCheckpoint)
                .where(BalanceCheckpoint.wallet_id == wallet.id)
                .order_by(BalanceCheckpoint.as_of.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    dates = [r.date for r in preview.rows]
    file_start = preview.period_start or (min(dates) if dates else None)
    file_end = preview.period_end or (max(dates) if dates else None)
    is_account = preview.source == "ofx-account"
    one_day = timedelta(days=1)

    if first and last:
        preview.notes.append(f"Esta conta já tem lançamentos de {_br(first)} a {_br(last)}.")
        gap_effect = (
            "O saldo atual continua certo (vem do saldo do banco), mas o histórico fica com um buraco."
            if is_account
            else "O histórico fica com um buraco."
        )
        if file_start and file_start > last + one_day:
            preview.warnings.append(
                f"Entre {_br(last)} e {_br(file_start)} não há dados. {gap_effect} Importe também esse período."
            )
        elif file_end and file_end < first - one_day:
            preview.warnings.append(
                f"Entre {_br(file_end)} e {_br(first)} não há dados. {gap_effect} Importe também esse período."
            )

    if is_account and preview.ledger_balance is not None and preview.ledger_date:
        saldo = f"{_brl(preview.ledger_balance)} em {_br(preview.ledger_date)}"
        if latest is None:
            preview.notes.append(f"Saldo informado pelo banco: {saldo}. Ele passa a ser a referência da conta.")
        elif preview.ledger_date > latest.as_of:
            preview.notes.append(f"Saldo informado pelo banco: {saldo}. Ele passa a ser o saldo atual da conta.")
        elif preview.ledger_date < latest.as_of:
            preview.notes.append(
                f"O saldo do banco de {_br(latest.as_of)} já está registrado. "
                "Este arquivo é mais antigo: só completa o histórico, o saldo atual não muda."
            )


@router.post("/preview", response_model=ImportPreview)
async def preview_import(user_id: CurrentUser, db: DB, file: UploadFile):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo grande demais (máx. 10 MB).")
    try:
        if data[:5] == b"%PDF-":
            text = _read_text(data)
            if is_mp_fatura(text):
                fatura = parse_mp_text(text)
            elif is_bradescard_fatura(text):
                fatura = parse_bradescard_text(text)
            else:
                fatura = parse_fatura_text(text)
            preview = _fatura_preview(fatura)
        else:
            preview = _ofx_preview(parse_ofx(data))
    except (OFXError, FaturaError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    await _attach_existing(db, UUID(user_id), preview)
    return preview


@router.post("/commit", response_model=ImportResult)
async def commit_import(user_id: CurrentUser, db: DB, body: ImportCommit):
    uid = UUID(user_id)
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

    values = [
        dict(
            user_id=uid, wallet_id=wallet.id, amount=r.amount, currency=wallet.currency,
            category=r.category, kind=r.kind, description=r.description, date=r.date, posted_on=r.posted,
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

    checkpoint_saved = False
    if body.checkpoint:
        # Mesmo dia reimportado: vale o saldo mais recente informado pelo banco.
        stmt = pg_insert(BalanceCheckpoint).values(
            user_id=uid, wallet_id=wallet.id, as_of=body.checkpoint.as_of, balance=body.checkpoint.balance, source="import"
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["wallet_id", "as_of"], set_={"balance": stmt.excluded.balance}
            )
        )
        checkpoint_saved = True

    return ImportResult(
        wallet_id=wallet.id,
        imported=imported,
        skipped=len(values) - imported,
        checkpoint_saved=checkpoint_saved,
        balance=await wallet_balance(db, wallet.id),
    )
