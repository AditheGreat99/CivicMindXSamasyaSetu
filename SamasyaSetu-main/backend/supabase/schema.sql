-- Enable required extensions
create extension if not exists vector with schema extensions;
create extension if not exists postgis with schema extensions;

-- ============================================
-- ENUMS
-- ============================================
create type feedback_status as enum ('pending', 'processing', 'enriched', 'clustered', 'failed');
create type user_role as enum ('citizen', 'official', 'admin');
create type priority_tier as enum ('critical', 'high', 'medium', 'low');

-- ============================================
-- TABLES
-- ============================================

-- Users (mirrored from Supabase Auth)
create table public.users (
    id uuid primary key references auth.users(id) on delete cascade,
    role user_role not null default 'citizen',
    constituency_id text,
    ward text,
    phone text,
    display_name text,
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- Citizen submissions (ingestion layer, written synchronously)
create table public.posts (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users(id),
    constituency_id text not null,
    ward text,
    title text,
    description text not null,
    language text default 'en',
    media_urls jsonb default '[]'::jsonb,
    latitude float8,
    longitude float8,
    location geometry(Point, 4326),
    status feedback_status default 'pending',
    failure_reason text,
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- Enriched data (written asynchronously by AI Worker)
create table public.post_enrichments (
    id uuid primary key default gen_random_uuid(),
    post_id uuid not null references public.posts(id) on delete cascade unique,
    category text,
    subcategory text,
    sentiment text,
    sentiment_score float4,
    urgency text,
    urgency_score float4,
    transcription text,
    translated_text text,
    embedding extensions.vector(768),
    raw_classification jsonb,
    clustered boolean default false,
    created_at timestamptz default now()
);

-- Issue clusters (written by Clustering Job)
create table public.issue_clusters (
    id uuid primary key default gen_random_uuid(),
    constituency_id text not null,
    title text,
    category text,
    ward text,
    centroid extensions.vector(768),
    post_ids uuid[] default '{}'::uuid[],
    post_count int default 1,
    urgency_max float4 default 0,
    sentiment_avg float4 default 0,
    priority_score float4 default 0.0,
    priority_tier priority_tier default 'low',
    status text default 'active',
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- Votes on clusters (citizens can upvote priorities)
create table public.cluster_votes (
    id uuid primary key default gen_random_uuid(),
    cluster_id uuid not null references public.issue_clusters(id) on delete cascade,
    user_id uuid not null references public.users(id),
    vote smallint not null check (vote in (1, -1)),
    created_at timestamptz default now(),
    unique (cluster_id, user_id)
);

-- Audit log for official actions
create table public.official_actions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.users(id),
    action text not null,
    target_type text,
    target_id uuid,
    details jsonb,
    created_at timestamptz default now()
);

-- ============================================
-- INDEXES
-- ============================================
create index posts_constituency_status_idx on public.posts(constituency_id, status);
create index posts_user_id_idx on public.posts(user_id);
create index posts_created_at_idx on public.posts(created_at desc);
create index posts_location_idx on public.posts using gist(location);
create index clusters_constituency_score_idx on public.issue_clusters(constituency_id, priority_score desc);
create index clusters_category_idx on public.issue_clusters(category);
create index enrichments_post_id_idx on public.post_enrichments(post_id);
create index enrichments_unclustered_idx on public.post_enrichments(clustered) where clustered = false;

-- pgvector index (HNSW for faster similarity search)
create index idx_clusters_centroid on public.issue_clusters using hnsw (centroid extensions.vector_cosine_ops) with (m = 16, ef_construction = 64);
create index idx_enrichments_embedding on public.post_enrichments using hnsw (embedding extensions.vector_cosine_ops) with (m = 16, ef_construction = 64);

-- ============================================
-- HELPER FUNCTIONS
-- ============================================

-- Find similar clusters by cosine similarity
create or replace function find_similar_clusters(
    target_embedding extensions.vector(768),
    threshold float8 default 0.85,
    p_constituency_id text default null
)
returns table (
    id uuid,
    similarity float8,
    constituency_id text,
    category text,
    post_count int
)
language plpgsql
as $$
begin
    return query
    select
        ic.id,
        1 - (ic.centroid <=> target_embedding) as similarity,
        ic.constituency_id,
        ic.category,
        ic.post_count
    from public.issue_clusters ic
    where ic.status = 'active'
      and ic.centroid is not null
      and (p_constituency_id is null or ic.constituency_id = p_constituency_id)
      and 1 - (ic.centroid <=> target_embedding) > threshold
    order by similarity desc
    limit 5;
end;
$$;

-- Update cluster priority score
create or replace function update_cluster_priority(cluster_id uuid)
returns void
language plpgsql
as $$
declare
    rec record;
    freq_weight float8 := 0.4;
    urgency_weight float8 := 0.35;
    recency_weight float8 := 0.25;
    max_posts int := 100;
begin
    select
        ic.post_count,
        ic.urgency_max,
        max(p.created_at) as latest_post
    into rec
    from public.issue_clusters ic
    left join public.posts p on p.id = any(ic.post_ids)
    where ic.id = cluster_id
    group by ic.post_count, ic.urgency_max;

    if rec.post_count is null then
        return;
    end if;

    declare
        freq_score float8 := least(rec.post_count::float8 / max_posts, 1.0);
        recency_score float8 := extract(epoch from now() - rec.latest_post) / 86400.0;
        recency_score_norm float8 := greatest(1.0 - (recency_score / 30.0), 0.0);
        raw_score float8;
    begin
        raw_score := (freq_weight * freq_score)
                   + (urgency_weight * rec.urgency_max)
                   + (recency_weight * recency_score_norm);

        update public.issue_clusters
        set
            priority_score = raw_score,
            priority_tier = case
                when raw_score >= 0.7 then 'critical'::priority_tier
                when raw_score >= 0.5 then 'high'::priority_tier
                when raw_score >= 0.3 then 'medium'::priority_tier
                else 'low'::priority_tier
            end,
            updated_at = now()
        where id = cluster_id;
    end;
end;
$$;

-- ============================================
-- ROW LEVEL SECURITY
-- ============================================
alter table public.users enable row level security;
alter table public.posts enable row level security;
alter table public.post_enrichments enable row level security;
alter table public.issue_clusters enable row level security;
alter table public.cluster_votes enable row level security;
alter table public.official_actions enable row level security;

-- Users: can read own profile, admins read all
create policy "users_self" on public.users
    for select using (id = auth.uid());
create policy "users_admin_all" on public.users
    for all using (
        exists (select 1 from public.users where id = auth.uid() and role = 'admin')
    );

-- Posts: citizens see own, officials see constituency
create policy "posts_citizen_own" on public.posts
    for select using (
        auth.uid() = user_id
        and exists (select 1 from public.users where id = auth.uid() and role = 'citizen')
    );
create policy "posts_citizen_insert" on public.posts
    for insert with check (auth.uid() = user_id);
create policy "posts_official_constituency" on public.posts
    for select using (
        exists (
            select 1 from public.users
            where id = auth.uid()
            and role in ('official', 'admin')
            and constituency_id = posts.constituency_id
        )
    );

-- Enrichments: officials see their constituency
create policy "enrichments_official" on public.post_enrichments
    for select using (
        exists (
            select 1 from public.users u
            join public.posts p on p.id = post_enrichments.post_id
            where u.id = auth.uid()
            and u.role in ('official', 'admin')
            and u.constituency_id = p.constituency_id
        )
    );

-- Clusters: officials see their constituency
create policy "clusters_official" on public.issue_clusters
    for select using (
        exists (
            select 1 from public.users
            where id = auth.uid()
            and role in ('official', 'admin')
            and constituency_id = issue_clusters.constituency_id
        )
    );

-- Cluster votes: citizens vote, officials see all
create policy "votes_citizen" on public.cluster_votes
    for insert with check (
        auth.uid() = user_id
        and exists (select 1 from public.users where id = auth.uid() and role = 'citizen')
    );
create policy "votes_select" on public.cluster_votes
    for select using (true);

-- ============================================
-- TRIGGER: auto-create public.users row on auth signup
-- ============================================
create or replace function handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
    insert into public.users (id, role, constituency_id, phone, display_name)
    values (
        new.id,
        coalesce(new.raw_user_meta_data->>'role', 'citizen')::user_role,
        new.raw_user_meta_data->>'constituency_id',
        new.phone,
        coalesce(new.raw_user_meta_data->>'display_name', new.email)
    );
    return new;
end;
$$;

create or replace trigger on_auth_user_created
    after insert on auth.users
    for each row
    execute function handle_new_user();
