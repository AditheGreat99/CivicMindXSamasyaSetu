# Day 2 — Code Changes & Verification Checklist

## Overview

Day 2 delivered:
- **Azure Managed Redis** (replaces retired Azure Cache for Redis)
- **AI Worker** — async container that picks up Service Bus messages, calls Gemini for classification + embedding, writes enrichment to Supabase

---

## Part A: Code Changes

### A.1 Files Created (4)

| File | Purpose |
|---|---|
| `app/services/ai_service.py` | Gemini 2.5 Flash classification + gemini-embedding-001 (768d) wrapper |
| `app/workers/ai_worker.py` | Service Bus queue consumer, enrichment writer, DLQ handler |
| `run_ai_worker.py` | Standalone entry point with config validation |
| `Dockerfile.worker` | Worker container image (locales fix, no uvicorn) |

### A.2 Files Modified (3)

| File | Change |
|---|---|
| `.env` | `AZURE_REDIS_CONNECTION_STRING` now populated (was empty) |
| `Dockerfile` | Added `ENV PYTHONIOENCODING=utf-8 LANG=C.UTF-8 LC_ALL=C.UTF-8` |
| `CHANGELOG.md` | Phase 2 entry: Redis + AI Worker |

### A.3 Azure Resources Provisioned (2)

| Resource | Name | Details |
|---|---|---|
| Azure Managed Redis (Balanced_B0) | `redis-pp` | Port 10000, TLS, access keys enabled |
| Container App (0.25 CPU / 0.5GB) | `ai-worker` | min 1 replica, polling Service Bus |

---

## Part B: Verification Steps

### B.1 Local Import Verification

```powershell
# From backend directory, activate venv, run:
.\venv\Scripts\python -c "from app.services.ai_service import AIService; print('ai_service OK')"
.\venv\Scripts\python -c "from app.workers.ai_worker import AIWorker; print('ai_worker OK')"
.\venv\Scripts\python -c "from app.config import get_settings; s=get_settings(); print('redis' if s.azure_redis_connection_string else 'missing', '| gemini' if s.google_api_key else 'missing')"
```

**Expected:** All three print OK / redis gemini.

### B.2 Gemini API Live (Classification)

```powershell
.\venv\Scripts\python -c "
import asyncio
from app.config import get_settings
from app.services.ai_service import AIService
async def t():
    svc = AIService(get_settings().google_api_key)
    r = await svc.classify('The water pipeline in ward 5 has been broken for a week, no one is fixing it', 'en')
    print('category:', r.get('category'))
    print('sentiment:', r.get('sentiment'))
    print('urgency:', r.get('urgency'))
    assert r.get('category') in ['water','infrastructure','sanitation','other']
asyncio.run(t())
"
```

**Expected:** Prints category=water, sentiment=negative/angry, urgency=high/critical. No timeout/error.

### B.3 Gemini Embedding Live

```powershell
.\venv\Scripts\python -c "
import asyncio
from app.config import get_settings
from app.services.ai_service import AIService
async def t():
    svc = AIService(get_settings().google_api_key)
    emb = await svc.generate_embedding('Broken water pipeline in ward 5')
    print('dimensions:', len(emb))
    print('first 3:', emb[:3])
    assert len(emb) == 768
asyncio.run(t())
"
```

**Expected:** dimensions=768, first 3 floats ≈ [-0.01, 0.02, ...], no error.

### B.4 Redis Reachable

```powershell
.\venv\Scripts\python -c "
import redis
import ssl
from app.config import get_settings
cs = get_settings().azure_redis_connection_string
parts = dict(p.split('=',1) for p in cs.split(',') if '=' in p)
host, port = parts.pop('').split(':') if ':' in parts.pop('','') else ('', 10000)
# Actually parse properly:
import urllib.parse
# Connection string format: host:port,password=...,ssl=True,abortConnect=False
hostport = cs.split(',')[0]
host, port = hostport.split(':')
password = cs.split('password=')[1].split(',')[0]
r = redis.Redis(host=host, port=int(port), password=password, ssl=True, ssl_cert_reqs=ssl.CERT_NONE)
r.set('test:hello', 'world', ex=10)
print('redis OK:', r.get('test:hello'))
"
```

**Expected:** redis OK: b'world'

### B.5 API Ingestion Still Works

```powershell
# Test health endpoint
curl -s https://api-ingestion.bravefield-34177569.centralindia.azurecontainerapps.io/health
```

**Expected:** `{"status":"healthy","service":"peoples-priorities","timestamp":"..."}`

### B.6 Full End-to-End: Submit → Queue → Worker → Enrichment

This requires the Supabase schema already applied and at least one test user.

#### B.6.1 Confirm Supabase schema has post_enrichments table

Go to Supabase SQL Editor → run:
```sql
SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('posts','post_enrichments');
```

**Expected:** Two rows returned.

#### B.6.2 Create a test user

In Supabase Auth → Add User (email/password). Then in SQL Editor:
```sql
INSERT INTO public.users (id, role, constituency_id, ward, phone)
VALUES ('<AUTH_USER_ID>', 'citizen', 'const-001', 'Ward 5', '+919999999999')
ON CONFLICT (id) DO NOTHING;
```

#### B.6.3 Submit a test post

```powershell
# Use the JWT of the test user
$JWT = "<test_user_jwt>"
$BODY = @{
    description = "The water pipeline in ward 5 has been broken for a week"
    ward = "Ward 5"
    language = "en"
} | ConvertTo-Json

curl -s -X POST `
  -H "Authorization: Bearer $JWT" `
  -H "Content-Type: application/json" `
  -d $BODY `
  https://api-ingestion.bravefield-34177569.centralindia.azurecontainerapps.io/api/v1/submissions
```

**Expected:** HTTP 202 with `{"post_id":"...","status":"pending"}`.

#### B.6.4 Check post status transition

Wait 10-20 seconds, then:
```powershell
$POST_ID = "<post_id_from_above>"
curl -s -H "Authorization: Bearer $JWT" `
  https://api-ingestion.bravefield-34177569.centralindia.azurecontainerapps.io/api/v1/submissions/$POST_ID
```

**Expected:** `status` field should be `"enriched"` (not `"pending"` or `"failed"`).

#### B.6.5 Verify enrichment in Supabase

```sql
SELECT p.id, p.status, pe.category, pe.sentiment, pe.urgency, pe.embedding IS NOT NULL AS has_embedding
FROM posts p
LEFT JOIN post_enrichments pe ON pe.post_id = p.id
WHERE p.id = '<POST_ID>';
```

**Expected:** status=`enriched`, category=`water`, sentiment=`negative` or `angry`, urgency=`high` or `critical`, has_embedding=`true`.

### B.7 Worker Logs on Azure

```powershell
az containerapp logs show --name ai-worker --resource-group rg-peoplespriorities --tail 100
```

**Expected:** Logs showing:
- `AI Worker started. Listening for messages...`
- `Classification: category=water sentiment=negative urgency=high`
- `Enrichment written for post <uuid>`
- `Post <uuid> status updated to enriched`

### B.8 Redis Cache (Container App Connectivity)

```powershell
# Check api-ingestion env has redis-connection-string secret ref
az containerapp show --name api-ingestion --resource-group rg-peoplespriorities --query "properties.template.containers[0].env[?name=='AZURE_REDIS_CONNECTION_STRING']"
```

**Expected:** `{"name":"AZURE_REDIS_CONNECTION_STRING","secretRef":"redis-connection-string"}`

### B.9 Dead-Letter Path (Failure Scenario)

To test the DLQ path, temporarily set an invalid `GOOGLE_API_KEY` on the worker and submit a post:

```powershell
# Set bad key
az containerapp update --name ai-worker --resource-group rg-peoplespriorities --set-env-vars "GOOGLE_API_KEY=invalid" 2>&1 | Out-Null
# Wait for revision, then submit a post (see B.6.3)
# Check post status
# Should show "failed"
# Check DLQ messages
az servicebus queue show --queue-name feedback-dlq --namespace-name sb-peoplespriorities --resource-group rg-peoplespriorities --query "countDetails"
# Reset key
az containerapp update --name ai-worker --resource-group rg-peoplespriorities --set-env-vars "GOOGLE_API_KEY=YOUR_API_KEY" 2>&1 | Out-Null
```

**Expected:** Post status → `"failed"`, DLQ has messages.

---

## Part C: Rollback Plan (if needed)

| Component | Rollback Action |
|---|---|
| AI Worker code | `git revert` the worker file changes OR redeploy previous image: `az containerapp update --name ai-worker --image acrpp178008.azurecr.io/api-ingestion:latest` |
| Container App | `az containerapp delete --name ai-worker --resource-group rg-peoplespriorities` |
| Redis | `az redisenterprise delete --name redis-pp --resource-group rg-peoplespriorities` |
| .env change | Revert `AZURE_REDIS_CONNECTION_STRING` back to empty |

---

## Part D: Architecture Diagram (Text)

```
Citizen App
    │
    ▼
POST /api/v1/submissions
    │
    ├── Upload media → Azure Blob Storage
    ├── INSERT posts (status=pending) → Supabase
    └── PUBLISH to Service Bus → feedback-raw queue
                                    │
                                    ▼
                        ┌─────────────────────┐
                        │   AI Worker          │
                        │   (Container App)    │
                        │   min 1 replica      │
                        │   polling loop 30s   │
                        └────────┬────────────┘
                                 │
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
            Gemini Flash    gemini-embedding  Supabase
            Classification  -001 (768d)      post_enrichments
            (category,      (vector)         upsert
             sentiment,                      + posts.status
             urgency)                        → 'enriched'
                    │
                    ▼
            On failure ×3 → Dead-Letter Queue (feedback-dlq)
```

---

## Quick Smoke Test (All-in-One)

```powershell
# 1. Imports
.\venv\Scripts\python -c "from app.services.ai_service import AIService; from app.workers.ai_worker import AIWorker; print('imports OK')"

# 2. Gemini
.\venv\Scripts\python -c "
import asyncio, json
from app.config import get_settings
from app.services.ai_service import AIService
async def t():
    svc = AIService(get_settings().google_api_key)
    c = await svc.classify('Road full of potholes near school','en')
    e = await svc.generate_embedding('Road full of potholes near school')
    print('classify:', json.dumps(c,indent=2))
    print('embed dims:', len(e))
asyncio.run(t())
"

# 3. Health
curl -s https://api-ingestion.bravefield-34177569.centralindia.azurecontainerapps.io/health

# 4. Worker logs
az containerapp logs show --name ai-worker --resource-group rg-peoplespriorities --tail 10
```
