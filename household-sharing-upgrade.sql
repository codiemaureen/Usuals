-- Usuals: household sharing upgrade. Run on the existing Usuals Supabase project.
-- Existing household grocery lists are not changed by this migration.
create table if not exists public.household_invites (
  code uuid primary key default gen_random_uuid(),
  household_id uuid not null references public.households(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete cascade,
  expires_at timestamptz not null default (now() + interval '7 days'),
  redeemed_by uuid references auth.users(id) on delete set null,
  redeemed_at timestamptz,
  created_at timestamptz not null default now()
);
alter table public.household_invites enable row level security;
revoke all on public.household_invites from anon, authenticated;

create or replace function public.create_household_invite()
returns uuid language plpgsql security definer set search_path = ''
as $$
declare v_user uuid := (select auth.uid()); v_household uuid; v_code uuid;
begin
  select m.household_id into v_household from public.household_members m
  where m.user_id=v_user and m.role='owner' limit 1;
  if v_household is null then raise exception 'Only the household owner can invite members'; end if;
  if (select count(*) from public.household_invites i where i.household_id=v_household and i.redeemed_at is null and i.expires_at>now()) >= 10 then
    raise exception 'Too many active invitations. Try again later.';
  end if;
  insert into public.household_invites(household_id,created_by)
  values(v_household,v_user) returning code into v_code;
  return v_code;
end; $$;

create or replace function public.redeem_household_invite(p_code uuid)
returns uuid language plpgsql security definer set search_path = ''
as $$
declare v_user uuid := (select auth.uid()); v_inv public.household_invites%rowtype;
        v_old uuid; v_role text; v_members integer;
begin
  if v_user is null then raise exception 'Sign in required'; end if;
  select * into v_inv from public.household_invites where code=p_code for update;
  if not found or v_inv.redeemed_at is not null or v_inv.expires_at<=now() then
    raise exception 'This invitation is invalid, expired or already used';
  end if;
  if v_inv.created_by=v_user then raise exception 'You cannot join your own invitation'; end if;
  select m.household_id,m.role into v_old,v_role
  from public.household_members m where m.user_id=v_user limit 1 for update;
  if v_old=v_inv.household_id then raise exception 'You are already in this household'; end if;
  if v_old is not null then
    select count(*) into v_members from public.household_members where household_id=v_old;
    if v_role <> 'owner' or v_members <> 1 then
      raise exception 'Cannot leave a household with other members';
    end if;
    -- The user must explicitly confirm replacing their personal list in the app.
    delete from public.households where id=v_old and created_by=v_user;
    if not found then raise exception 'Could not replace the old household'; end if;
  end if;
  insert into public.household_members(household_id,user_id,role)
  values(v_inv.household_id,v_user,'member');
  update public.household_invites set redeemed_by=v_user,redeemed_at=now() where code=p_code;
  return v_inv.household_id;
end; $$;

create or replace function public.list_household_members()
returns table(user_id uuid, member_email text, member_role text)
language plpgsql security definer set search_path = ''
as $$
declare v_household uuid;
begin
  select m.household_id into v_household from public.household_members m
  where m.user_id=(select auth.uid()) limit 1;
  if v_household is null then raise exception 'Household membership required'; end if;
  return query select m.user_id,u.email::text,m.role
    from public.household_members m join auth.users u on u.id=m.user_id
    where m.household_id=v_household order by m.joined_at;
end; $$;

create or replace function public.remove_household_member(p_user_id uuid)
returns void language plpgsql security definer set search_path = ''
as $$
declare v_household uuid;
begin
  select m.household_id into v_household from public.household_members m
  where m.user_id=(select auth.uid()) and m.role='owner' limit 1;
  if v_household is null then raise exception 'Only the owner can remove members'; end if;
  if p_user_id=(select auth.uid()) then raise exception 'The owner cannot remove themselves'; end if;
  delete from public.household_members where household_id=v_household and user_id=p_user_id;
  if not found then raise exception 'Member not found'; end if;
end; $$;

revoke all on function public.create_household_invite() from public,anon;
revoke all on function public.redeem_household_invite(uuid) from public,anon;
revoke all on function public.list_household_members() from public,anon;
revoke all on function public.remove_household_member(uuid) from public,anon;
grant execute on function public.create_household_invite() to authenticated;
grant execute on function public.redeem_household_invite(uuid) to authenticated;
grant execute on function public.list_household_members() to authenticated;
grant execute on function public.remove_household_member(uuid) to authenticated;
