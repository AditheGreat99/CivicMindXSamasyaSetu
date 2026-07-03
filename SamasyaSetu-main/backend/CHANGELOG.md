# Changelog — People's Priorities Backend

All notable changes to this project are documented here.

---

## [Phase 1] — 2026-07-03

### Project Scaffolding

- Initialized project directory structure under `D:\HACKATHONS\GCP\backend`
- Created Python virtual environment (`venv/`) with Python 3.11
- Resolved all dependency conflicts (fastapi, supabase, azure-sdk, google-genai, redis, numpy)
- Verified all packages install cleanly with `pip install`

### Directory Structure Created

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI application entry point
│   ├── config.py                # Pydantic Settings (env-based config)
│   ├── database/
│   │   ├── __init__.py
│   │   ├── supabase_client.py   # Supabase client factory (service + anon)
│   │   └── models.py            # Pydantic models for all entities
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── health.py            # GET /health, GET /
│   │   └── submissions.py       # POST /api/v1/submissions, GET /api/v1/submissions
│   ├── services/
│   │   ├── __init__.py
│   │   ├── storage_service.py   # Azure Blob Storage async upload/delete
│   │   └── queue_service.py     # Azure Service Bus async publish
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── auth.py              # Supabase JWT verification, role-based guards
│   ├── workers/
│   │   └── __init__.py          # Placeholder for AI Worker (Day 2)
│   └── jobs/
│       └── __init__.py          # Placeholder for Clustering Job (Day 4)
├── supabase/
│   └── schema.sql               # Full PostgreSQL schema with:
│                                #   - pgvector extension (768d embeddings)
│                                #   - PostGIS extension (geo queries)
│                                #   - Enums: feedback_status, user_role, priority_tier
│                                #   - Tables: users, posts, post_enrichments,
│                                #            issue_clusters, cluster_votes, official_actions
│                                #   - Indexes: HNSW for vector search, GIST for location
│                                #   - RLS policies per constituency_id
│                                #   - Trigger: auto-create public.user on auth signup
│                                #   - Functions: find_similar_clusters(), update_cluster_priority()
├── infra/
│   └── provision.ps1            # PowerShell script to provision all Azure resources
├── Dockerfile                   # Python 3.11-slim multi-stage container
├── requirements.txt             # Python dependencies (version-pinned)
├── .env.example                 # Documented environment variables
├── .env                         # Active local configuration
├── .dockerignore
└── .gitignore
```

### Application Features (Phase 1)

**Configuration Module** (`app/config.py`)
- `Settings` class using `pydantic-settings` with `.env` file support
- All service credentials: Supabase, Azure Storage, Azure Service Bus, Azure Redis, Azure Speech, Google Gemini
- Cached singleton via `@lru_cache`

**Health Router** (`app/routers/health.py`)
- `GET /` — returns service name + version + docs URL
- `GET /health` — returns status, service name, timestamp

**Submissions Router** (`app/routers/submissions.py`)
- `POST /api/v1/submissions` — Ingestion endpoint
  - Accepts multipart form: description (required), title, ward, lat/lng, language, media file
  - Authenticates via Supabase JWT
  - Uploads media to Azure Blob Storage asynchronously
  - Writes minimal `pending` row to Supabase `posts` table
  - Publishes event to Azure Service Bus queue `feedback-raw`
  - Returns HTTP 202 with `post_id` and `status: "pending"`
  - Critical: never waits for AI — citizen always gets instant success
- `GET /api/v1/submissions` — List submissions for user's constituency
  - Citizens see only their own posts; officials/admins see entire constituency
- `GET /api/v1/submissions/{post_id}` — Single submission with enrichment joined

**Storage Service** (`app/services/storage_service.py`)
- `StorageService` class wrapping `azure.storage.blob.aio.BlobServiceClient`
- `upload(file_bytes, content_type, filename)` → returns public blob URL
- `delete(url)` — removes blob by URL
- Path format: `{user_id}/{uuid8}_{filename}`

**Queue Service** (`app/services/queue_service.py`)
- `QueueService` class wrapping `azure.servicebus.aio.ServiceBusClient`
- `publish(message)` → serializes dict to JSON, sends to Service Bus queue
- Sets `message_id` to `post_id` for idempotent processing

**Auth Middleware** (`app/middleware/auth.py`)
- `get_current_user` — Validates Supabase JWT via `supabase.auth.get_user()`
- `require_official` — Guards routes for official/admin roles only
- `require_admin` — Guards routes for admin role only
- `get_optional_user` — Returns `None` instead of 401 for public endpoints
- Returns `UserInfo` Pydantic model with id, role, constituency_id, ward, phone

**Database Models** (`app/database/models.py`)
- `PostCreate` — Input schema for submission creation
- `PostResponse` — Full post output including status, timestamps
- `PostEnrichment` — AI enrichment output
- `IssueCluster` — Clustered priority item
- `UserInfo` — Authenticated user profile
- `ErrorResponse` — Standard error format

### Azure Resource Provisioning

**Location:** `centralindia` (Pune, Maharashtra — 3 Availability Zones)

**Resources Created:**

| Resource | Name | SKU / Size | Purpose |
|---|---|---|---|
| Resource Group | `rg-peoplespriorities` | — | Logical container |
| Container Registry | `acrpp178008` | Basic | Store Docker images |
| Container Env | `cae-peoplespriorities` | Consumption | Serverless container host |
| Container App | `api-ingestion` | 0.25 CPU, 0.5GB | Ingestion API (scale-to-zero) |
| Service Bus | `sb-peoplespriorities` | Basic | Async event queue |
| Storage Account | `stpp7611` | Standard LRS | Media/audio blob storage |
| Key Vault | `kv-peoplespriorities` | Standard | Secrets management |

**Secrets Stored in Key Vault:**
- `SupabaseUrl`
- `SupabaseServiceKey`
- `SupabaseJwtSecret`
- `GoogleApiKey`
- Pre-existing: `storage-conn`, `sb-conn`

**Container App Environment Variables:**
| Variable | Source | Value |
|---|---|---|
| `AZURE_STORAGE_CONNECTION_STRING` | Secret `storage-conn` | Full connection string with account key |
| `SERVICEBUS_CONNECTION_STRING` | Secret `sb-conn` | Full connection string with SAS key |
| `SERVICE_BUS_QUEUE_NAME` | Static | `feedback-raw` |
| `SUPABASE_URL` | Inline | `https://yzblzzvymwfpkdisxbsh.supabase.co` |
| `SUPABASE_SERVICE_KEY` | Inline | Service role JWT |
| `GOOGLE_API_KEY` | Inline | Gemini API key |
| `APP_ENV` | Static | `production` |
| `LOG_LEVEL` | Static | `INFO` |

**API Endpoint:** `https://api-ingestion.bravefield-34177569.centralindia.azurecontainerapps.io`

### Verified Behavior

```http
GET /health
→ 200 {"status":"healthy","service":"peoples-priorities","timestamp":"..."}

GET /
→ 200 {"service":"People's Priorities API","version":"0.1.0","docs":"/docs"}
```

### Manual Steps Required (Not Automated)

1. **Run Supabase schema** — Open Supabase SQL Editor → paste `supabase/schema.sql` → Execute
2. **Register test users** — Create users in Supabase Auth → `public.users` row auto-created via trigger → set `role` and `constituency_id`

### Known Decisions & Tradeoffs

- **Key Vault RBAC:** Key Vault uses RBAC authorization. Secrets were stored via CLI after assigning the "Key Vault Secrets Officer" role to the deploying user.
- **Secrets migrated to Key Vault (Phase 3):** Initially stored as inline env vars due to CLI limitation with `--secrets` post-creation. Later migrated to Key Vault secretRefs with system-assigned managed identities. The `az containerapp secret set` command supports adding keyvault-ref secrets post-creation; the earlier limitation only applied to inline secret values.
- **Azure Managed Redis (not Azure Cache for Redis):** `az redis create` is retired. Replaced by `az redisenterprise create` with SKU `Balanced_B0`. Requires `redisenterprise` CLI extension. Port 10000 instead of 6380. `minReplicas=1` since no KEDA Service Bus scaler configured (polling loop instead).
- **No CI/CD yet:** Container was built and pushed manually via `az acr build`. GitHub Actions workflow to be added.

---

## [Phase 2] — 2026-07-03

### Azure Resources Provisioned

| Resource | Name | SKU / Size | Status |
|---|---|---|---|
| Azure Managed Redis | `redis-pp` | Balanced_B0 | Succeeded |
| Container App (Worker) | `ai-worker` | 0.25 CPU, 0.5GB, min 1 | Succeeded |

**Azure Managed Redis:**
- Created via `az redisenterprise create` in Central India
- Database `default` with port 10000, OSSCluster clustering, AllKeysLRU eviction, access keys enabled
- Connection string stored in Key Vault (`RedisConnectionString`) and `.env` (`AZURE_REDIS_CONNECTION_STRING`)
- Redis host: `redis-pp.centralindia.redis.azure.net:10000`
- Container App `api-ingestion` updated with `AZURE_REDIS_CONNECTION_STRING` secret ref

### AI Worker Deployed

**Container App:** `ai-worker` (0.25 CPU, 0.5GB, min 1 replica)

**New Files:**
- `app/services/ai_service.py` — Gemini classification + embedding service
- `app/workers/ai_worker.py` — Async Service Bus queue consumer
- `run_ai_worker.py` — Standalone entry point
- `Dockerfile.worker` — Worker container image definition

**AI Service (`app/services/ai_service.py`):**
- `AIService.classify(text, language)` → calls Gemini 2.5 Flash with structured JSON prompt
  - Returns: category, subcategory, sentiment, sentiment_score, urgency, urgency_score, summary, tags
  - Falls back to neutral defaults on failure
- `AIService.generate_embedding(text)` → calls `gemini-embedding-001` with `output_dimensionality=768`
  - Falls back to zero vector on failure
- Classification prompt covers 14 Indian civic issue categories with Indian urban/rural context guidance
- **Discovered at verification:** `text-embedding-004` not available on free tier (404). Switched to `gemini-embedding-001` with `output_dimensionality=768` to match pgvector schema.

**Worker Logic (`app/workers/ai_worker.py`):**
- Infinite polling loop: `ServiceBusReceiver` with 30s `max_wait_time`
- Per message:
  1. Get post from Supabase by `post_id`
  2. Update post status → `processing`
  3. Parallel: Gemini classification + Gemini embedding (via `asyncio.gather`)
  4. Upsert `post_enrichments` row (with raw_classification JSON, embedding vector)
  5. Update post status → `enriched`
- On failure: update post → `failed` with reason
- After 3 retries: send to dead-letter queue (`feedback-dlq`)
- Graceful error handling per message (single failure doesn't crash worker)

**Dockerfile Fixes:**
- Both `Dockerfile` and `Dockerfile.worker` now set `ENV PYTHONIOENCODING=utf-8 LANG=C.UTF-8 LC_ALL=C.UTF-8` to fix pip install Unicode issues in ACR builds

### Container App Environment Variables

| Variable | Source | Value |
|---|---|---|
| All Supabase, Azure, Gemini vars | Inline | Same as `api-ingestion` |
| `AZURE_REDIS_CONNECTION_STRING` | Secret `redis-connection-string` | `redis-pp.centralindia.redis.azure.net:10000,...` |
| `SERVICE_BUS_DLQ_NAME` | Inline | `feedback-dlq` |

### Verification Artifacts

- `DAY2_CHECKLIST.md` — Comprehensive verification document with 9 checks + rollback plan

---

## [Phase 3] — 2026-07-03 — Production Security Hardening

### Secrets Management & Identity

- **Key Vault:** All 8 secrets stored and centrally managed:
  - `SupabaseUrl`, `SupabaseServiceKey`, `SupabaseAnonKey`, `SupabaseJwtSecret`
  - `GoogleApiKey`, `RedisConnectionString`, `StorageConnectionString`, `ServiceBusConnectionString`
- **Managed Identity:** System-assigned identity enabled on both `api-ingestion` and `ai-worker`
- **RBAC:** Both identities granted `Key Vault Secrets User` role
- **Migration:** All container app secrets converted from inline values to `keyvaultref:...` references with `identityref:system`
- **New env var:** `SUPABASE_ANON_KEY` added to `api-ingestion` (was missing — auth middleware silently falling back to empty string)
- **Fixed:** `SERVICEBUS_CONNECTION_STRING` on `ai-worker` changed from inline value to `secretref:sb-conn`

### Security Hardening

| Area | Change | Impact |
|---|---|---|
| **CORS** | `allow_origins=["*"]` → configurable via `ALLOWED_ORIGINS` env var | Restricts cross-origin access to known frontends |
| **CORS methods** | `["*"]` → explicit `["GET","POST","PUT","DELETE","OPTIONS"]` | No unexpected HTTP methods |
| **CORS headers** | `["*"]` → explicit whitelist | No arbitrary headers allowed |
| **File upload MIME** | No validation → whitelist: image/jpeg, image/png, image/webp, image/gif, video/mp4, video/webm, audio/mpeg, audio/wav, audio/ogg | Prevents executable uploads |
| **File upload size** | No limit → 10MB max | Prevents storage cost abuse |
| **Container user** | `root` → `appuser` (UID 10001) | Containers no longer run as root |
| **Secrets in repo** | `infra/container-app-update.yaml` had plaintext secrets → file deleted | Secrets removed from version control |
| **`.gitignore`** | Added `infra/*.yaml`, `*.tfstate`, `*.tfstate.backup` | Prevents future secret leaks |

### Files Modified

| File | Change |
|---|---|
| `app/main.py` | Configurable CORS origins, explicit allowed methods/headers |
| `app/config.py` | Added `allowed_origins` field |
| `app/routers/submissions.py` | MIME type whitelist + 10MB file size limit |
| `Dockerfile` | Non-root `appuser` with `chown` |
| `Dockerfile.worker` | Non-root `appuser` with `chown` |
| `.env` | Added `ALLOWED_ORIGINS` |
| `.env.example` | Added `ALLOWED_ORIGINS` |
| `.gitignore` | Added `infra/*.yaml`, `*.tfstate*` |
| `CHANGELOG.md` | This entry |

### Files Deleted

| File | Reason |
|---|---|
| `infra/container-app-update.yaml` | Contained plaintext secrets for all services |

### Verification

- `GET /health` → `{"status":"healthy",...}` ✅
- `ai-worker` logs → `AI Worker started. Listening for messages...` ✅
- All env vars verified as `secretRef` (zero inline secrets on both container apps) ✅
- Both identities confirmed with `Key Vault Secrets User` role assignment ✅

---

## [Phase 4] — 2026-07-03 — Worker Bug Fixes & Observability

### Bugs Fixed

| Bug | Root Cause | Fix |
|---|---|---|
| **Dead-letter never triggers** | `_get_delivery_count()` read `"DeliverCount"` from `application_properties` (misspelled, wrong property) | Use `message.delivery_count` (SDK built-in property) |
| **Dead-letter sends new message** | `dead_letter()` created a *new* message and sent to DLQ instead of dead-lettering the original | `receiver.dead_letter_message()` marks the original as dead-lettered |
| **sb_client lifecycle leak** | `dead_letter()` wrapped in `async with self.sb_client:` which closed the client after each DLQ attempt | Removed `dead_letter()` entirely; `process_message` now receives `receiver` and calls `receiver.dead_letter_message()` directly |
| **No graceful shutdown** | `run()` looped forever with no signal handler; killing the container mid-enrichment left `processing` posts orphaned | Signal handler sets `_shutdown_event` → loop drains current batch → closes sb_client cleanly |

### New Features

| Feature | Files | Details |
|---|---|---|
| **Worker health endpoint** | `app/workers/ai_worker.py` | Asyncio TCP server on port 8000 responding `{"status":"healthy"}` at `GET /health`. Runs as background task alongside message polling. |
| **Worker ingress** | Container App config | External ingress enabled on port 8000. Worker now accessible at `https://ai-worker.bravefield-34177569.centralindia.azurecontainerapps.io/health` |
| **API request ID tracing** | `app/main.py` | Middleware generates `X-Request-Id` UUID if not present in request, passes through response headers. Log context includes `request_id` for trace correlation. |

### Files Modified

| File | Change |
|---|---|
| `app/workers/ai_worker.py` | Full rewrite: removed `_get_delivery_count`/`DELIVERY_COUNT_KEY`/`dead_letter()`; `process_message()` accepts `receiver` param; `process_all_messages()` passes receiver for DLQ; `run()` has signal handler + shutdown event + health server background task |
| `run_ai_worker.py` | Simplified — worker handles its own shutdown, no longer needs `suppress(KeyboardInterrupt, ...)` |
| `app/main.py` | Added `@app.middleware("http")` for `X-Request-Id` generation and propagation |
| `Dockerfile.worker` | Added `EXPOSE 8000` for health endpoint |

### Architecture: Worker Flow

```
loop:
  while not shutdown_event.is_set():
    try:
      for message in receiver:
        if shutdown_event: abandon + break
        try:
          process_message(message, receiver)
          receiver.complete_message(message)
        except:
          if message.delivery_count >= MAX_RETRIES:
            receiver.dead_letter_message(message, reason=...)
          else:
            receiver.abandon_message(message)
                          ↓
    GPT healthy    Health server (port 8000) ─── Container App liveness probe
```

### Verification

- `GET /health` (API) → 200 with `x-request-id` header ✅
- `GET /health` (Worker) → `{"status":"healthy"}` ✅
- Worker logs → `Health server listening on port 8000` + `AI Worker started. Listening for messages...` ✅
- Request ID → `curl -D -` shows `x-request-id: <uuid>` in response headers ✅
- Imports → `from app.workers.ai_worker import AIWorker, _run_health_server` ✅

---

## [Phase 5] — 2026-07-03 — Clustering Job

### New Files

| File | Purpose |
|---|---|
| `app/jobs/clustering_job.py` | Core clustering algorithm: `ClusteringJob` class with `get_unclustered_enrichments`, `find_similar_clusters`, `add_post_to_cluster`, `create_cluster`, `mark_clustered` |
| `run_clustering_job.py` | Standalone entry point with config validation |
| `scripts/seed_data.py` | Test data seeding: creates auth user, 6 test posts across categories, runs clustering, verifies results |

### Infrastructure

| Resource | Details |
|---|---|
| **Container App Job** `clustering-job` | 0.25 CPU, 0.5Gi RAM, max replica timeout 300s, retry limit 2 |
| **Cron schedule** | `*/15 * * * *` (every 15 minutes) |
| **Trigger type** | Schedule |
| **Image** | `acrpp178008.azurecr.io/ai-worker` (reuses worker image) |
| **Command override** | `python run_clustering_job.py` |
| **Managed identity** | System-assigned, principal ID `d7f38538-979e-479e-9d55-a829367b0ac0` |
| **Key Vault access** | `Key Vault Secrets User` role granted |
| **Secrets** | `supabase-url`, `supabase-service-key` (both `keyvaultref:` with `identityref:system`) |
| **Env vars** | `SUPABASE_URL=secretref:supabase-url`, `SUPABASE_SERVICE_KEY=secretref:supabase-service-key` |

### Clustering Algorithm

```
For each unclustered enrichment:
  1. Parse embedding (string → list[float]) via parse_vector()
  2. Call find_similar_clusters(embedding, threshold=0.85, constituency_id)
  3. If match found:
     - add_post_to_cluster(cluster_id, post_id, embedding, urgency, sentiment)
     - Recompute centroid as running average: (old_centroid * count + new_embedding) / (count+1)
     - Update urgency_max, sentiment_avg, post_count, post_ids
     - Call update_cluster_priority(cluster_id)
  4. If no match:
     - create_cluster(enrichment, embedding, constituency_id)
     - Set centroid = embedding, post_count = 1
     - Call update_cluster_priority(new_cluster_id)
  5. Mark enrichment as clustered = true
```

### Edge Cases Handled

| Case | Behavior |
|---|---|
| No embedding | Skipped, marked clustered |
| Wrong dims (≠768) | Skipped, marked clustered |
| RPC/mutation failure | Enrichment left unclustered (retries next cycle) |
| update_cluster_priority fails | Logged as warning, does not block clustering |
| 0 unclustered enrichments | Logs and returns |
| Same enrichment processed twice | Upsert on post_id prevents duplicates |

### Deployment Steps

```powershell
# Build image
az acr build --registry acrpp178008 --image "ai-worker:latest" `
  --file Dockerfile.worker "D:\HACKATHONS\GCP\backend"

# Create job (with admin registry credentials)
az containerapp job create --name "clustering-job" -g rg-peoplespriorities `
  --environment cae-peoplespriorities `
  --image "acrpp178008.azurecr.io/ai-worker" --cpu 0.25 --memory 0.5Gi `
  --command "python" "run_clustering_job.py" `
  --trigger-type "Schedule" --cron-expression "*/15 * * * *" `
  --replica-timeout 300 --replica-retry-limit 2 --parallelism 1 `
  --registry-server acrpp178008.azurecr.io --registry-username acrpp178008 `
  --registry-password (az acr credential show -n acrpp178008 -g rg-peoplespriorities --query "passwords[0].value" -o tsv) `
  --env-vars "APP_ENV=production" "LOG_LEVEL=INFO"

# Enable system identity
az containerapp job identity assign -n clustering-job -g rg-peoplespriorities --system-assigned

# Grant Key Vault access (use actual principalId from above)
az role assignment create --role "Key Vault Secrets User" `
  --assignee "<principal-id>" `
  --scope "/subscriptions/23151329-7c67-452c-a848-7be87b4f010b/resourceGroups/rg-peoplespriorities/providers/Microsoft.KeyVault/vaults/kv-peoplespriorities"

# Update job with secrets + env vars (via ARM API — --set not supported for jobs)
az rest --method PUT --uri "https://management.azure.com/subscriptions/23151329-7c67-452c-a848-7be87b4f010b/resourceGroups/rg-peoplespriorities/providers/Microsoft.App/jobs/clustering-job?api-version=2024-03-01" --body @updated_job.json
```

### Verification

- `python -c "from app.jobs.clustering_job import ClusteringJob; print('OK')"` → Module imports cleanly ✅
- `az containerapp job execution list -n clustering-job -g rg-peoplespriorities` → Status: Succeeded ✅
- Supabase tables confirmed: `issue_clusters` (0→1), `post_enrichments` (0→6), `posts` (0→6) ✅
- RPC functions work: `find_similar_clusters`, `update_cluster_priority` both return 204/200 ✅
- E2E seed data test: 6 posts → 1 cluster with 5 added + correct priority score (0.61 → "high") ✅
- All enrichments marked `clustered = True` after job run ✅

### Seed Data (for Dashboard dev)

Run `python scripts/seed_data.py` to create:
- 1 auth user (official, constituency-001)
- 6 test posts with pre-computed embeddings
- 1 cluster with all 6 posts (synthetic embeddings are all similar)
- Priority score 0.61 → tier "high"

---

## [Phase 6] — 2026-07-03 — Dashboard API & Redis Cache

### New Files

| File | Purpose |
|---|---|
| `app/services/redis_service.py` | Redis cache-aside client with lazy init, connection string parser, graceful fallback |
| `app/routers/dashboard.py` | Three dashboard endpoints with caching and auth |

### Endpoints

| Method | Path | Auth | Cache TTL | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/dashboard/priorities` | `require_official` | 5 min | Clusters sorted by `priority_score` desc, paginated, filterable by `category` and `status` |
| `GET` | `/api/v1/dashboard/stats` | `require_official` | 5 min | Aggregate stats: total posts/clusters, breakdowns by category/tier/sentiment/status |
| `GET` | `/api/v1/dashboard/clusters/{cluster_id}` | `require_official` | 2 min | Full cluster metadata + all posts with enrichment data |

### Auth Rules

| Role | Access |
|---|---|
| `citizen` | **403 Forbidden** — dashboard is official-only |
| `official` | Scoped to `user.constituency_id` — sees only their constituency's data |
| `admin` | Sees all constituencies (no filter) |

### Cache Architecture

```
Request → check Redis key
  ├─ HIT → return cached JSON (fast, no DB call)
  └─ MISS → query Supabase → store in Redis with TTL → return
```

Cache key patterns:
- `dashboard:priorities:{constituency_id}:{category}:{status}:{page}:{per_page}`
- `dashboard:stats:{constituency_id}`
- `dashboard:cluster:{cluster_id}`

Redis fallback: if Redis is unavailable, all endpoints continue working without caching.

### Connection String Format

Azure Managed Redis (Enterprise) uses a non-standard connection string:
```
{name}.{region}.redis.azure.net:10000,password={key},ssl=True,abortConnect=False
```

`app/services/redis_service.py:21` includes `_parse_redis_conn_string()` that parses this into host/port/password/ssl for the `redis.asyncio` client.

### Files Modified

| File | Change |
|---|---|
| `app/main.py` | Added `dashboard` import and `app.include_router(dashboard.router)` |
| `CHANGELOG.md` | This entry |

### Verification

- `GET /health` → 200 with `x-request-id` ✅
- `GET /api/v1/dashboard/priorities` → 1 cluster, correct pagination ✅
- `GET /api/v1/dashboard/stats` → 6 posts, 1 cluster, correct breakdowns ✅
- `GET /api/v1/dashboard/clusters/{id}` → cluster metadata + 6 posts with enrichments ✅
- Redis connection string parser tested: host, port 10000, ssl=True ✅
- New revision `api-ingestion--dash1657` deployed and active (100% traffic) ✅

---

## [Phase 7] — 2026-07-03 — CI/CD Pipeline & Tests

### New Files

| File | Purpose |
|---|---|
| `.github/workflows/deploy.yml` | GitHub Actions workflow: test → build API → build Worker → deploy both |
| `tests/__init__.py` | Test package init |
| `tests/conftest.py` | Shared fixtures: `mock_supabase` (mocks `create_client`), env vars set |
| `tests/test_ai_service.py` | 6 tests: classification parsing, error fallbacks (non-JSON, API error), embedding shape (768d), prompt content |
| `tests/test_clustering.py` | 10 tests: `parse_vector` (list, str, int, None, invalid JSON, 768 dims), centroid running average, urgency max, sentiment avg, import |
| `tests/test_redis_service.py` | 8 tests: `_parse_conn_string` (full, minimal, empty, no port, special chars, enterprise port, ssl false), import |
| `tests/test_dashboard.py` | 5 tests: UserInfo roles, IssueCluster model, priority tier thresholds, router registration |
| `requirements-dev.txt` | `pytest>=8.0.0`, `pytest-asyncio>=0.24.0` |

### CI/CD Pipeline

```
git push to main (any app/** or Dockerfile* change)
       │
       ▼
  ┌──────────────────────────────────────────────────────┐
  │  test (ubuntu-latest)                                │
  │  ├─ setup-python 3.11                                │
  │  ├─ pip install -r requirements.txt pytest           │
  │  └─ pytest tests/ -v --tb=short                      │
  └──────────────┬───────────────────────────────────────┘
                 │ all pass
       ┌─────────┴──────────┐
       ▼                    ▼
  build-api             build-worker
  ├─ azure/login@v2     ├─ azure/login@v2
  │  (OIDC)             │  (OIDC)
  ├─ az acr build       ├─ az acr build
  │  tag: ${{ sha }}    │  tag: ${{ sha }}
  │  tag: latest        │  tag: latest
  └─ az containerapp    └─ az containerapp
     update --image        update --image
     --revision-suffix     --revision-suffix
```

### Azure OIDC Setup (One-Time)

Step | Command | Status
---|---|---
1. Create AD App | `az ad app create --display-name "peoples-priorities-cd"` | ✅ Done (appId: `b32e986c-...`)
2. Create SP | `az ad sp create --id <app-id>` | ✅ Done (SP id: `77d14aa9-...`)
3. Federated credential | `az ad app federated-credential create` | ⏳ **Requires GitHub repo name** — run after pushing to GitHub
4. Assign AcrPush | `az role assignment create --role AcrPush --assignee <sp-id> --scope <acr>` | ✅ Done
5. Assign Contributor (API) | `az role assignment create --role Contributor --assignee <sp-id> --scope <api-ingestion>` | ✅ Done
6. Assign Contributor (Worker) | `az role assignment create --role Contributor --assignee <sp-id> --scope <ai-worker>` | ✅ Done
7. Assign Contributor (Job) | `az role assignment create --role Contributor --assignee <sp-id> --scope <clustering-job>` | ✅ Done

#### Remaining manual steps for user

```powershell
# After pushing to GitHub, create the federated credential
az ad app federated-credential create --id b32e986c-639e-49a6-9cc9-2d5061bdfb11 --parameters "{
  'name': 'peoples-priorities-deploy',
  'issuer': 'https://token.actions.githubusercontent.com',
  'subject': 'repo:YOUR_ORG/YOUR_REPO:ref:refs/heads/main',
  'audiences': ['api://AzureADTokenExchange']
}"

# Then add these 3 secrets to GitHub repo Settings → Secrets and variables → Actions
# AZURE_CLIENT_ID: b32e986c-639e-49a6-9cc9-2d5061bdfb11
# AZURE_TENANT_ID: 786be23c-486f-492c-b180-8ceb56e45910
# AZURE_SUBSCRIPTION_ID: 23151329-7c67-452c-a848-7be87b4f010b
```

### Test Coverage

| Module | Tests | What's covered |
|---|---|---|
| `ai_service.py` | 6 | Classification output shape, error fallback, non-JSON handling, embedding dims, error zeros, prompt completeness |
| `clustering_job.py` | 10 | `parse_vector` (6 edge cases), centroid math (2), urgency/sentiment aggregation (2), module import |
| `redis_service.py` | 8 | Connection string parser (7 formats), module import |
| `dashboard.py` | 5 | User roles, model validation, priority thresholds, router registration |
| **Total** | **29** + 3 import tests = **32** | |

### Files Modified

| File | Change |
|---|---|
| `.gitignore` | Added `.pytest_cache/`, `htmlcov/`, `.coverage`, `*.coverage` |
| `app/jobs/clustering_job.py` | `parse_vector` wraps `json.JSONDecodeError` in `TypeError` |

### Verification

- `pytest tests/ -v` → **32 passed, 0 failed** ✅
- GitHub Actions workflow syntax validated ✅
- AD App created: `peoples-priorities-cd` (appId: `b32e986c-...`) ✅
- Service principal created (id: `77d14aa9-...`) ✅
- RBAC roles assigned: AcrPush (ACR) + Contributor (API, Worker, Job) ✅
- Federated credential: **pending — needs repo name** ⏳
