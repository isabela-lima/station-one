<script lang="ts">
	import { onMount } from 'svelte';
	import {
		LineChart,
		Wallet as WalletIcon,
		ShieldAlert,
		Activity,
		Lightbulb,
		Upload,
		ChevronLeft,
		ChevronRight
	} from 'lucide-svelte';
	import * as api from '$lib/api';
	import { CATEGORY_LABELS, currentMonth, monthLabel } from '$lib/finance';
	import type {
		ExpenseCategory,
		FinanceOverview,
		ImportResult,
		Insights,
		MonthSummary,
		Transaction
	} from '$lib/models/types';
	import WalletCard from './WalletCard.svelte';
	import TransactionList from './TransactionList.svelte';
	import ImportDialog from './ImportDialog.svelte';

	let overview = $state<FinanceOverview | null>(null);
	let summary = $state<MonthSummary | null>(null);
	let insights = $state<Insights | null>(null);
	let transactions = $state<Transaction[]>([]);
	let month = $state<string | null>(null);
	let walletFilter = $state<string | null>(null);
	let loading = $state(true);
	let importOpen = $state(false);

	onMount(() => load());

	/** `focus`: mês a abrir (ex.: o que acabou de ser importado). Sem ele, mantém o mês atual da tela. */
	async function load(focus: string | null = null) {
		try {
			const ov = await api.finance.overview();
			let target = focus ?? month ?? currentMonth();
			let sum = await api.finance.summary(target);
			// Primeira abertura: se este mês não tem nada, abre no mais recente que tem
			if (!focus && month === null && sum.months.length && !sum.months.includes(target)) {
				target = sum.months[0];
				sum = await api.finance.summary(target);
			}
			overview = ov;
			summary = sum;
			month = target;
			await loadTransactions();
			loadInsights();
		} catch (e) {
			console.error('Erro ao carregar dados financeiros:', e);
		} finally {
			loading = false;
		}
	}

	async function loadTransactions() {
		if (!month) return;
		transactions = await api.finance.transactions.list({
			month,
			limit: 1000,
			...(walletFilter ? { wallet_id: walletFilter } : {})
		});
	}

	// Não bloqueia a tela: se falhar, só some o painel.
	async function loadInsights() {
		if (!month) return;
		const m = month;
		try {
			const r = await api.finance.insights(m);
			if (m === month) insights = r;
		} catch {
			insights = null;
		}
	}

	// Patrimônio: o que você tem hoje, separado por onde está.
	const worth = $derived.by(() => {
		const ws = overview?.wallets ?? [];
		const sum = (f: (w: (typeof ws)[number]) => number) => ws.reduce((a, w) => a + f(w), 0);
		const today = new Date();
		const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
		const reserve = sum((w) => (w.type === 'cash' ? Number(w.reserve ?? 0) : 0));
		const checking = sum((w) => (w.type === 'cash' ? Number(w.balance) : 0)) - reserve;
		const invested = sum((w) => (w.type === 'invest' ? Number(w.balance) : 0));
		const benefits = sum((w) => (w.type === 'vr' || w.type === 'inflow' ? Number(w.balance) : 0));
		// fatura ainda não vencida = dívida; vencida conta como paga (o pagamento sai da conta)
		const cards = sum((w) =>
			w.type === 'card' && w.balance_as_of && w.balance_as_of >= iso && w.balance < 0
				? -Number(w.balance)
				: 0
		);
		return {
			checking,
			reserve,
			invested,
			benefits,
			cards,
			total: checking + reserve + invested + benefits - cards
		};
	});

	let creatingVr = $state(false);
	async function addVr() {
		creatingVr = true;
		try {
			await api.finance.wallets.create({ name: 'VR', type: 'vr', emoji: '🍽️', currency: 'BRL' });
			await load(month);
		} catch (e) {
			console.error(e);
		} finally {
			creatingVr = false;
		}
	}

	async function selectMonth(m: string) {
		month = m;
		summary = await api.finance.summary(m);
		await loadTransactions();
		loadInsights();
	}

	async function selectWallet(id: string | null) {
		walletFilter = id;
		await loadTransactions();
	}

	function onImported(_result: ImportResult, importedMonth: string | null) {
		walletFilter = null;
		load(importedMonth);
	}

	// Mês anterior/seguinte *com dados* (a API lista só os meses que têm lançamentos)
	const older = $derived(month ? summary?.months.find((m) => m < month!) : undefined);
	const newer = $derived(
		month ? [...(summary?.months ?? [])].reverse().find((m) => m > month!) : undefined
	);

	// Com uma conta filtrada, os totais são só dela
	const totals = $derived.by(() => {
		if (!summary) return { spent: 0, income: 0 };
		if (!walletFilter) return summary;
		return summary.by_wallet.find((w) => w.wallet_id === walletFilter) ?? { spent: 0, income: 0 };
	});

	// Categorias do que está na tela (respeita a conta escolhida); estorno abate
	const byCategory = $derived.by(() => {
		const sums = new Map<string, number>();
		for (const t of transactions) {
			if (t.kind !== 'expense') continue;
			sums.set(t.category, (sums.get(t.category) ?? 0) - Number(t.amount));
		}
		return [...sums.entries()]
			.filter(([, v]) => v > 0)
			.sort((a, b) => b[1] - a[1])
			.slice(0, 6);
	});
	const maxCategory = $derived(byCategory[0]?.[1] ?? 1);

	function formatCurrency(amount: number, currency: string) {
		return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(amount);
	}
</script>

<section class="animate-fade-in flex-1 px-8 pb-8">
	<div class="mb-6 flex items-center gap-2">
		<LineChart size={16} class="text-info" />
		<h2 class="text-sm font-semibold tracking-widest text-base-content/60 uppercase">Finanças</h2>
		<span
			class="rounded-full px-2 py-0.5 text-[10px] font-bold tabular-nums"
			style="background: color-mix(in oklab, var(--color-info) 12%, transparent); color: var(--color-info)"
			>HUD</span
		>
		<button
			type="button"
			class="ml-auto inline-flex min-h-10 items-center gap-1.5 rounded-lg px-3 text-xs font-bold"
			style="background: var(--color-primary); color: var(--color-primary-content)"
			onclick={() => (importOpen = true)}
		>
			<Upload size={14} /> Importar
		</button>
	</div>

	{#if loading}
		<div class="space-y-6">
			<div class="skeleton-pulse h-32 w-full rounded-xl"></div>
			<div class="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
				{#each [1, 2, 3] as i}
					<div
						class="skeleton-pulse h-24 w-full rounded-xl"
						style="animation-delay: {i * 100}ms"
					></div>
				{/each}
			</div>
		</div>
	{:else if overview}
		<div class="space-y-6">
			<!-- Resumo / Autonomy -->
			<div class="grid grid-cols-1 gap-4 md:grid-cols-3">
				<!-- Runaway HUD -->
				<div
					class="relative col-span-1 flex flex-col justify-center overflow-hidden rounded-xl p-5 md:col-span-2"
					style="background: linear-gradient(135deg, color-mix(in oklab, var(--color-primary) 10%, transparent), color-mix(in oklab, var(--color-info) 5%, transparent)); border: 1px solid color-mix(in oklab, var(--color-primary) 20%, transparent);"
				>
					<div class="absolute top-0 right-0 opacity-10">
						<Activity size={120} />
					</div>
					<div
						class="relative z-10 mb-1 text-xs font-semibold tracking-widest text-primary uppercase"
					>
						Autonomia (Runway)
					</div>
					<div class="relative z-10 flex items-end gap-2">
						<span
							class="text-5xl font-bold tracking-tighter"
							style="color: var(--color-base-content);">{overview.autonomy.days_of_runway}</span
						>
						<span class="mb-1 text-sm tracking-widest text-base-content/50 uppercase">dias</span>
					</div>
					<div class="relative z-10 mt-3 flex items-center gap-4 text-xs">
						<div>
							<span class="text-base-content/40">Gasto Médio:</span>
							<span class="font-bold text-base-content/80"
								>{formatCurrency(
									overview.autonomy.avg_daily_expense,
									overview.autonomy.currency
								)}/dia</span
							>
						</div>
						<div>
							<span class="text-base-content/40">Livre:</span>
							<span class="font-bold text-success/80"
								>{formatCurrency(overview.autonomy.free_balance, overview.autonomy.currency)}</span
							>
						</div>
					</div>
				</div>

				<!-- Debt alert -->
				<div
					class="col-span-1 flex flex-col justify-center rounded-xl p-5"
					style="background: color-mix(in oklab, var(--color-error) 5%, transparent); border: 1px solid color-mix(in oklab, var(--color-error) 20%, transparent);"
				>
					<div
						class="mb-1 flex items-center gap-1 text-xs font-semibold tracking-widest text-error uppercase"
					>
						<ShieldAlert size={14} /> Dívidas Ativas
					</div>
					<div class="mt-1 text-2xl font-bold tracking-tight text-error">
						{formatCurrency(overview.total_debt, 'BRL')}
					</div>
					<div class="mt-2 text-[10px] text-base-content/40">
						{#if overview.alerts.length > 0}
							<div class="font-medium text-warning">{overview.alerts[0]}</div>
						{:else}
							Sem alertas críticos.
						{/if}
					</div>
				</div>
			</div>

			<!-- Patrimônio -->
			<div class="grid grid-cols-2 gap-3 md:grid-cols-5">
				{#each [{ label: 'Patrimônio', value: worth.total, strong: true }, { label: 'Conta corrente', value: worth.checking }, { label: 'Reserva (Rende Fácil)', value: worth.reserve }, { label: 'Investimentos', value: worth.invested }, { label: 'Faturas em aberto', value: -worth.cards }] as t (t.label)}
					<div
						class="rounded-xl p-3 {t.strong ? 'col-span-2 md:col-span-1' : ''}"
						style="background: color-mix(in oklab, var(--color-base-200) 60%, transparent); border: 1px solid color-mix(in oklab, var(--color-primary) {t.strong
							? 35
							: 12}%, transparent)"
					>
						<div class="text-[10px] tracking-widest text-base-content/50 uppercase">{t.label}</div>
						<div
							class="mt-1 text-lg font-bold tracking-tight"
							style="color: {t.value < 0 ? 'var(--color-error)' : 'var(--color-base-content)'}"
						>
							{formatCurrency(t.value, 'BRL')}
						</div>
					</div>
				{/each}
			</div>
			{#if worth.benefits !== 0}
				<div class="-mt-3 text-[11px] text-base-content/40">
					Inclui {formatCurrency(worth.benefits, 'BRL')} em VR e benefícios.
				</div>
			{/if}

			<!-- Wallets -->
			<div>
				<div class="mb-3 flex items-center gap-2">
					<WalletIcon size={14} class="text-base-content/40" />
					<h3 class="text-xs font-semibold tracking-widest text-base-content/50 uppercase">
						Carteiras
					</h3>
				</div>
				<div class="grid grid-cols-1 gap-4 md:grid-cols-3">
					{#each overview.wallets as wallet (wallet.id)}
						<WalletCard
							{wallet}
							monthSpent={summary?.by_wallet.find((w) => w.wallet_id === wallet.id)?.spent ?? 0}
							monthName={month ? monthLabel(month) : ''}
							onChanged={() => load()}
						/>
					{/each}
					{#if !overview.wallets.some((w) => w.type === 'vr')}
						<button
							type="button"
							class="flex min-h-24 items-center justify-center gap-2 rounded-xl border border-dashed border-base-300 text-xs text-base-content/50 hover:text-base-content"
							disabled={creatingVr}
							onclick={addVr}
						>
							{#if creatingVr}<span class="loading loading-xs loading-spinner"></span>{/if}
							+ Adicionar VR
						</button>
					{/if}
				</div>
			</div>

			<!-- Leituras do mês -->
			{#if insights && insights.items.length}
				<div>
					<div class="mb-3 flex items-center gap-2">
						<Lightbulb size={14} class="text-base-content/40" />
						<h3 class="text-xs font-semibold tracking-widest text-base-content/50 uppercase">
							Leituras do mês
						</h3>
					</div>
					<div class="grid grid-cols-1 gap-3 md:grid-cols-2">
						{#each insights.items as it (it.id)}
							<div
								class="rounded-xl p-3"
								style="background: color-mix(in oklab, var(--color-base-200) 60%, transparent); border-left: 3px solid {it.tone ===
								'warn'
									? 'var(--color-warning)'
									: it.tone === 'good'
										? 'var(--color-success)'
										: 'var(--color-info)'}"
							>
								<div class="text-sm font-semibold">{it.title}</div>
								{#if it.detail}
									<div class="mt-1 text-xs text-base-content/60">{it.detail}</div>
								{/if}
							</div>
						{/each}
					</div>
				</div>
			{/if}

			<!-- Mês -->
			<div>
				<div class="mb-3 flex flex-wrap items-center gap-2">
					<button
						type="button"
						class="nav-btn"
						aria-label="Mês anterior"
						disabled={!older}
						onclick={() => older && selectMonth(older)}><ChevronLeft size={16} /></button
					>
					<h3 class="min-w-40 text-center text-sm font-semibold capitalize">
						{month ? monthLabel(month) : ''}
					</h3>
					<button
						type="button"
						class="nav-btn"
						aria-label="Próximo mês"
						disabled={!newer}
						onclick={() => newer && selectMonth(newer)}><ChevronRight size={16} /></button
					>
				</div>

				<div class="mb-3 flex flex-wrap gap-2" role="group" aria-label="Filtrar por conta">
					<button
						type="button"
						class="acct"
						class:on={walletFilter === null}
						onclick={() => selectWallet(null)}>Todas as contas</button
					>
					{#each overview.wallets as w (w.id)}
						<button
							type="button"
							class="acct"
							class:on={walletFilter === w.id}
							onclick={() => selectWallet(w.id)}>{w.emoji} {w.name}</button
						>
					{/each}
				</div>

				<div class="mb-4 grid grid-cols-3 gap-3">
					<div class="stat-tile">
						<div class="stat-label">Gastos</div>
						<div class="stat-value">{formatCurrency(totals.spent, 'BRL')}</div>
					</div>
					<div class="stat-tile">
						<div class="stat-label">Entradas</div>
						<div class="stat-value text-success">{formatCurrency(totals.income, 'BRL')}</div>
					</div>
					<div class="stat-tile">
						<div class="stat-label">Sobrou no mês</div>
						<div class="stat-value" class:text-error={totals.income - totals.spent < 0}>
							{formatCurrency(totals.income - totals.spent, 'BRL')}
						</div>
					</div>
				</div>

				{#if byCategory.length > 0}
					<ul class="mb-4 space-y-1.5">
						{#each byCategory as [category, amount] (category)}
							<li class="flex items-center gap-3 text-xs">
								<span class="w-28 shrink-0 text-base-content/60"
									>{CATEGORY_LABELS[category as ExpenseCategory] ?? category}</span
								>
								<span class="h-2 flex-1 overflow-hidden rounded-full bg-base-300">
									<span
										class="block h-full rounded-full"
										style="width: {(amount / maxCategory) * 100}%; background: var(--color-primary)"
									></span>
								</span>
								<span class="w-24 text-right tabular-nums">{formatCurrency(amount, 'BRL')}</span>
							</li>
						{/each}
					</ul>
				{/if}

				<div
					class="rounded-xl p-2"
					style="background: rgba(0,0,0,0.1); border: 1px solid color-mix(in oklab, var(--color-base-content) 5%, transparent);"
				>
					<TransactionList {transactions} grouped />
				</div>
			</div>
		</div>
	{:else}
		<div
			class="flex flex-col items-center justify-center rounded-xl border border-error/20 bg-error/5 p-12 text-center text-error"
		>
			<ShieldAlert size={32} class="mb-3" />
			<p>Não foi possível acessar o núcleo financeiro.</p>
		</div>
	{/if}
</section>

<ImportDialog bind:open={importOpen} {onImported} />

<style>
	.nav-btn {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 36px;
		height: 36px;
		border-radius: 999px;
		cursor: pointer;
	}
	.nav-btn:hover:not(:disabled) {
		background: var(--color-base-300);
	}
	.nav-btn:disabled {
		opacity: 0.3;
		cursor: default;
	}
	.acct {
		min-height: 34px;
		padding: 0 12px;
		border-radius: 999px;
		font-size: 12px;
		font-weight: 600;
		border: 1px solid var(--color-base-300);
		cursor: pointer;
	}
	.acct.on {
		background: var(--color-primary);
		border-color: var(--color-primary);
		color: var(--color-primary-content);
	}
	.stat-tile {
		padding: 12px 14px;
		border-radius: var(--radius-field);
		background: var(--color-base-200);
		border: 1px solid var(--color-base-300);
	}
	.stat-label {
		font-size: 11px;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: color-mix(in oklab, var(--color-base-content) 50%, transparent);
	}
	.stat-value {
		margin-top: 2px;
		font-size: 18px;
		font-weight: 700;
		font-variant-numeric: tabular-nums;
	}

	.animate-fade-in {
		animation: fadeIn 0.4s ease-out forwards;
	}
	@keyframes fadeIn {
		from {
			opacity: 0;
			transform: translateY(10px);
		}
		to {
			opacity: 1;
			transform: translateY(0);
		}
	}
</style>
