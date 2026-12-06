<script lang="ts">
	import type { Wallet } from '$lib/models/types';
	import { brDate } from '$lib/finance';
	import { AlertTriangle, PiggyBank } from 'lucide-svelte';
	import * as api from '$lib/api';
	import { showToast } from '$lib';

	let {
		wallet,
		monthSpent = 0,
		monthName = '',
		onChanged = () => {}
	}: { wallet: Wallet; monthSpent?: number; monthName?: string; onChanged?: () => void } = $props();

	let editing = $state(false);
	let value = $state('');
	let saving = $state(false);

	function today() {
		const d = new Date();
		const p = (n: number) => String(n).padStart(2, '0');
		return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
	}

	function startEdit() {
		value = String(wallet.balance).replace('.', ',');
		editing = true;
	}

	async function saveReserve() {
		const n = Number(value.replace(/\./g, '').replace(',', '.'));
		if (!Number.isFinite(n) || n < 0) return showToast('Valor inválido', 'error');
		saving = true;
		try {
			if (wallet.type === 'invest' || wallet.type === 'vr')
				await api.finance.wallets.setValue(wallet.id, { value: n, as_of: today() });
			else await api.finance.wallets.setReserve(wallet.id, { balance: n, as_of: today() });
			editing = false;
			onChanged();
		} catch {
			showToast('Saldo menor que o da conta: confira o valor', 'error');
		} finally {
			saving = false;
		}
	}

	let editingGoal = $state(false);
	let goal = $state('');

	async function saveGoal() {
		const n = Number(goal.replace(/\./g, '').replace(',', '.'));
		if (!Number.isFinite(n) || n < 0) return showToast('Valor inválido', 'error');
		saving = true;
		try {
			await api.finance.wallets.setGoal(wallet.id, n === 0 ? null : n);
			editingGoal = false;
			onChanged();
		} catch {
			showToast('Não consegui salvar', 'error');
		} finally {
			saving = false;
		}
	}

	let coin = $state('BTC');
	let qty = $state('');
	let byBrl = $state(false); // digitar em R$ em vez de quantidade de moedas
	let editingCoin = $state(false);
	const isCrypto = $derived(
		(wallet.holdings?.length ?? 0) > 0 || wallet.name.toLowerCase().includes('cripto')
	);

	function pickCoin(symbol: string) {
		coin = symbol;
		const h = wallet.holdings?.find((x) => x.symbol === symbol);
		qty = h ? String(Number(h.quantity)).replace('.', ',') : '';
	}

	async function saveHolding() {
		const n = Number(qty.replace(/\./g, '').replace(',', '.'));
		if (!Number.isFinite(n) || n < 0) return showToast('Quantidade inválida', 'error');
		saving = true;
		try {
			await api.finance.wallets.setHolding(
				wallet.id,
				byBrl ? { symbol: coin, value_brl: n } : { symbol: coin, quantity: n }
			);
			editingCoin = false;
			onChanged();
		} catch {
			showToast('Não consegui salvar', 'error');
		} finally {
			saving = false;
		}
	}

	function formatCurrency(amount: number, currency: string) {
		return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(amount);
	}
</script>

{#snippet valueEditor(label: string, placeholder: string)}
	{#if editing}
		<form
			class="mt-2 flex items-center gap-1"
			onsubmit={(e) => {
				e.preventDefault();
				saveReserve();
			}}
		>
			<input
				class="input input-xs w-28"
				inputmode="decimal"
				{placeholder}
				bind:value
				disabled={saving}
			/>
			<button type="submit" class="btn btn-xs btn-primary" disabled={saving}>
				{#if saving}<span class="loading loading-xs loading-spinner"></span>{/if}
				{saving ? 'Salvando…' : 'Salvar'}
			</button>
			<button
				type="button"
				class="btn btn-ghost btn-xs"
				disabled={saving}
				onclick={() => (editing = false)}>×</button
			>
		</form>
	{:else}
		<button
			type="button"
			class="mt-1 inline-flex items-center gap-1 text-[10px] text-base-content/50 hover:text-base-content"
			onclick={startEdit}
		>
			<PiggyBank size={11} />
			{label}
		</button>
	{/if}
{/snippet}

<div
	class="group relative flex flex-col gap-2 overflow-hidden rounded-xl p-4 transition-all duration-300 hover:-translate-y-1"
	style="background: color-mix(in oklab, var(--color-base-200) 60%, transparent); border: 1px solid color-mix(in oklab, var(--color-primary) 15%, transparent); box-shadow: 0 4px 20px rgba(0,0,0,0.2)"
>
	<!-- Decorative background glow -->
	<div
		class="absolute -top-8 -right-8 h-24 w-24 rounded-full opacity-20 blur-2xl transition-opacity group-hover:opacity-40"
		style="background: {wallet.type === 'cash'
			? 'var(--color-success)'
			: wallet.type === 'vr'
				? 'var(--color-warning)'
				: wallet.type === 'card'
					? 'var(--color-error)'
					: 'var(--color-info)'};"
	></div>

	<div class="relative z-10 flex items-start justify-between">
		<div class="flex items-center gap-2">
			<span class="text-2xl drop-shadow-md">{wallet.emoji}</span>
			<div>
				<h3 class="text-xs font-semibold tracking-wider text-base-content/70 uppercase">
					{wallet.name}
				</h3>
				<p class="text-[10px] tracking-widest text-base-content/40 uppercase">
					{wallet.institution ?? wallet.type}
				</p>
			</div>
		</div>
	</div>

	<div class="relative z-10 mt-2">
		{#if wallet.type === 'card'}
			<!-- Fatura em aberto: o saldo que o banco informou (negativo = a pagar). Sem ele, o gasto do mês. -->
			{#if wallet.balance_as_of && wallet.balance < 0}
				<div class="text-2xl font-bold tracking-tight">
					{formatCurrency(-wallet.balance, wallet.currency)}
				</div>
				<div class="mt-1 text-[10px] text-base-content/40">
					{wallet.balance_as_of >= today()
						? `fatura em aberto · vence ${brDate(wallet.balance_as_of)}`
						: `última fatura · venceu em ${brDate(wallet.balance_as_of)}`}
				</div>
				<div class="mt-1 text-[10px] text-base-content/40">
					{formatCurrency(monthSpent, wallet.currency)} gasto em {monthName}
				</div>
			{:else}
				<div class="text-2xl font-bold tracking-tight">
					{formatCurrency(monthSpent, wallet.currency)}
				</div>
				<div class="mt-1 text-[10px] text-base-content/40">
					{monthSpent === 0 ? `nada lançado em ${monthName}` : `gasto em ${monthName}`}
				</div>
			{/if}
		{:else}
			<div
				class="text-2xl font-bold tracking-tight"
				style="color: {wallet.balance < 0 ? 'var(--color-error)' : 'var(--color-base-content)'}"
			>
				{formatCurrency(wallet.balance, wallet.currency)}
			</div>
		{/if}
		{#if wallet.type === 'invest' && !isCrypto}
			{@render valueEditor('Atualizar valor', 'Valor hoje')}
			{#if wallet.monthly_goal != null}
				{@const saved = Math.max(Number(wallet.saved_this_month ?? 0), 0)}
				{@const pct = Math.min((saved / Number(wallet.monthly_goal)) * 100, 100)}
				<div class="mt-2 text-[10px] text-base-content/50">
					Meta do mês: {formatCurrency(Number(wallet.monthly_goal), wallet.currency)}
					{#if wallet.saved_this_month != null}
						· guardado {formatCurrency(Number(wallet.saved_this_month), wallet.currency)}
					{:else}
						· atualize o valor no início do mês para acompanhar
					{/if}
				</div>
				<div class="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-base-300">
					<div class="h-full rounded-full bg-success" style="width: {pct}%"></div>
				</div>
			{/if}
			{#if editingGoal}
				<form
					class="mt-2 flex items-center gap-1"
					onsubmit={(e) => {
						e.preventDefault();
						saveGoal();
					}}
				>
					<input
						class="input input-xs w-28"
						inputmode="decimal"
						placeholder="Meta por mês (R$)"
						bind:value={goal}
						disabled={saving}
					/>
					<button type="submit" class="btn btn-xs btn-primary" disabled={saving}>
						{#if saving}<span class="loading loading-xs loading-spinner"></span>{/if}
						{saving ? 'Salvando…' : 'Salvar'}
					</button>
					<button
						type="button"
						class="btn btn-ghost btn-xs"
						disabled={saving}
						onclick={() => (editingGoal = false)}>×</button
					>
				</form>
			{:else}
				<button
					type="button"
					class="mt-1 block text-[10px] text-base-content/50 hover:text-base-content"
					onclick={() => {
						goal = wallet.monthly_goal != null ? String(wallet.monthly_goal).replace('.', ',') : '';
						editingGoal = true;
					}}
				>
					{wallet.monthly_goal != null ? 'Mudar meta mensal' : 'Definir meta mensal'}
				</button>
			{/if}
		{:else if wallet.type === 'invest'}
			{#each wallet.holdings ?? [] as h (h.symbol)}
				<button
					type="button"
					class="mt-1 flex w-full justify-between text-left text-[11px] text-base-content/60 hover:text-base-content"
					title="Corrigir"
					onclick={() => {
						byBrl = false;
						pickCoin(h.symbol);
						editingCoin = true;
					}}
				>
					<span>{Number(h.quantity)} {h.symbol}</span>
					<span>
						{h.price != null
							? `cotação ${formatCurrency(Number(h.price), wallet.currency)}`
							: 'sem cotação'}
						{#if h.change_pct != null}
							<span
								style="color: {Number(h.change_pct) < 0
									? 'var(--color-error)'
									: 'var(--color-success)'}"
							>
								{Number(h.change_pct) > 0 ? '+' : ''}{Number(h.change_pct)
									.toFixed(1)
									.replace('.', ',')}% vs ontem
							</span>
						{/if}
					</span>
				</button>
			{/each}
			{#if wallet.invested != null && (wallet.holdings?.length ?? 0) > 0}
				{@const result = wallet.balance - Number(wallet.invested)}
				<div class="mt-1 text-[10px] text-base-content/50">
					investido {formatCurrency(Number(wallet.invested), wallet.currency)} ·
					<span style="color: {result < 0 ? 'var(--color-error)' : 'var(--color-success)'}">
						{result < 0 ? '' : '+'}{formatCurrency(result, wallet.currency)}
					</span>
				</div>
			{/if}
			{#if (wallet.value_history?.length ?? 0) >= 2}
				{@const pts = wallet.value_history!.map(Number)}
				{@const lo = Math.min(...pts)}
				{@const hi = Math.max(...pts)}
				<svg
					viewBox="0 0 100 24"
					class="mt-2 h-6 w-full"
					preserveAspectRatio="none"
					aria-hidden="true"
				>
					<polyline
						fill="none"
						stroke="var(--color-primary)"
						stroke-width="1.5"
						vector-effect="non-scaling-stroke"
						points={pts
							.map(
								(v, i) =>
									`${(i / (pts.length - 1)) * 100},${22 - (hi === lo ? 11 : ((v - lo) / (hi - lo)) * 20)}`
							)
							.join(' ')}
					/>
				</svg>
				<div class="text-[10px] text-base-content/40">
					últimos {pts.length} dias (com a quantidade de hoje)
				</div>
			{/if}
			{#if editingCoin}
				<form
					class="mt-2 flex items-center gap-1"
					onsubmit={(e) => {
						e.preventDefault();
						saveHolding();
					}}
				>
					<select
						class="select w-16 select-xs"
						value={coin}
						onchange={(e) => pickCoin(e.currentTarget.value)}
					>
						<option value="BTC">BTC</option>
						<option value="ETH">ETH</option>
					</select>
					<select class="select w-20 select-xs" bind:value={byBrl} disabled={saving}>
						<option value={false}>moedas</option>
						<option value={true}>em R$</option>
					</select>
					<input
						class="input input-xs w-24"
						inputmode="decimal"
						placeholder={byBrl ? 'Valor em R$' : 'Quantidade'}
						bind:value={qty}
						disabled={saving}
					/>
					<button type="submit" class="btn btn-xs btn-primary" disabled={saving}>
						{#if saving}<span class="loading loading-xs loading-spinner"></span>{/if}
						{saving ? 'Salvando…' : 'Salvar'}
					</button>
					<button
						type="button"
						class="btn btn-ghost btn-xs"
						disabled={saving}
						onclick={() => (editingCoin = false)}>×</button
					>
				</form>
			{:else}
				<button
					type="button"
					class="mt-1 inline-flex items-center gap-1 text-[10px] text-base-content/50 hover:text-base-content"
					onclick={() => {
						pickCoin(coin);
						editingCoin = true;
					}}
				>
					<PiggyBank size={11} />
					{(wallet.holdings?.length ?? 0) > 0 ? 'Corrigir quantidade' : 'Informar quantidade'}
				</button>
			{/if}
		{/if}
		{#if wallet.type === 'vr'}
			{@render valueEditor('Informar saldo do VR', 'Saldo do VR')}
		{/if}
		{#if wallet.type === 'cash'}
			{#if wallet.reserve != null}
				<div class="mt-1 text-[10px] text-base-content/50">
					conta {formatCurrency(wallet.balance - Number(wallet.reserve), wallet.currency)} + Rende Fácil
					{formatCurrency(Number(wallet.reserve), wallet.currency)}
				</div>
			{/if}
			{#if editing || wallet.institution?.toLowerCase().includes('brasil')}
				{@render valueEditor(
					wallet.reserve != null ? 'Corrigir saldo' : 'Informar saldo do app',
					'Saldo no app do BB'
				)}
			{/if}
		{/if}
		{#if wallet.balance_as_of && wallet.type !== 'card'}
			<div class="mt-1 text-[10px] text-base-content/40">
				{wallet.type === 'invest' || wallet.type === 'vr'
					? 'valor informado'
					: 'saldo informado pelo banco'} em {brDate(wallet.balance_as_of)}
			</div>
		{/if}
		{#each wallet.gaps ?? [] as gap}
			<div class="mt-1 flex items-start gap-1 text-[10px] text-warning">
				<AlertTriangle size={11} class="mt-px shrink-0" />
				Faltam lançamentos entre {brDate(gap.start)} e {brDate(gap.end)} (≈ {formatCurrency(
					Math.abs(Number(gap.missing)),
					wallet.currency
				)})
			</div>
		{/each}
	</div>
</div>
