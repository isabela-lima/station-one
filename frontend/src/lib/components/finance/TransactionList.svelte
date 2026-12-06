<script lang="ts">
	import type { Transaction } from '$lib/models/types';
	import { ArrowUpRight, ArrowDownRight, ArrowLeftRight, RefreshCcw } from 'lucide-svelte';
	import { KIND_LABELS } from '$lib/finance';
	import { parseISODate } from '$lib/dates';

	const neutral = (kind: string) =>
		kind === 'transfer' || kind === 'investment' || kind === 'adjustment';
	const tone = (tx: Transaction) =>
		neutral(tx.kind)
			? 'var(--color-base-content)'
			: tx.amount < 0
				? 'var(--color-error)'
				: 'var(--color-success)';

	let { transactions, grouped = false }: { transactions: Transaction[]; grouped?: boolean } =
		$props();

	/** Dias na ordem recebida (a API manda do mais recente), com o gasto líquido de cada um */
	const days = $derived.by(() => {
		const map = new Map<string, Transaction[]>();
		for (const tx of transactions) map.set(tx.date, [...(map.get(tx.date) ?? []), tx]);
		return [...map.entries()].map(([date, items]) => ({
			date,
			items,
			spent: -items.filter((t) => t.kind === 'expense').reduce((s, t) => s + Number(t.amount), 0)
		}));
	});

	function dayHeading(iso: string) {
		return parseISODate(iso).toLocaleDateString('pt-BR', {
			weekday: 'long',
			day: '2-digit',
			month: 'long'
		});
	}

	function formatCurrency(amount: number, currency: string) {
		return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(amount);
	}

	function formatDate(dateString: string) {
		const date = parseISODate(dateString); // dia local: new Date('2026-11-03') mostraria 02/11
		return date.toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' });
	}
</script>

{#snippet row(tx: Transaction)}
	<div
		class="flex items-center justify-between rounded-lg p-3"
		style="background: color-mix(in oklab, var(--color-base-content) 3%, transparent); border: 1px solid color-mix(in oklab, var(--color-base-content) 5%, transparent)"
	>
		<div class="flex items-center gap-3">
			<div
				class="flex h-8 w-8 items-center justify-center rounded-full"
				style="background: color-mix(in oklab, {tone(tx)} 10%, transparent); color: {tone(tx)}"
			>
				{#if neutral(tx.kind)}
					<ArrowLeftRight size={14} />
				{:else if tx.amount < 0}
					<ArrowDownRight size={14} />
				{:else}
					<ArrowUpRight size={14} />
				{/if}
			</div>
			<div>
				<div class="text-sm leading-none font-medium">{tx.description || tx.category}</div>
				<div
					class="mt-1 flex items-center gap-1 text-[10px] tracking-wider text-base-content/40 uppercase"
				>
					{neutral(tx.kind) ? KIND_LABELS[tx.kind] : tx.category}
					{#if tx.is_recurring}
						<RefreshCcw size={8} class="inline opacity-50" />
					{/if}
				</div>
			</div>
		</div>
		<div class="text-right">
			<div class="text-sm font-semibold" style="color: {tone(tx)}">
				{formatCurrency(tx.amount, tx.currency)}
			</div>
			{#if !grouped}
				<div class="text-[10px] text-base-content/40">{formatDate(tx.date)}</div>
			{/if}
		</div>
	</div>
{/snippet}

<div class="space-y-2">
	{#if grouped}
		{#each days as day (day.date)}
			<div class="flex items-baseline justify-between px-1 pt-3 first:pt-0">
				<h4 class="text-xs font-semibold tracking-wider text-base-content/60 capitalize">
					{dayHeading(day.date)}
				</h4>
				{#if day.spent !== 0}
					<span class="text-[11px] text-base-content/40"
						>gasto {formatCurrency(day.spent, 'BRL')}</span
					>
				{/if}
			</div>
			{#each day.items as tx (tx.id)}{@render row(tx)}{/each}
		{/each}
	{:else}
		{#each transactions as tx (tx.id)}{@render row(tx)}{/each}
	{/if}

	{#if transactions.length === 0}
		<div class="py-8 text-center text-sm text-base-content/30 italic">
			{grouped ? 'Nenhum lançamento neste mês.' : 'Nenhuma transação recente.'}
		</div>
	{/if}
</div>
