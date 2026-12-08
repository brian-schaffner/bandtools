create table if not exists kit_seeds (
  key text primary key,
  seeded_at timestamptz not null default now()
);
