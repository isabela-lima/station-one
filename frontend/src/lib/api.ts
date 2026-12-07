import type {
	AssistantAction,
	AssistantUsage,
	CaptureResponse,
	UserSettings,
	Budget,
	Checkin,
	DaySummary,
	JournalDay,
	LogEntry,
	Debt,
	DebtProjection,
	FinanceOverview,
	ImportPreview,
	ImportResult,
	ImportRow,
	MonthSummary,
	Health,
	Insights,
	Goal,
	Habit,
	HealthLog,
	Item,
	PersonalROI,
	SimulatorResponse,
	Transaction,
	TransactionKind,
	Wallet,
	WalletSuggestion,
	WishlistItem
} from './models/types';
import { getAuthToken } from './supabase';

/** Erro da API com o status HTTP (ex.: 409 = assistente sem chave configurada) */
export class ApiError extends Error {
	constructor(
		message: string,
		readonly status: number
	) {
		super(message);
		this.name = 'ApiError';
	}
}

/** `detail` do FastAPI: texto, ou lista de erros de validação (422) */
function errorMessage(detail: unknown, fallback: string): string {
	if (typeof detail === 'string') return detail;
	if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
	return fallback;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
	const token = await getAuthToken();
	// Mesma origem: o servidor do frontend repassa /api para o FastAPI (hooks.server.ts)
	const res = await fetch(`/api${path}`, {
		...options,
		headers: {
			// Upload (FormData): o navegador define o Content-Type com o boundary
			...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
			// A API usa isso para saber qual é o "hoje" do usuário (hábitos, log diário)
			'X-Timezone': Intl.DateTimeFormat().resolvedOptions().timeZone,
			...(token ? { Authorization: `Bearer ${token}` } : {}),
			...options.headers
		}
	});
	if (!res.ok) {
		const err = await res.json().catch(() => ({ detail: res.statusText }));
		throw new ApiError(errorMessage(err.detail, `HTTP ${res.status}`), res.status);
	}
	if (res.status === 204) return undefined as T;
	return res.json();
}

// ─── Tarefas ──────────────────────────────────────────────

export const items = {
	list: (params?: { goal_id?: string; priority?: boolean; completed?: boolean }) => {
		const q = new URLSearchParams({ type: 'task' });
		if (params?.goal_id) q.set('goal_id', params.goal_id);
		if (params?.priority !== undefined) q.set('priority', String(params.priority));
		if (params?.completed !== undefined) q.set('completed', String(params.completed));
		return request<Item[]>(`/items?${q}`);
	},
	create: (body: {
		content: string;
		goal_id?: string | null;
		due_date?: string | null;
		priority?: boolean;
	}) =>
		request<Item>('/items', { method: 'POST', body: JSON.stringify({ type: 'task', ...body }) }),
	update: (
		id: string,
		body: Partial<Pick<Item, 'content' | 'completed' | 'priority' | 'goal_id' | 'due_date'>>
	) => request<Item>(`/items/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
	delete: (id: string) => request<void>(`/items/${id}`, { method: 'DELETE' })
};

// ─── Diário ────────────────────────────────────

export const journal = {
	today: () => request<JournalDay>('/journal/today'),
	day: (date: string) => request<JournalDay>(`/journal/days/${date}`),
	history: (params?: { before?: string; days?: number }) => {
		const q = new URLSearchParams();
		if (params?.before) q.set('before', params.before);
		if (params?.days) q.set('days', String(params.days));
		return request<DaySummary[]>(`/journal/history?${q}`);
	},
	checkin: (date: string, body: { mood?: number | null; energy?: number | null }) =>
		request<Checkin>(`/journal/days/${date}/checkin`, {
			method: 'PUT',
			body: JSON.stringify(body)
		}),
	addEntry: (body: { content: string; url?: string | null }) =>
		request<LogEntry>('/journal/entries', { method: 'POST', body: JSON.stringify(body) }),
	deleteEntry: (id: string) => request<void>(`/journal/entries/${id}`, { method: 'DELETE' })
};

// ─── Habits ─────────────────────────────────────────────

export const habits = {
	list: () => request<Habit[]>('/habits'),
	create: (body: { name: string; emoji: string }) =>
		request<Habit>('/habits', { method: 'POST', body: JSON.stringify(body) }),
	toggleToday: (id: string) => request<Habit>(`/habits/${id}/toggle-today`, { method: 'POST' }),
	delete: (id: string) => request<void>(`/habits/${id}`, { method: 'DELETE' })
};

// ─── Goals ────────────────────────────────────────────────

export const goals = {
	list: () => request<Goal[]>('/goals'),
	create: (body: { title: string }) =>
		request<Goal>('/goals', { method: 'POST', body: JSON.stringify(body) }),
	delete: (id: string) => request<void>(`/goals/${id}`, { method: 'DELETE' })
};

// ─── Wishlist ─────────────────────────────────────────────

export const wishlist = {
	list: () => request<WishlistItem[]>('/wishlist'),
	create: (body: Omit<WishlistItem, 'id' | 'user_id' | 'created_at'>) =>
		request<WishlistItem>('/wishlist', { method: 'POST', body: JSON.stringify(body) }),
	delete: (id: string) => request<void>(`/wishlist/${id}`, { method: 'DELETE' })
};

// ─── Finance ──────────────────────────────────────────────

export const finance = {
	summary: (month: string) => request<MonthSummary>(`/finance/summary?month=${month}`),
	health: () => request<Health>('/finance/health'),
	insights: (month: string) => request<Insights>(`/finance/insights?month=${month}`),
	imports: {
		preview: (file: File) => {
			const form = new FormData();
			form.append('file', file);
			return request<ImportPreview>('/finance/import/preview', { method: 'POST', body: form });
		},
		commit: (body: {
			wallet_id?: string;
			new_wallet?: Pick<
				ImportPreview['wallet'],
				'name' | 'type' | 'emoji' | 'institution' | 'external_id'
			>;
			rows: Pick<
				ImportRow,
				| 'key'
				| 'date'
				| 'description'
				| 'amount'
				| 'kind'
				| 'category'
				| 'installment_num'
				| 'installment_total'
				| 'posted'
			>[];
			checkpoint?: { as_of: string; balance: number };
		}) =>
			request<ImportResult>('/finance/import/commit', {
				method: 'POST',
				body: JSON.stringify(body)
			})
	},
	overview: () => request<FinanceOverview>('/finance/overview'),

	wallets: {
		list: () => request<Wallet[]>('/finance/wallets'),
		create: (body: { name: string; type: string; emoji?: string; currency?: string }) =>
			request<Wallet>('/finance/wallets', { method: 'POST', body: JSON.stringify(body) }),
		setGoal: (id: string, monthly: number | null) =>
			request<Wallet>(`/finance/wallets/${id}/goal`, {
				method: 'PUT',
				body: JSON.stringify({ monthly })
			}),
		setValue: (id: string, body: { value: number; as_of: string }) =>
			request<Wallet>(`/finance/wallets/${id}/value`, {
				method: 'PUT',
				body: JSON.stringify(body)
			}),
		setHolding: (id: string, body: { symbol: string; quantity?: number; value_brl?: number }) =>
			request<Wallet>(`/finance/wallets/${id}/holdings`, {
				method: 'PUT',
				body: JSON.stringify(body)
			}),
		setReserve: (id: string, body: { balance: number; as_of: string }) =>
			request<Wallet>(`/finance/wallets/${id}/reserve`, {
				method: 'PUT',
				body: JSON.stringify(body)
			}),
		balance: (id: string) => request<{ balance: number }>(`/finance/wallets/${id}/balance`),
		suggest: (category: string) =>
			request<WalletSuggestion>(`/finance/wallets/suggest?category=${category}`)
	},

	transactions: {
		list: (params?: { wallet_id?: string; category?: string; month?: string; limit?: number }) => {
			const q = new URLSearchParams(params as Record<string, string>);
			return request<Transaction[]>(`/finance/transactions?${q}`);
		},
		create: (
			body: Omit<Transaction, 'id' | 'user_id' | 'created_at' | 'kind'> & { kind?: TransactionKind }
		) =>
			request<Transaction>('/finance/transactions', { method: 'POST', body: JSON.stringify(body) })
	},

	debts: {
		list: () => request<Debt[]>('/finance/debts'),
		create: (body: Omit<Debt, 'id' | 'user_id' | 'created_at'>) =>
			request<Debt>('/finance/debts', { method: 'POST', body: JSON.stringify(body) }),
		payment: (id: string, amount: number) =>
			request<Debt>(`/finance/debts/${id}/payment`, {
				method: 'PATCH',
				body: JSON.stringify({ amount })
			}),
		projection: (id: string) => request<DebtProjection>(`/finance/debts/${id}/projection`)
	},

	simulator: (body: { amount: number; installments: number }) =>
		request<SimulatorResponse>('/finance/simulator', {
			method: 'POST',
			body: JSON.stringify(body)
		}),

	budgets: {
		list: () => request<Budget[]>('/finance/budgets'),
		create: (body: {
			category: string;
			limit_amount: number;
			wallet_id?: string;
			currency?: string;
		}) => request<Budget>('/finance/budgets', { method: 'POST', body: JSON.stringify(body) }),
		delete: (id: string) => request<void>(`/finance/budgets/${id}`, { method: 'DELETE' })
	},

	healthLogs: {
		list: (month?: string) => {
			const q = month ? `?month=${month}` : '';
			return request<HealthLog[]>(`/finance/health-logs${q}`);
		},
		log: (body: { trained?: boolean; hrv_score?: number; energy_level?: number; notes?: string }) =>
			request<HealthLog>('/finance/health-logs', { method: 'POST', body: JSON.stringify(body) }),
		roi: () => request<PersonalROI>('/finance/health-logs/roi')
	}
};

// ─── Configurações ──────────────────────────────────────

export const settings = {
	get: () => request<UserSettings>('/settings'),
	setAnthropicKey: (apiKey: string) =>
		request<UserSettings>('/settings/anthropic-key', {
			method: 'PUT',
			body: JSON.stringify({ api_key: apiKey })
		}),
	deleteAnthropicKey: () => request<UserSettings>('/settings/anthropic-key', { method: 'DELETE' }),
	setModel: (model: string) =>
		request<UserSettings>('/settings', {
			method: 'PATCH',
			body: JSON.stringify({ assistant_model: model })
		}),
	usage: () => request<AssistantUsage>('/settings/usage')
};

// ─── Assistente ─────────────────────────────────────────

export const assistant = {
	capture: (text: string) =>
		request<CaptureResponse>('/assistant/capture', {
			method: 'POST',
			body: JSON.stringify({ text })
		}),
	apply: (actions: AssistantAction[]) =>
		request<{ created: Record<string, number> }>('/assistant/apply', {
			method: 'POST',
			body: JSON.stringify({ actions })
		})
};
