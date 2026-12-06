-- ═══════════════════════════════════════════════════════════
-- Station One — Importação de extratos e faturas
--
-- wallets: ganham o tipo 'card' (cartão de crédito), a instituição e um
--   external_id que identifica a conta no arquivo importado (assim o mesmo
--   extrato sempre cai na mesma carteira).
-- transactions:
--   kind        expense | income | transfer | investment | adjustment
--               Só 'expense' e 'income' entram nos gastos/renda. Transferência
--               entre contas, pagamento de fatura, aplicação e saldo inicial
--               mexem no saldo, mas não contam como gasto nem renda.
--   import_key  chave estável do lançamento importado; o índice único impede
--               importar o mesmo extrato duas vezes.
-- Idempotente: pode rodar de novo sem efeito.
-- ═══════════════════════════════════════════════════════════

alter table wallets drop constraint if exists wallets_type_check;
alter table wallets add constraint wallets_type_check
  check (type in ('cash', 'vr', 'inflow', 'card'));
alter table wallets add column if not exists institution text;
alter table wallets add column if not exists external_id text;
create unique index if not exists uq_wallets_user_external
  on wallets (user_id, external_id) where external_id is not null;

alter table transactions add column if not exists kind text;
update transactions set kind = case when amount < 0 then 'expense' else 'income' end where kind is null;
alter table transactions alter column kind set not null;
alter table transactions drop constraint if exists transactions_kind_check;
alter table transactions add constraint transactions_kind_check
  check (kind in ('expense', 'income', 'transfer', 'investment', 'adjustment'));

alter table transactions add column if not exists import_key text;
create unique index if not exists uq_transactions_wallet_import_key
  on transactions (wallet_id, import_key) where import_key is not null;
