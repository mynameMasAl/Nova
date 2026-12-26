-- Full Supabase schema for Nova (Design System + Phase 1 mobile queue compatibility).
-- Applied via migrations: nova_phase1_queue and nova_core_schema.

begin;

create extension if not exists "pgcrypto" with schema extensions;

create type public.task_category as enum ('kampus', 'komunitas', 'project');
create type public.task_origin as enum ('gmail', 'whatsapp', 'discord', 'manual');
create type public.task_status as enum ('baru', 'dikerjakan', 'selesai', 'diabaikan');
create type public.calendar_status as enum ('none', 'asked', 'added', 'declined');
create type public.rule_action as enum ('notify', 'quiet', 'ask');
create type public.approval_status as enum ('pending', 'approved', 'rejected', 'expired');
create type public.job_status as enum ('queued', 'running', 'done', 'failed', 'cancelled');

create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default 'Alvin',
  language text not null default 'auto',
  tone text not null default 'casual',
  timezone text not null default 'Asia/Jakarta',
  briefing_time time not null default '07:00',
  settings jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table public.tasks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  title text not null,
  detail text,
  category public.task_category not null,
  origin public.task_origin not null,
  origin_ref text,
  deadline timestamptz,
  priority smallint not null default 2 check (priority between 1 and 4),
  status public.task_status not null default 'baru',
  calendar_status public.calendar_status not null default 'none',
  calendar_event_id text,
  dedupe_key text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, dedupe_key)
);
create index tasks_user_deadline_idx on public.tasks (user_id, deadline);
create index tasks_user_status_idx on public.tasks (user_id, status);

create table public.modes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  name text not null,
  theme text not null default 'dark' check (theme in ('dark', 'light')),
  dnd boolean not null default false,
  playlist_url text,
  allowed_notifications jsonb not null default '[]'::jsonb,
  is_active boolean not null default false,
  created_at timestamptz not null default now(),
  unique (user_id, name)
);
create unique index one_active_mode_idx on public.modes (user_id) where is_active;

create table public.rules (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  category text not null,
  condition jsonb not null default '{}'::jsonb,
  action public.rule_action not null default 'notify',
  position int not null default 0,
  created_at timestamptz not null default now()
);
create index rules_user_position_idx on public.rules (user_id, position);

create table public.summaries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  origin public.task_origin not null,
  summary_date date not null,
  short_text text not null,
  created_at timestamptz not null default now()
);
create index summaries_user_date_idx on public.summaries (user_id, summary_date desc);

create table public.approvals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  action_type text not null,
  payload jsonb not null,
  status public.approval_status not null default 'pending',
  expires_at timestamptz not null default now() + interval '1 hour',
  decided_at timestamptz,
  created_at timestamptz not null default now()
);
create index approvals_user_status_idx on public.approvals (user_id, status, created_at desc);

create table public.jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  kind text not null,
  input jsonb not null default '{}'::jsonb,
  status public.job_status not null default 'queued',
  result jsonb,
  error text,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);
create index jobs_user_status_idx on public.jobs (user_id, status, created_at);

create table public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  title text not null,
  body text not null,
  level text not null default 'normal' check (level in ('low', 'normal', 'urgent')),
  related_task uuid references public.tasks(id) on delete set null,
  read_at timestamptz,
  created_at timestamptz not null default now()
);
create index notifications_user_created_idx on public.notifications (user_id, created_at desc);
create index notifications_related_task_idx on public.notifications (related_task) where related_task is not null;

create table public.command_log (
  id bigserial primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  command text not null,
  result text,
  created_at timestamptz not null default now()
);
create index command_log_user_created_idx on public.command_log (user_id, created_at desc);

create or replace function public.set_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at = now();
  return new;
end $$;

create trigger tasks_updated before update on public.tasks
  for each row execute function public.set_updated_at();

create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (id, display_name)
  values (new.id, coalesce(new.raw_user_meta_data->>'full_name', 'Alvin'))
  on conflict (id) do nothing;
  return new;
end $$;

create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

revoke all on function public.set_updated_at() from public, anon, authenticated;
revoke all on function public.handle_new_user() from public, anon, authenticated;

alter table public.profiles enable row level security;
alter table public.tasks enable row level security;
alter table public.modes enable row level security;
alter table public.rules enable row level security;
alter table public.summaries enable row level security;
alter table public.approvals enable row level security;
alter table public.jobs enable row level security;
alter table public.notifications enable row level security;
alter table public.command_log enable row level security;

create policy "own profile" on public.profiles
  for all to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));
create policy "own tasks" on public.tasks
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own modes" on public.modes
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own rules" on public.rules
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own summaries" on public.summaries
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own approvals" on public.approvals
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own jobs" on public.jobs
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own notifications" on public.notifications
  for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own log" on public.command_log
  for select to authenticated
  using (user_id = (select auth.uid()));
create policy "own log insert" on public.command_log
  for insert to authenticated
  with check (user_id = (select auth.uid()));

revoke all on public.profiles, public.tasks, public.modes, public.rules, public.summaries, public.approvals, public.jobs, public.notifications, public.command_log from public, anon, authenticated;
grant select, insert, update, delete on public.profiles, public.tasks, public.modes, public.rules, public.summaries, public.approvals, public.jobs, public.notifications to authenticated;
grant select, insert on public.command_log to authenticated;
grant usage, select on sequence public.command_log_id_seq to authenticated;

alter publication supabase_realtime add table public.notifications, public.approvals, public.jobs, public.modes, public.tasks, public.nova_tasks, public.nova_commands, public.nova_desktop;

commit;
