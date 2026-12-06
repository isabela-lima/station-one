<script lang="ts">
	import type { Transaction } from '$lib/models/types';
	import { ArrowUpRight, ArrowDownRight, ArrowLeftRight, RefreshCcw } from 'lucide-svelte';
	import { KIND_LABELS } from '$lib/finance';

	const neutral = (kind: string) =>
		kind === 'transfer' || kind === 'investment' || kind === 'adjustment';
	const tone = (tx: Transaction) =>
		neutral(tx.kind)
			? 'var(--color-base-content)'
			: tx.amount < 0
				? 'var(--color-error)'
				: 'var(--color-success)';

	let { transactions }: { transactions: Transaction[] } = $props();

	function formatCurrency(amount: number, currency: string) {
		return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(amount);
	}

	function formatDate(dateString: string) {
		const date = new Date(dateString);
		return date.toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' });
	}
</script>

<div class="space-y-2">
	{#each transactions as tx (tx.id)}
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
				<div class="text-[10px] text-base-content/40">{formatDate(tx.date)}</div>
			</div>
		</div>
	{/each}

	{#if transactions.length === 0}
		<div class="py-8 text-center text-sm text-base-content/30 italic">
			Nenhuma transação recente.
		</div>
	{/if}
</div>
