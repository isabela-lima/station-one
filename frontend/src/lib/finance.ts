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
