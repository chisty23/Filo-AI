-- Filo-only persistence schema.
-- Applied to the dedicated FILO AI Project Supabase project.

create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  title text not null default 'New chat' check (char_length(title) between 1 and 160),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, owner_id)
);

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null,
  owner_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null check (char_length(content) between 1 and 16000),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  foreign key (conversation_id, owner_id)
    references public.conversations(id, owner_id) on delete cascade
);

create index if not exists messages_conversation_created_idx
  on public.messages (conversation_id, created_at, id);

create table if not exists public.file_assets (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete set null,
  storage_path text not null unique,
  filename text not null check (char_length(filename) between 1 and 255),
  content_type text not null,
  size_bytes bigint not null check (size_bytes > 0 and size_bytes <= 20971520),
  sha256 text not null check (sha256 ~ '^[a-f0-9]{64}$'),
  kind text not null default 'upload' check (kind in ('upload', 'generated')),
  created_at timestamptz not null default now(),
  expires_at timestamptz
);

create index if not exists file_assets_owner_created_idx
  on public.file_assets (owner_id, created_at desc);
create index if not exists file_assets_expiry_idx
  on public.file_assets (expires_at) where expires_at is not null;

alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.file_assets enable row level security;

drop policy if exists "Owners manage conversations" on public.conversations;
create policy "Owners manage conversations"
  on public.conversations for all to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists "Owners manage messages" on public.messages;
create policy "Owners manage messages"
  on public.messages for all to authenticated
  using ((select auth.uid()) = owner_id)
  with check (
    (select auth.uid()) = owner_id
    and exists (
      select 1 from public.conversations c
      where c.id = conversation_id and c.owner_id = (select auth.uid())
    )
  );

drop policy if exists "Owners manage file metadata" on public.file_assets;
create policy "Owners manage file metadata"
  on public.file_assets for all to authenticated
  using ((select auth.uid()) = owner_id)
  with check (
    (select auth.uid()) = owner_id
    and (
      conversation_id is null
      or exists (
        select 1 from public.conversations c
        where c.id = conversation_id and c.owner_id = (select auth.uid())
      )
    )
  );

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'filo-private',
  'filo-private',
  false,
  20971520,
  array['text/plain','text/markdown','text/csv','application/json',
        'application/pdf','image/png','image/jpeg','image/gif','image/webp']
)
on conflict (id) do update
set public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "Users upload their own Filo files" on storage.objects;
create policy "Users upload their own Filo files"
  on storage.objects for insert to authenticated
  with check (
    bucket_id = 'filo-private'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "Users read their own Filo files" on storage.objects;
create policy "Users read their own Filo files"
  on storage.objects for select to authenticated
  using (
    bucket_id = 'filo-private'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "Users update their own Filo files" on storage.objects;
create policy "Users update their own Filo files"
  on storage.objects for update to authenticated
  using (
    bucket_id = 'filo-private'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  )
  with check (
    bucket_id = 'filo-private'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "Users delete their own Filo files" on storage.objects;
create policy "Users delete their own Filo files"
  on storage.objects for delete to authenticated
  using (
    bucket_id = 'filo-private'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
