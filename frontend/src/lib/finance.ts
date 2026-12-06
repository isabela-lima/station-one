import type { ExpenseCategory, TransactionKind } from './models/types';

export const CATEGORY_LABELS: Record<ExpenseCategory, string> = {
	food: 'Alimentação',
	transport: 'Transporte',
	health: 'Saúde',
	personal: 'Pessoal',
	debt: 'Dívidas',
	savings: 'Reserva',
	pharma: 'Farmácia',
	other: 'Outros',
	salary: 'Salário',
	extra_income: 'Renda extra',
	subscriptions: 'Assinaturas',
	shopping: 'Compras',
	leisure: 'Lazer',
	bills: 'Contas',
	travel: 'Viagens'
};

export const KIND_LABELS: Record<TransactionKind, string> = {
	expense: 'Gasto',
	income: 'Entrada',
	transfer: 'Transferência',
	investment: 'Investimento',
	adjustment: 'Ajuste'
};

/** Transferência, investimento e ajuste não têm categoria: só mexem no saldo */
export const kindHasCategory = (kind: TransactionKind) => kind === 'expense' || kind === 'income';

/** "2026-11" → "novembro de 2026" */
export function monthLabel(month: string): string {
	const [y, m] = month.split('-').map(Number);
	return new Date(y, m - 1, 1).toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' });
}

/** "2026-11-30" → "30/11/2026" (sem passar por Date: new Date("2026-11-30") é UTC e vira o dia anterior) */
export function brDate(iso: string): string {
	const [y, m, d] = iso.split('-');
	return `${d}/${m}/${y}`;
}

export function currentMonth(): string {
	const d = new Date(); // data local: toISOString() é UTC e viraria o mês à noite no último dia
	return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}
