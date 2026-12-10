-- The Efficient Firm: sales pipeline schema (PostgreSQL / Supabase)
-- Run once in the Supabase SQL editor, then run scripts/import_seed.py.

create table if not exists firms (
    id               serial primary key,
    name             text not null unique,
    segment          text,
    town             text,
    staff_size       text,
    owner_name       text,
    email            text,
    phone            text,
    website          text,
    personal_detail  text,
    source           text,
    date_added       date not null default current_date,
    stage            text not null default 'Prospect',
    next_action      text,
    next_action_date date,
    notes            text,
    research_notes   text,
    address          text,
    lat              double precision,
    lon              double precision,
    miles_from_home  numeric(5,1),
    place_id         text unique,
    quoted_value     numeric(12,2),
    won_value        numeric(12,2),
    won_date         date,
    lost_reason      text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);

create table if not exists touches (
    id            serial primary key,
    firm_id       integer not null references firms(id) on delete cascade,
    touch_date    date not null default current_date,
    channel       text not null,
    sequence_step integer check (sequence_step between 1 and 6),
    outcome       text,
    notes         text,
    created_at    timestamptz not null default now()
);
create index if not exists touches_firm_idx on touches(firm_id);
create index if not exists touches_date_idx on touches(touch_date);

create table if not exists stage_history (
    id         serial primary key,
    firm_id    integer not null references firms(id) on delete cascade,
    from_stage text,
    to_stage   text not null,
    changed_on date not null default current_date,
    created_at timestamptz not null default now()
);
create index if not exists stage_history_firm_idx on stage_history(firm_id);

create table if not exists email_drafts (
    id         serial primary key,
    firm_id    integer not null references firms(id) on delete cascade,
    subject    text,
    body       text,
    status     text not null default 'Draft',
    created_at timestamptz not null default now()
);

-- Settings (edited on the Settings page)
create table if not exists sequence_steps (
    step       integer primary key,
    day_offset integer not null,
    channel    text not null,
    action     text not null
);

create table if not exists targets (
    measure       text primary key,
    label         text not null,
    weekly_target integer,
    sort          integer not null default 0
);

create table if not exists segments (
    name text primary key,
    fit  integer not null default 1 check (fit between 1 and 3),
    sort integer not null default 0
);

create table if not exists size_bands (
    band      text primary key,
    est_value numeric(12,2) not null,
    basis     text,
    sort      integer not null default 0
);

create table if not exists list_values (
    kind  text not null,   -- town, source, stage, channel, outcome
    value text not null,
    sort  integer not null default 0,
    primary key (kind, value)
);

-- Saved Google Maps searches that build and refresh the prospect list
create table if not exists lead_searches (
    query   text primary key,
    segment text not null,
    active  boolean not null default true,
    sort    integer not null default 0
);

create table if not exists weekly_inputs (
    week  date primary key,   -- Monday of the week
    reels integer not null default 0
);

create table if not exists app_settings (
    key   text primary key,
    value text
);

-- Google Ads daily campaign stats, written by scripts/google_ads_sync.js (runs inside Google Ads)
create table if not exists ads_daily (
    day               date not null,
    campaign_id       text not null,
    campaign          text,
    status            text,
    daily_budget      numeric(12,2),
    impressions       integer not null default 0,
    clicks            integer not null default 0,
    cost              numeric(12,2) not null default 0,
    conversions       numeric(10,2) not null default 0,
    conversions_value numeric(12,2) not null default 0,
    synced_at         timestamptz not null default now(),
    primary key (day, campaign_id)
);

-- The Google Ads script calls this function through Supabase's REST API with the anon key.
-- It can only upsert ad stats; it cannot read or change anything else.
create or replace function sync_ads(payload jsonb) returns integer
language plpgsql security definer set search_path = public as $$
declare n integer;
begin
    insert into ads_daily (day, campaign_id, campaign, status, daily_budget, impressions, clicks,
                           cost, conversions, conversions_value, synced_at)
    select x.day, x.campaign_id, x.campaign, x.status, x.daily_budget, x.impressions, x.clicks,
           x.cost, x.conversions, x.conversions_value, now()
    from jsonb_to_recordset(payload) as x(day date, campaign_id text, campaign text, status text,
        daily_budget numeric, impressions integer, clicks integer, cost numeric,
        conversions numeric, conversions_value numeric)
    on conflict (day, campaign_id) do update set
        campaign = excluded.campaign, status = excluded.status, daily_budget = excluded.daily_budget,
        impressions = excluded.impressions, clicks = excluded.clicks, cost = excluded.cost,
        conversions = excluded.conversions, conversions_value = excluded.conversions_value,
        synced_at = now();
    get diagnostics n = row_count;
    return n;
end $$;
revoke all on function sync_ads(jsonb) from public;

-- Sign-in tokens for connected services (e.g. Outlook). Never exposed through the REST API.
create table if not exists oauth_tokens (
    provider   text primary key,
    account    text,
    secret     text not null,
    updated_at timestamptz not null default now()
);

-- Supabase exposes every table through its REST API. Turn on row level security with no
-- policies, so only the app's own database login (which bypasses RLS) can read or write.
do $$
declare t text;
begin
    foreach t in array array['firms','touches','stage_history','email_drafts','sequence_steps',
        'targets','segments','size_bands','list_values','weekly_inputs','app_settings','ads_daily',
        'lead_searches','oauth_tokens']
    loop
        execute format('alter table %I enable row level security', t);
    end loop;
    if exists (select 1 from pg_roles where rolname = 'anon') then
        grant execute on function sync_ads(jsonb) to anon;
    end if;
end $$;
