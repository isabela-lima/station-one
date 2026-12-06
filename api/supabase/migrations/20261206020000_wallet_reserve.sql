-- ═══════════════════════════════════════════════════════════
-- Station One — Reserva automática da conta (BB Rende Fácil)
--
-- O extrato só mostra as aplicações/resgates do Rende Fácil, não o saldo investido,
-- e o banco usa esse dinheiro para cobrir a conta. O usuário informa quanto havia
-- (reserve_balance) numa data (reserve_as_of); o app acompanha os movimentos
-- "Rende Fácil" depois dessa data. Idempotente.
-- ═══════════════════════════════════════════════════════════

alter table wallets add column if not exists reserve_balance numeric(12, 2);
alter table wallets add column if not exists reserve_as_of date;
