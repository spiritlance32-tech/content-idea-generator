-- Run this once in your Supabase project: SQL Editor -> New query -> Run

create table if not exists public.campaigns (
    id bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    brand_name text not null,
    objective text not null,
    duration_weeks integer not null default 4,
    qa_score real not null default 0,
    mode text not null default 'LIVE',
    payload_json jsonb not null
);

-- Index for fast newest-first history listing
create index if not exists idx_campaigns_created_at
    on public.campaigns (created_at desc);

-- If you use the SUPABASE_KEY = service_role key (recommended for server-side Streamlit Secrets),
-- RLS stays enabled and your app can still read/write securely.
alter table public.campaigns enable row level security;

-- Optional: uncomment ONLY if you prefer using the public anon key instead of service_role
-- create policy "Allow anon read/write campaigns"
--     on public.campaigns for all
--     using (true)
--     with check (true);
