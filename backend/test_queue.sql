-- Run in an isolated PostgreSQL database with two existing fixture users.
-- Set psql variables user_a and user_b to their respective UUIDs.
begin;
set local role authenticated;
select set_config('request.jwt.claim.sub', :'user_a', true);
insert into public.nova_commands(id, task_title, execute_by) values
  (gen_random_uuid(), 'Rapat', null),
  (gen_random_uuid(), 'Terlambat', now() - interval '1 hour'),
  (gen_random_uuid(), 'Lewati', now() - interval '1 hour');
do $$ begin
  if public.nova_laptop_online() then raise exception 'expected offline'; end if;
  if public.nova_desktop_tick() <> 3 then raise exception 'expected three'; end if;
  if public.nova_desktop_tick() <> 0 then raise exception 'unexpected replay'; end if;
  if not public.nova_laptop_online() then raise exception 'expected online'; end if;
  if (select count(*) from public.nova_tasks) <> 1 then raise exception 'task count'; end if;
  if (select count(*) from public.nova_commands where status='confirm') <> 2 then raise exception 'expiry'; end if;
end $$;
update public.nova_commands set status='queued',execute_by=null where status='confirm' and task_title='Terlambat';
update public.nova_commands set status='skipped' where status='confirm' and task_title='Lewati';
select public.nova_desktop_tick();
do $$ begin
  if (select count(*) from public.nova_tasks) <> 2 then raise exception 'decision failed'; end if;
end $$;
select set_config('request.jwt.claim.sub', :'user_b', true);
do $$ begin
  if exists(select 1 from public.nova_tasks) or exists(select 1 from public.nova_commands)
    or public.nova_laptop_online() then raise exception 'cross-user access'; end if;
end $$;
rollback;
