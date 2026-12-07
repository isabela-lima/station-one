-- ═══════════════════════════════════════════════════════════
-- Station One — Saldo ancorado no banco (independe da ordem dos arquivos)
--
-- balance_checkpoints: o saldo que o banco informa num extrato (LEDGERBAL) e a
--   data a que ele se refere. O saldo atual de uma conta é o do checkpoint mais
--   recente + os lançamentos lançados depois dele; assim dá para importar meses
--   fora de ordem sem distorcer o saldo.
-- transactions.posted_on: data em que o banco lançou (a `date` pode ser a da
--   compra, anterior). É ela que decide se o lançamento já está no checkpoint.
-- Idempotente.
-- ═══════════════════════════════════════════════════════════

alter table transactions add column if not exists posted_on date;

create table if not exists balance_checkpoints (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid references auth.users(id) on delete cascade not null,
  wallet_id   uuid references wallets(id) on delete cascade not null,
  as_of       date not null,
  balance     numeric(12, 2) not null,
  source      text not null default 'import',
  created_at  timestamptz default now(),
  unique (wallet_id, as_of)
);

create index if not exists idx_balance_checkpoints_wallet on balance_checkpoints (wallet_id, as_of desc);

alter table balance_checkpoints enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'balance_checkpoints' and policyname = 'users_own_balance_checkpoints') then
    create policy "users_own_balance_checkpoints" on balance_checkpoints using (user_id = auth.uid());
  end if;
end $$;
