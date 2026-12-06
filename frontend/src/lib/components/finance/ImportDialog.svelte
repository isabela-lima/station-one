<script lang="ts">
	import { X, Upload, Loader2, CheckCircle2, AlertTriangle } from 'lucide-svelte';
	import * as api from '$lib/api';
	import { CATEGORY_LABELS, KIND_LABELS, brDate, kindHasCategory, monthLabel } from '$lib/finance';
	import type {
		ExpenseCategory,
		ImportPreview,
		ImportResult,
		ImportRow,
		TransactionKind
	} from '$lib/models/types';

	let {
		open = $bindable<boolean>(),
		onImported
	}: {
		open: boolean;
		/** Chamado depois de gravar, com o mês mais importado, para o painel abrir nele */
		onImported: (result: ImportResult, month: string | null) => void;
	} = $props();

	type Draft = ImportRow & { include: boolean };

	let dialog = $state<HTMLDialogElement>();
	let phase = $state<'pick' | 'reading' | 'review' | 'saving' | 'done'>('pick');
	let error = $state('');
	let dragging = $state(false);
	let preview = $state<ImportPreview | null>(null);
	let drafts = $state<Draft[]>([]);
	let result = $state<ImportResult | null>(null);

	const selected = $derived(drafts.filter((d) => d.include));
	const duplicates = $derived(drafts.filter((d) => d.duplicate).length);
	// Só gasto e entrada contam; transferência/investimento ficam de fora dos totais
	const spent = $derived(
		-selected.filter((d) => d.kind === 'expense').reduce((sum, d) => sum + d.amount, 0)
	);
	const earned = $derived(
		selected.filter((d) => d.kind === 'income').reduce((sum, d) => sum + d.amount, 0)
	);
	const moved = $derived(selected.filter((d) => !kindHasCategory(d.kind)).length);

	$effect(() => {
		if (!dialog) return;
		if (open && !dialog.open) dialog.showModal();
		else if (!open && dialog.open) dialog.close();
	});

	function reset() {
		phase = 'pick';
		error = '';
		preview = null;
		drafts = [];
		result = null;
	}

	function close() {
		open = false;
		if (phase !== 'saving') reset();
	}

	async function readFile(file: File | undefined) {
		if (!file) return;
		error = '';
		phase = 'reading';
		try {
			const p = await api.finance.imports.preview(file);
			// A API manda Decimal como texto ("-10.00"): converte aqui, senão a soma vira texto (NaN)
			p.ledger_balance = p.ledger_balance == null ? null : Number(p.ledger_balance);
			preview = p;
			// O que já foi importado vem desmarcado
			drafts = p.rows.map((r) => ({ ...r, amount: Number(r.amount), include: !r.duplicate }));
			phase = 'review';
		} catch (e) {
			error = e instanceof Error ? e.message : 'Não consegui ler o arquivo.';
			phase = 'pick';
		}
	}

	function onDrop(e: DragEvent) {
		e.preventDefault();
		dragging = false;
		readFile(e.dataTransfer?.files?.[0]);
	}

	function setKind(d: Draft, kind: TransactionKind) {
		d.kind = kind;
		if (!kindHasCategory(kind)) d.category = 'other';
	}

	async function save() {
		if (!preview || selected.length === 0) return;
		phase = 'saving';
		error = '';
		const w = preview.wallet;
		try {
			result = await api.finance.imports.commit({
				...(w.id
					? { wallet_id: w.id }
					: {
							new_wallet: {
								name: w.name,
								type: w.type,
								emoji: w.emoji,
								institution: w.institution,
								external_id: w.external_id
							}
						}),
				rows: selected.map((d) => ({
					key: d.key,
					date: d.date,
					description: d.description,
					amount: d.amount,
					kind: d.kind,
					category: d.category,
					installment_num: d.installment_num,
					installment_total: d.installment_total,
					posted: d.posted
				})),
				// O saldo que o banco informa ancora o saldo da conta, em qualquer ordem de envio
				...(preview.ledger_balance != null && preview.ledger_date
					? { checkpoint: { as_of: preview.ledger_date, balance: preview.ledger_balance } }
					: {})
			});
			phase = 'done';
			onImported(result, dominantMonth());
		} catch (e) {
			error = e instanceof Error ? e.message : 'Não consegui importar.';
			phase = 'review';
		}
	}

	/** Mês com mais lançamentos marcados: é nele que o painel abre depois de importar */
	function dominantMonth(): string | null {
		const counts = new Map<string, number>();
		for (const d of selected)
			counts.set(d.date.slice(0, 7), (counts.get(d.date.slice(0, 7)) ?? 0) + 1);
		return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
	}

	/** Quantos lançamentos há em cada mês do arquivo */
	const byMonth = $derived(
		[...new Set(drafts.map((d) => d.date.slice(0, 7)))]
			.sort()
			.map((m) => ({ month: m, count: drafts.filter((d) => d.date.startsWith(m)).length }))
	);

	const money = (v: number) =>
		new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v);
	const shortDate = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
</script>

<dialog
	bind:this={dialog}
	class="import-dialog"
	aria-labelledby="import-title"
	onclose={close}
	onclick={(e) => {
		if (e.target === dialog && phase !== 'saving') close();
	}}
>
	<div class="panel">
		<div class="flex items-center justify-between gap-3">
			<h2 id="import-title" class="font-display flex items-center gap-2 text-xl">
				<Upload size={20} style="color: var(--color-primary)" /> Importar extrato ou fatura
			</h2>
			<button type="button" class="icon-btn" aria-label="Fechar" onclick={close}
				><X size={18} /></button
			>
		</div>

		{#if phase === 'pick' || phase === 'reading'}
			<p class="muted">
				Arraste o arquivo do banco: <strong>OFX</strong> (BB, Nubank: conta ou cartão) ou o
				<strong>PDF da fatura do BB</strong>. Você revisa tudo antes de gravar.
			</p>
			<label
				class="drop"
				class:dragging
				ondragover={(e) => {
					e.preventDefault();
					dragging = true;
				}}
				ondragleave={() => (dragging = false)}
				ondrop={onDrop}
			>
				<input
					type="file"
					accept=".ofx,.pdf,application/pdf"
					class="sr-only"
					disabled={phase === 'reading'}
					onchange={(e) => readFile(e.currentTarget.files?.[0])}
				/>
				{#if phase === 'reading'}
					<Loader2 size={22} class="animate-spin" /> Lendo o arquivo…
				{:else}
					<Upload size={22} /> Toque para escolher ou solte o arquivo aqui
				{/if}
			</label>
			{#if error}<div class="error-box" role="alert">{error}</div>{/if}
		{:else if (phase === 'review' || phase === 'saving') && preview}
			<div class="head">
				<div>
					<div class="font-semibold">{preview.title}</div>
					<div class="muted">
						Conta: {preview.wallet.emoji}
						<strong>{preview.wallet.name}</strong>
						{#if preview.wallet.id}· já existe{:else}· <strong>nova</strong>, criada ao importar{/if}
					</div>
					{#if preview.period_start && preview.period_end}
						<div class="muted">
							Período: {brDate(preview.period_start)} a {brDate(preview.period_end)}
						</div>
					{/if}
					<div class="months">
						{#each byMonth as m}
							<span class="month-chip">{monthLabel(m.month)} · {m.count}</span>
						{/each}
					</div>
				</div>
			</div>

			{#each preview.warnings as w}
				<div class="warn-box" role="alert"><AlertTriangle size={16} /> {w}</div>
			{/each}
			{#each preview.notes as n}
				<p class="muted">{n}</p>
			{/each}
			{#if duplicates > 0}
				<p class="muted">
					{duplicates} lançamento{duplicates > 1 ? 's' : ''} já importado{duplicates > 1 ? 's' : ''}
					(desmarcado{duplicates > 1 ? 's' : ''}).
				</p>
			{/if}

			<ul class="rows">
				{#each drafts as d (d.key)}
					<li class="row" class:off={!d.include}>
						<input type="checkbox" bind:checked={d.include} aria-label="Importar {d.description}" />
						<span class="date font-mono-num">{shortDate(d.date)}</span>
						<span class="desc" title={d.description}>
							{d.description}
							{#if d.installment_num}<em>{d.installment_num}/{d.installment_total}</em>{/if}
						</span>
						<span class="amt font-mono-num" class:neg={d.amount < 0}>{money(d.amount)}</span>
						<select
							class="field"
							aria-label="Tipo"
							value={d.kind}
							onchange={(e) => setKind(d, e.currentTarget.value as TransactionKind)}
						>
							{#each Object.entries(KIND_LABELS).filter(([k]) => k !== 'adjustment') as [k, label]}
								<option value={k}>{label}</option>
							{/each}
						</select>
						<select
							class="field"
							aria-label="Categoria"
							bind:value={d.category}
							disabled={!kindHasCategory(d.kind)}
						>
							{#each Object.entries(CATEGORY_LABELS) as [k, label]}
								<option value={k as ExpenseCategory}>{label}</option>
							{/each}
						</select>
					</li>
				{/each}
			</ul>

			{#if error}<div class="error-box" role="alert">{error}</div>{/if}

			<div class="footer">
				<div class="totals">
					<span>{selected.length} de {drafts.length} lançamentos</span>
					<span>Gastos {money(spent)}</span>
					<span>Entradas {money(earned)}</span>
					{#if moved}<span class="muted">{moved} sem contar (transferências/aplicações)</span>{/if}
				</div>
				<div class="flex gap-2">
					<button type="button" class="ghost-btn" disabled={phase === 'saving'} onclick={reset}
						>Outro arquivo</button
					>
					<button
						type="button"
						class="primary-btn"
						disabled={selected.length === 0 || phase === 'saving'}
						onclick={save}
					>
						{#if phase === 'saving'}<Loader2 size={16} class="animate-spin" />{/if}
						Importar ({selected.length})
					</button>
				</div>
			</div>
		{:else if phase === 'done' && result}
			<div class="done">
				<CheckCircle2 size={36} style="color: var(--color-success)" />
				<p>
					<strong>{result.imported}</strong> lançamento{result.imported === 1 ? '' : 's'} importado{result.imported ===
					1
						? ''
						: 's'}{#if result.skipped > 0}, {result.skipped} já existia{result.skipped > 1
							? 'm'
							: ''}{/if}.
				</p>
				{#if preview && preview.wallet.type !== 'card'}
					<p class="muted">
						Saldo atual de <strong>{preview.wallet.name}</strong>:
						<strong>{money(Number(result.balance))}</strong>
					</p>
				{/if}
				<button type="button" class="primary-btn" onclick={close}>Fechar</button>
			</div>
		{/if}
	</div>
</dialog>

<style>
	.import-dialog {
		margin: 5vh auto auto;
		padding: 0;
		border: none;
		background: transparent;
		color: inherit;
		width: min(860px, calc(100vw - 32px));
		max-height: 90vh;
	}
	.import-dialog::backdrop {
		background: rgba(0, 0, 0, 0.5);
		backdrop-filter: blur(3px);
	}
	@media (max-width: 640px) {
		.import-dialog {
			margin: auto 0 0;
			width: 100vw;
			max-width: 100vw;
			max-height: 94vh;
		}
		.panel {
			border-radius: var(--tile-radius) var(--tile-radius) 0 0;
			padding-bottom: calc(22px + env(safe-area-inset-bottom));
		}
		.row {
			grid-template-columns: 24px 44px 1fr auto !important;
		}
		.row .field {
			grid-column: 2 / -1;
		}
	}
	.panel {
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding: 22px;
		max-height: 90vh;
		border-radius: var(--tile-radius);
		background: var(--color-base-200);
		border: 1px solid var(--color-base-300);
		color: var(--color-base-content);
	}
	.muted {
		margin: 0;
		font-size: 13px;
		color: color-mix(in oklab, var(--color-base-content) 60%, transparent);
	}
	.months {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-top: 8px;
	}
	.month-chip {
		padding: 2px 10px;
		border-radius: 999px;
		font-size: 12px;
		text-transform: capitalize;
		background: color-mix(in oklab, var(--color-primary) 14%, transparent);
	}
	.drop {
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 10px;
		min-height: 140px;
		border: 2px dashed var(--color-base-300);
		border-radius: var(--tile-radius);
		cursor: pointer;
		color: color-mix(in oklab, var(--color-base-content) 70%, transparent);
	}
	.drop:hover,
	.drop.dragging,
	.drop:focus-within {
		border-color: var(--color-primary);
		color: var(--color-base-content);
	}
	.rows {
		display: flex;
		flex-direction: column;
		gap: 2px;
		margin: 0;
		padding: 0;
		list-style: none;
		overflow-y: auto;
		min-height: 120px;
	}
	.row {
		display: grid;
		grid-template-columns: 24px 46px 1fr 96px 120px 130px;
		align-items: center;
		gap: 8px;
		padding: 6px 4px;
		border-bottom: 1px solid var(--color-base-300);
		font-size: 13px;
	}
	.row.off {
		opacity: 0.45;
	}
	.date {
		color: color-mix(in oklab, var(--color-base-content) 55%, transparent);
	}
	.desc {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.desc em {
		margin-left: 6px;
		font-style: normal;
		font-size: 11px;
		color: var(--color-info);
	}
	.amt {
		text-align: right;
		color: var(--color-success);
	}
	.amt.neg {
		color: var(--color-base-content);
	}
	.field {
		min-height: 34px;
		padding: 2px 6px;
		border-radius: var(--radius-field);
		background: var(--color-base-100);
		border: 1px solid var(--color-base-300);
		color: var(--color-base-content);
		font: inherit;
		font-size: 13px;
		min-width: 0;
	}
	.field:disabled {
		opacity: 0.4;
	}
	.footer {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
	}
	.totals {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 14px;
		font-size: 13px;
	}
	.primary-btn,
	.ghost-btn {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-height: 44px;
		padding: 0 16px;
		border-radius: var(--radius-field);
		font-weight: 700;
		cursor: pointer;
	}
	.primary-btn {
		background: var(--color-primary);
		color: var(--color-primary-content);
	}
	.ghost-btn:hover {
		background: var(--color-base-300);
	}
	.primary-btn:disabled,
	.ghost-btn:disabled {
		opacity: 0.45;
		cursor: default;
	}
	.error-box,
	.warn-box {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 10px 12px;
		border-radius: var(--radius-field);
		font-size: 14px;
	}
	.error-box {
		background: color-mix(in oklab, var(--color-error) 14%, transparent);
	}
	.warn-box {
		background: color-mix(in oklab, var(--color-warning) 16%, transparent);
	}
	.done {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 12px;
		padding: 24px 0;
		text-align: center;
	}
	.icon-btn {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 40px;
		height: 40px;
		border-radius: 999px;
		cursor: pointer;
	}
	.icon-btn:hover {
		background: var(--color-base-300);
	}
	button:focus-visible,
	input:focus-visible,
	select:focus-visible {
		outline: 2px solid var(--color-primary);
		outline-offset: 2px;
	}
</style>
