-- Station One — carteira de investimento (cripto do Nubank)
-- Novo tipo de carteira + quantidade de cada moeda (o valor vem da cotação). Idempotente.
alter table wallets drop constraint if exists wallets_type_check;
alter table wallets add constraint wallets_type_check
  check (type in ('cash', 'vr', 'inflow', 'card', 'invest'));

-- Quantidade de cada moeda numa carteira de investimento; o valor vem da cotação.
create table if not exists wallet_holdings (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid references auth.users(id) on delete cascade not null,
  wallet_id  uuid references wallets(id) on delete cascade not null,
  symbol     text not null,
  quantity   numeric(24, 10) not null,
  updated_at timestamptz default now(),
  unique (wallet_id, symbol)
);

alter table wallet_holdings enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'wallet_holdings' and policyname = 'users_own_wallet_holdings') then
    create policy "users_own_wallet_holdings" on wallet_holdings using (user_id = auth.uid());
  end if;
end $$;
