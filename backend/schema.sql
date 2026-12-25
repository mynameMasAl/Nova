-- Run in the Nova project's SQL editor. The two RPCs run as the signed-in user.
begin;

create table public.nova_tasks (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users on delete cascade,
  title text not null check (length(trim(title)) between 1 and 2000),
  due_at timestamptz,
  completed boolean not null default false,
  created_at timestamptz not null default now()
);
create index nova_tasks_owner_due on public.nova_tasks(owner_id, due_at);

create table public.nova_commands (
  id uuid primary key,
  owner_id uuid not null default auth.uid() references auth.users on delete cascade,
  task_title text not null check (length(trim(task_title)) between 1 and 2000),
  execute_by timestamptz,
  status text not null default 'queued'
    check (status in ('queued','confirm','done','skipped')),
  created_at timestamptz not null default now()
);
create index nova_commands_owner_status on public.nova_commands(owner_id,status,created_at);

create table public.nova_desktop (
  owner_id uuid primary key default auth.uid() references auth.users on delete cascade,
  last_seen timestamptz not null default now()
);

alter table public.nova_tasks enable row level security;
alter table public.nova_commands enable row level security;
alter table public.nova_desktop enable row level security;
create policy own_tasks on public.nova_tasks to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_commands on public.nova_commands to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_desktop on public.nova_desktop to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

revoke all on public.nova_tasks, public.nova_commands, public.nova_desktop from public, anon, authenticated;
grant select, insert, update on public.nova_tasks, public.nova_commands, public.nova_desktop to authenticated;

create function public.nova_desktop_tick() returns integer
language plpgsql security invoker set search_path = '' as $$
declare
  item public.nova_commands;
  processed integer := 0;
begin
  insert into public.nova_desktop(owner_id,last_seen) values(auth.uid(),now())
  on conflict(owner_id) do update set last_seen=excluded.last_seen;
  for item in select * from public.nova_commands
    where owner_id=auth.uid() and status='queued'
    order by created_at,id limit 25 for update skip locked
  loop
    if item.execute_by is not null and item.execute_by < now() then
      update public.nova_commands set status='confirm' where id=item.id;
    else
      insert into public.nova_tasks(id,owner_id,title) values(item.id,item.owner_id,item.task_title);
      update public.nova_commands set status='done' where id=item.id;
    end if;
    processed := processed + 1;
  end loop;
  return processed;
end $$;

create function public.nova_laptop_online() returns boolean
language sql stable security invoker set search_path = '' as $$
  select exists(select 1 from public.nova_desktop where owner_id=auth.uid()
    and last_seen > now() - interval '45 seconds');
$$;
revoke all on function public.nova_desktop_tick(), public.nova_laptop_online() from public, anon;
grant execute on function public.nova_desktop_tick(), public.nova_laptop_online() to authenticated;
commit;
