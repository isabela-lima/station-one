// ─── Toast ────────────────────────────────────────────────────────────────────

export interface Toast {
	id: string;
	message: string;
	type: 'success' | 'error' | 'info';
}

// ─── Tarefas / Projetos ───────────────────────────────────────────────

export interface Item {
	id: string;
	user_id: string;
	type: 'task';
	content: string;
	title?: string | null;
	completed: boolean;
	priority: boolean;
	/** Dia do prazo, "YYYY-MM-DD" (sem hora) — use os helpers de $lib/dates */
	due_date?: string | null;
	/** Projeto à qual a tarefa pertence (antes: "marco") */
	goal_id: string | null;
	completed_at: string | null;
	created_at: string;
}

// ─── Diário ──────────────────────────────────────────────────────────

export interface LogEntry {
	id: string;
	date: string;
	content: string;
	url: string | null;
	created_at: string;
}

export interface Recap {
	tasks_done: string[];
	habits_done: { name: string; emoji: string }[];
	spent: number;
	income: number;
	top_categories: { category: string; amount: number }[];
}

export interface JournalDay {
	date: string;
	mood: number | null;
	energy: number | null;
	entries: LogEntry[];
	recap: Recap;
}

export interface DaySummary {
	date: string;
	mood: number | null;
	energy: number | null;
	entries_count: number;
	first_entry: string | null;
	tasks_done: number;
	habits_done: number;
	spent: number;
}

export interface Checkin {
	date: string;
	mood: number | null;
	energy: number | null;
}

export interface Habit {
	id: string;
	user_id: string;
	name: string;
	emoji: string;
	streak: number;
	completed_today: boolean;
	created_at: string;
}

export interface Goal {
	id: string;
	user_id: string;
	title: string;
	created_at: string;
}

export interface WishlistItem {
	id: string;
	user_id: string;
	title: string;
	url: string;
	image_url?: string;
	description?: string;
	current_price: number;
	target_price: number;
	currency: string;
	created_at: string;
}

export interface Wallet {
	id: string;
	user_id: string;
	name: string;
	type: 'cash' | 'vr' | 'inflow' | 'card' | 'invest';
	emoji: string;
	institution?: string | null;
	currency: string;
	balance: number;
	/** Rende Fácil (reserva que cobre a conta), já somado em `balance` */
	/** carteira de investimento: moedas valorizadas pela cotação */
	holdings?: {
		symbol: string;
		name: string;
		quantity: number;
		price: number | null;
		value: number | null;
		change_pct?: number | null;
	}[];
	value_history?: number[];
	monthly_goal?: number | null;
	saved_this_month?: number | null;
	invested?: number | null;
	reserve?: number | null;
	reserve_as_of?: string | null;
	/** data do último saldo informado pelo banco (extrato importado) */
	balance_as_of?: string | null;
	/** intervalos em que faltam lançamentos entre dois saldos do banco */
	gaps?: { start: string; end: string; missing: number }[];
	created_at: string;
}

export interface WalletSuggestion {
	category: string;
	suggested_wallet_type: string;
	reason: string;
}

/** Só gasto e entrada contam como gasto/renda; o resto mexe no saldo sem contar */
export type TransactionKind = 'expense' | 'income' | 'transfer' | 'investment' | 'adjustment';

export interface Transaction {
	id: string;
	user_id: string;
	wallet_id: string;
	amount: number;
	currency: string;
	category: string;
	kind: TransactionKind;
	description?: string;
	date: string;
	is_recurring: boolean;
	created_at: string;
}

export interface Debt {
	id: string;
	user_id: string;
	name: string;
	original_amount: number;
	current_amount: number;
	monthly_payment: number;
	currency: string;
	start_date: string;
	created_at: string;
}

export interface Budget {
	id: string;
	user_id: string;
	wallet_id?: string;
	category: string;
	limit_amount: number;
	currency: string;
	period: string;
	spent: number;
}

export interface DebtProjection {
	debt_id: string;
	current_amount: number;
	monthly_payment: number;
	estimated_end_date: string;
	months_remaining: number;
	timeline: Array<{ month: string; remaining_amount: number }>;
}

export interface HealthLog {
	id: string;
	user_id: string;
	date: string;
	trained: boolean;
	hrv_score?: number;
	energy_level?: number;
	notes?: string;
	created_at: string;
}

export interface PersonalROI {
	monthly_cost: number;
	trainings_this_month: number;
	cost_per_training?: number;
	target_trainings: number;
	target_cost_per_training: number;
	status: 'validated' | 'partial' | 'at_risk';
	message: string;
}

export interface AutonomyIndicator {
	days_of_runway: number;
	avg_daily_expense: number;
	free_balance: number;
	currency: string;
}

export interface FinanceOverview {
	wallets: Wallet[];
	total_debt: number;
	autonomy: AutonomyIndicator;
	alerts: string[];
}

export interface SimulatorResponse {
	purchase_amount: number;
	installments: number;
	monthly_impact: number;
	three_month_projection: Array<{
		month: string;
		installment_amount: number;
		projected_free_balance: number;
		debt_impact: number;
	}>;
	debt_payoff_delay_months: number;
	recommendation: 'go' | 'caution' | 'avoid';
	reason: string;
}

// ─── Configurações e assistente ──────────────────────────────────────────────

export interface ModelOption {
	id: string;
	label: string;
	description: string;
	input_per_mtok: string;
	output_per_mtok: string;
}

export interface UserSettings {
	has_anthropic_key: boolean;
	/** "…a1b2" — a chave em si nunca chega ao navegador */
	anthropic_key_hint: string | null;
	assistant_model: string;
	models: ModelOption[];
}

export interface AssistantUsage {
	month: string;
	calls: number;
	input_tokens: number;
	output_tokens: number;
	cost_usd: string;
}

export type ExpenseCategory =
	| 'food'
	| 'transport'
	| 'health'
	| 'personal'
	| 'debt'
	| 'savings'
	| 'pharma'
	| 'other'
	| 'salary'
	| 'extra_income'
	| 'subscriptions'
	| 'shopping'
	| 'leisure'
	| 'bills'
	| 'travel';

/** Ações propostas pelo assistente (o usuário revisa antes de aplicar) */
export type AssistantAction =
	| {
			type: 'create_task';
			content: string;
			due_date: string | null;
			goal_id: string | null;
			goal_title?: string | null;
			priority: boolean;
	  }
	| {
			type: 'create_transaction';
			kind: 'expense' | 'income';
			amount: number;
			category: ExpenseCategory;
			description: string | null;
			date: string | null;
			wallet_id: string | null;
			wallet_name?: string | null;
	  }
	| { type: 'add_journal_entry'; content: string }
	| { type: 'set_checkin'; mood: number | null; energy: number | null };

export interface CaptureResponse {
	summary: string;
	question: string | null;
	actions: AssistantAction[];
	wallets: { id: string; name: string }[];
	model: string;
	cost_usd: string;
}

// ─── Importação de extratos e faturas ───────────────────

export interface ImportRow {
	key: string;
	date: string;
	description: string;
	amount: number;
	kind: TransactionKind;
	category: ExpenseCategory;
	installment_num: number | null;
	installment_total: number | null;
	/** quando o banco lançou (a data do lançamento pode ser a da compra) */
	posted: string | null;
	section: string | null;
	/** já importado antes */
	duplicate: boolean;
}

export interface ImportWallet {
	id: string | null;
	name: string;
	type: Wallet['type'];
	emoji: string;
	institution: string;
	external_id: string;
}

export interface ImportPreview {
	source: 'ofx-account' | 'ofx-card' | 'bb-fatura' | 'mp-fatura' | 'bradescard-fatura';
	title: string;
	period_start: string | null;
	period_end: string | null;
	wallet: ImportWallet;
	/** saldo que o banco informa no extrato (só conta) */
	ledger_balance: number | null;
	ledger_date: string | null;
	/** meses (AAAA-MM) que o arquivo cobre */
	months: string[];
	notes: string[];
	warnings: string[];
	rows: ImportRow[];
}

export interface ImportResult {
	wallet_id: string;
	imported: number;
	skipped: number;
	checkpoint_saved: boolean;
	/** saldo atual da carteira depois de importar */
	balance: number;
}

export interface MonthSummary {
	month: string;
	spent: number;
	income: number;
	by_category: { category: string; amount: number }[];
	by_wallet: { wallet_id: string | null; spent: number; income: number }[];
	/** meses que têm lançamentos, do mais recente ao mais antigo */
	months: string[];
}

export interface Insight {
	id: string;
	tone: 'good' | 'info' | 'warn';
	title: string;
	detail?: string | null;
}

export interface Insights {
	month: string;
	items: Insight[];
}

export interface HealthIndicator {
	id: string;
	label: string;
	value: string;
	status: 'good' | 'warn' | 'bad' | 'info';
	detail: string;
}

export interface Health {
	indicators: HealthIndicator[];
	commitments: { month: string; amount: number }[];
	commitments_total: number;
}
