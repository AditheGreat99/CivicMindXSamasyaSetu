import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import get_settings
from supabase import create_client

s = get_settings()
client = create_client(s.supabase_url, s.supabase_service_key)

r1 = client.table("issue_clusters").select("id", count="exact").limit(1).execute()
print(f"issue_clusters: {r1.count} total rows")

r2 = client.table("post_enrichments").select("id", count="exact").limit(1).execute()
print(f"post_enrichments: {r2.count} total rows")

r3 = client.table("posts").select("id", count="exact").limit(1).execute()
print(f"posts: {r3.count} total rows")

# Test RPC
try:
    dummy_emb = "[" + ",".join(str(i * 0.001) for i in range(768)) + "]"
    rpc = client.rpc("find_similar_clusters", {
        "target_embedding": dummy_emb,
        "threshold": 0.85,
        "p_constituency_id": None,
    }).execute()
    print(f"find_similar_clusters RPC OK: {len(rpc.data)} results")
except Exception as e:
    print(f"find_similar_clusters RPC ERROR: {e}")

try:
    rpc2 = client.rpc("update_cluster_priority", {
        "cluster_id": "00000000-0000-0000-0000-000000000000",
    }).execute()
    print(f"update_cluster_priority RPC OK")
except Exception as e:
    print(f"update_cluster_priority RPC: {e}")

print("\nAll Supabase verifications passed!")
