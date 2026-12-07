-- Station One — histórico diário da cotação das criptomoedas (R$ por unidade)
-- Uma linha por moeda por dia (a API grava a última cotação do dia). Idempotente.
create table if not exists crypto_quotes (
  symbol     text not null,
  day        date not null,
  price_brl  numeric(14, 2) not null,
  primary key (symbol, day)
);

alter table crypto_quotes enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename = 'crypto_quotes' and policyname = 'read_crypto_quotes') then
    create policy "read_crypto_quotes" on crypto_quotes for select to authenticated using (true);
  end if;
end $$;

-- Meta mensal de uma carteira de investimento (ex.: quanto guardar por mês no cofre).
alter table wallets add column if not exists monthly_goal numeric(12, 2);
