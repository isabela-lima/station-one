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
			await api.finance.wallets.setReserve(wallet.id, { balance: n, as_of: today() });
			editing = false;
			onChanged();
		} catch {
			showToast('Saldo menor que o da conta: confira o valor', 'error');
		} finally {
			saving = false;
		}
	}

	function formatCurrency(amount: number, currency: string) {
		return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(amount);
	}
</script>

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
			<!-- Cartão não tem "saldo": o que importa é quanto foi gasto nele -->
			<div class="text-2xl font-bold tracking-tight">
				{formatCurrency(monthSpent, wallet.currency)}
			</div>
			<div class="mt-1 text-[10px] text-base-content/40">gasto em {monthName}</div>
		{:else}
			<div
				class="text-2xl font-bold tracking-tight"
				style="color: {wallet.balance < 0 ? 'var(--color-error)' : 'var(--color-base-content)'}"
			>
				{formatCurrency(wallet.balance, wallet.currency)}
			</div>
		{/if}
		{#if wallet.type === 'cash'}
			{#if wallet.reserve != null}
				<div class="mt-1 text-[10px] text-base-content/50">
					conta {formatCurrency(wallet.balance - Number(wallet.reserve), wallet.currency)} + Rende Fácil
					{formatCurrency(Number(wallet.reserve), wallet.currency)}
				</div>
			{/if}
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
						placeholder="Saldo no app do BB"
						bind:value
					/>
					<button type="submit" class="btn btn-xs btn-primary" disabled={saving}>Salvar</button>
					<button type="button" class="btn btn-ghost btn-xs" onclick={() => (editing = false)}
						>×</button
					>
				</form>
			{:else if wallet.institution?.toLowerCase().includes('brasil')}
				<button
					type="button"
					class="mt-1 inline-flex items-center gap-1 text-[10px] text-base-content/50 hover:text-base-content"
					onclick={startEdit}
				>
					<PiggyBank size={11} />
					{wallet.reserve != null ? 'Corrigir saldo' : 'Informar saldo do app'}
				</button>
			{/if}
		{/if}
		{#if wallet.balance_as_of}
			<div class="mt-1 text-[10px] text-base-content/40">
				saldo informado pelo banco em {brDate(wallet.balance_as_of)}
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
