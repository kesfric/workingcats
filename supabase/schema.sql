-- workingcats database (Supabase / Postgres)
--
-- The website is static (GitHub Pages), so the browser talks to Supabase with the
-- public "publishable" key. That key can't read or write any table directly
-- (RLS is on and there are no policies). It can only call the functions below,
-- and every function that touches someone's data needs their personal token,
-- which we only ever send to their email.
--
-- The GitHub Action (scraper + emails) uses the secret key, which skips RLS.

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------

create table public.subscribers (
  id uuid primary key default gen_random_uuid(),
  token text not null unique default encode(extensions.gen_random_bytes(24), 'hex'),
  name text not null check (char_length(name) between 1 and 120),
  email text not null check (char_length(email) <= 254 and email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  phone text check (phone is null or char_length(phone) <= 40),
  schools text[] not null default '{}',
  major text check (major is null or char_length(major) <= 200),
  fws text not null check (fws in ('yes', 'no', 'unsure')),
  interests text[] not null default '{}',
  status text not null default 'pending' check (status in ('pending', 'confirmed', 'unsubscribed')),
  created_at timestamptz not null default now(),
  confirmed_at timestamptz,
  unsubscribed_at timestamptz,
  link_sent_at timestamptz,        -- last time we emailed them their personal link
  link_requested_at timestamptz    -- set when they sign up (again): the Action emails the link
);
create unique index subscribers_email_lower on public.subscribers (lower(email));

-- Jobs a student marked "I'll apply" or "Applied"
create table public.saved_jobs (
  subscriber_id uuid not null references public.subscribers (id) on delete cascade,
  job_id text not null check (char_length(job_id) <= 40),
  job_title text check (job_title is null or char_length(job_title) <= 300),
  department text check (department is null or char_length(department) <= 300),
  status text not null check (status in ('planned', 'applied')),
  plan_date date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  applied_at timestamptz,
  primary key (subscriber_id, job_id)
);

-- Which job alerts each person already got (so nobody gets the same job twice)
create table public.sent_alerts (
  subscriber_id uuid not null references public.subscribers (id) on delete cascade,
  job_id text not null,
  sent_at timestamptz not null default now(),
  primary key (subscriber_id, job_id)
);

alter table public.subscribers enable row level security;
alter table public.saved_jobs enable row level security;
alter table public.sent_alerts enable row level security;

revoke all on public.subscribers, public.saved_jobs, public.sent_alerts from anon, authenticated;
grant select, insert, update, delete on public.subscribers, public.saved_jobs, public.sent_alerts to service_role;

-- ---------------------------------------------------------------------------
-- Functions the website calls
-- ---------------------------------------------------------------------------

-- Sign up. Always answers 'ok' (so nobody can find out who is subscribed).
create function public.subscribe(
  p_name text, p_email text, p_phone text, p_schools text[],
  p_major text, p_fws text, p_interests text[]
) returns text
language plpgsql security definer set search_path = '' as $$
declare
  v_email text := lower(trim(p_email));
  v_existing public.subscribers;
begin
  if coalesce(cardinality(p_schools), 0) > 15 or coalesce(cardinality(p_interests), 0) > 25 then
    raise exception 'too many options';
  end if;
  if (select count(*) from public.subscribers where created_at > now() - interval '1 hour') >= 200 then
    raise exception 'too many signups right now, try again later';
  end if;

  select * into v_existing from public.subscribers where lower(email) = v_email;

  if not found then
    insert into public.subscribers (name, email, phone, schools, major, fws, interests, link_requested_at)
    values (trim(p_name), v_email, nullif(trim(p_phone), ''), coalesce(p_schools, '{}'),
            nullif(trim(p_major), ''), p_fws, coalesce(p_interests, '{}'), now());
  elsif v_existing.status = 'confirmed' then
    -- don't let anyone change a confirmed person's answers: just re-send their link
    update public.subscribers set link_requested_at = now() where id = v_existing.id;
  else
    -- not confirmed yet (or unsubscribed): take the new answers, send the link again
    update public.subscribers
       set name = trim(p_name), phone = nullif(trim(p_phone), ''), schools = coalesce(p_schools, '{}'),
           major = nullif(trim(p_major), ''), fws = p_fws, interests = coalesce(p_interests, '{}'),
           status = 'pending', link_requested_at = now()
     where id = v_existing.id;
  end if;
  return 'ok';
end $$;

-- Everything the "my jobs" page and the extension need. Opening the link from the
-- email for the first time is what confirms the subscription.
create function public.get_me(p_token text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v public.subscribers;
  v_first_visit boolean := false;
begin
  select * into v from public.subscribers where token = p_token;
  if not found then return null; end if;

  if v.status = 'pending' then
    update public.subscribers set status = 'confirmed', confirmed_at = now()
     where id = v.id returning * into v;
    v_first_visit := true;
  end if;

  return jsonb_build_object(
    'name', v.name, 'email', v.email, 'schools', v.schools, 'major', v.major,
    'fws', v.fws, 'interests', v.interests, 'status', v.status,
    'just_confirmed', v_first_visit,
    'saved', coalesce((
      select jsonb_agg(jsonb_build_object(
               'job_id', s.job_id, 'job_title', s.job_title, 'department', s.department,
               'status', s.status, 'plan_date', s.plan_date, 'created_at', s.created_at,
               'applied_at', s.applied_at) order by s.created_at desc)
        from public.saved_jobs s where s.subscriber_id = v.id), '[]'::jsonb)
  );
end $$;

-- Mark a job: 'planned' (I'll apply, optional date), 'applied', or 'none' (remove)
create function public.mark_job(
  p_token text, p_job_id text, p_status text,
  p_plan_date date default null, p_title text default null, p_department text default null
) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_id uuid;
begin
  select id into v_id from public.subscribers where token = p_token;
  if not found then return null; end if;
  if p_status not in ('planned', 'applied', 'none') then raise exception 'bad status'; end if;
  if (select count(*) from public.saved_jobs where subscriber_id = v_id) >= 300 then
    raise exception 'too many saved jobs';
  end if;

  if p_status = 'none' then
    delete from public.saved_jobs where subscriber_id = v_id and job_id = p_job_id;
  else
    insert into public.saved_jobs as s (subscriber_id, job_id, job_title, department, status, plan_date, applied_at)
    values (v_id, p_job_id, left(p_title, 300), left(p_department, 300), p_status, p_plan_date,
            case when p_status = 'applied' then now() end)
    on conflict (subscriber_id, job_id) do update
       set status = excluded.status,
           plan_date = excluded.plan_date,
           job_title = coalesce(excluded.job_title, s.job_title),
           department = coalesce(excluded.department, s.department),
           applied_at = case when excluded.status = 'applied' then coalesce(s.applied_at, now()) else null end,
           updated_at = now();
  end if;
  return public.get_me(p_token);
end $$;

-- Change what alerts you get, or turn them off/on
create function public.update_alerts(
  p_token text, p_fws text, p_interests text[], p_on boolean
) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  if p_fws not in ('yes', 'no', 'unsure') then raise exception 'bad fws'; end if;
  if coalesce(cardinality(p_interests), 0) > 25 then raise exception 'too many options'; end if;
  update public.subscribers
     set fws = p_fws,
         interests = coalesce(p_interests, '{}'),
         status = case when p_on then 'confirmed' else 'unsubscribed' end,
         unsubscribed_at = case when p_on then null else coalesce(unsubscribed_at, now()) end
   where token = p_token;
  if not found then return null; end if;
  return public.get_me(p_token);
end $$;

revoke all on function public.subscribe(text, text, text, text[], text, text, text[]) from public;
revoke all on function public.get_me(text) from public;
revoke all on function public.mark_job(text, text, text, date, text, text) from public;
revoke all on function public.update_alerts(text, text, text[], boolean) from public;
grant execute on function public.subscribe(text, text, text, text[], text, text, text[]) to anon, authenticated, service_role;
grant execute on function public.get_me(text) to anon, authenticated, service_role;
grant execute on function public.mark_job(text, text, text, date, text, text) to anon, authenticated, service_role;
grant execute on function public.update_alerts(text, text, text[], boolean) to anon, authenticated, service_role;
