import json
import logging
import sys
import os
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from supabase import create_client
from app.config import get_settings
from app.jobs.clustering_job import ClusteringJob, parse_vector

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("seed")

TEST_CONSTITUENCY = "constituency-001"
TEST_WARD = "ward-05"
TEST_USER_ID = None  # will be set from auth response

TEST_POSTS = [
    {"title": "Broken water pipe on MG Road", "description": "A major water pipe burst on MG Road near the bus stand. Water has been flooding the area for 3 days. No one has come to fix it.", "category": "water", "subcategory": "pipe burst", "sentiment": "negative", "sentiment_score": 0.2, "urgency": "critical", "urgency_score": 0.95},
    {"title": "Water supply irregular for a week", "description": "We haven't received water supply in our locality for the past 7 days. Tankers are not coming either. Please arrange water supply urgently.", "category": "water", "subcategory": "supply disruption", "sentiment": "angry", "sentiment_score": 0.1, "urgency": "critical", "urgency_score": 0.9},
    {"title": "Pothole on main road dangerous", "description": "There is a huge pothole on the main road near the school. It caused an accident yesterday. Need immediate repair.", "category": "roads", "subcategory": "pothole", "sentiment": "negative", "sentiment_score": 0.15, "urgency": "high", "urgency_score": 0.85},
    {"title": "Street lights not working for a month", "description": "All street lights in our colony have been dark for over a month. Women and elderly are scared to step out at night. Multiple thefts reported.", "category": "infrastructure", "subcategory": "street lighting", "sentiment": "negative", "sentiment_score": 0.25, "urgency": "high", "urgency_score": 0.8},
    {"title": "Garbage not collected in 2 weeks", "description": "The municipal garbage collector hasn't visited our area for 2 weeks. Garbage is piling up and stinking. Health hazard for children.", "category": "sanitation", "subcategory": "waste collection", "sentiment": "angry", "sentiment_score": 0.05, "urgency": "high", "urgency_score": 0.75},
    {"title": "New park benches appreciated", "description": "Thank you for installing new benches in the park. Elderly residents can now sit and relax. Great work by the municipality.", "category": "infrastructure", "subcategory": "park amenities", "sentiment": "positive", "sentiment_score": 0.9, "urgency": "low", "urgency_score": 0.1},
]

# Embedding samples (different variations for same-category posts)
# water posts should cluster together, roads should be separate, etc.
EMBEDDING_TEMPLATES = {
    "water": [
        [0.1 + i * 0.01 for i in range(768)],
        [0.12 + i * 0.01 for i in range(768)],
    ],
    "roads": [
        [0.5 + i * 0.01 for i in range(768)],
    ],
    "infrastructure": [
        [0.3 + i * 0.01 for i in range(768)],
        [0.32 + i * 0.01 for i in range(768)],
    ],
    "sanitation": [
        [0.7 + i * 0.01 for i in range(768)],
    ],
}


def get_embedding(category, idx=0):
    return EMBEDDING_TEMPLATES.get(category, [[0.0] * 768])[idx % len(EMBEDDING_TEMPLATES.get(category, [[0.0] * 768]))]


def seed():
    settings = get_settings()
    supabase = create_client(settings.supabase_url, settings.supabase_service_key)

    # Step 1: Ensure test user exists in auth.users AND public.users
    global TEST_USER_ID
    email = f"test-{TEST_CONSTITUENCY}-{int(datetime.now().timestamp())}@example.com"
    logger.info("Creating test user: %s", email)
    try:
        user_resp = supabase.auth.admin.create_user({
            "email": email,
            "password": "TestPassword123!",
            "email_confirm": True,
            "user_metadata": {
                "role": "official",
                "constituency_id": TEST_CONSTITUENCY,
                "display_name": "Test Official",
            },
        })
        TEST_USER_ID = user_resp.user.id
        logger.info("Test user created: %s", TEST_USER_ID)
    except Exception as e:
        logger.error("Failed to create test user: %s", e)
        raise

    # Step 2: Insert test posts with enriched data directly
    logger.info("Inserting %d test posts...", len(TEST_POSTS))
    for i, post_data in enumerate(TEST_POSTS):
        category = post_data["category"]
        embedding = get_embedding(category, i)

        # Insert post
        post_result = supabase.table("posts").insert({
            "user_id": TEST_USER_ID,
            "constituency_id": TEST_CONSTITUENCY,
            "ward": TEST_WARD,
            "title": post_data["title"],
            "description": post_data["description"],
            "language": "en",
            "status": "enriched",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }).execute()
        post_id = post_result.data[0]["id"]
        logger.info("  Created post %s: %s", post_id[:8], post_data["title"])

        # Insert enrichment
        supabase.table("post_enrichments").upsert({
            "post_id": post_id,
            "category": category,
            "subcategory": post_data["subcategory"],
            "sentiment": post_data["sentiment"],
            "sentiment_score": post_data["sentiment_score"],
            "urgency": post_data["urgency"],
            "urgency_score": post_data["urgency_score"],
            "embedding": embedding,
            "raw_classification": post_data,
            "clustered": False,
        }, on_conflict="post_id").execute()
        logger.info("  Created enrichment for post %s", post_id[:8])

    logger.info("Seed data created successfully!")
    return len(TEST_POSTS)


def run_clustering():
    logger.info("Running clustering job...")
    job = ClusteringJob()
    summary = job.run()
    logger.info("Clustering result: %s", json.dumps(summary))
    return summary


def verify():
    settings = get_settings()
    supabase = create_client(settings.supabase_url, settings.supabase_service_key)

    clusters = supabase.table("issue_clusters").select("*").eq("constituency_id", TEST_CONSTITUENCY).execute()
    logger.info("=== VERIFICATION ===")
    logger.info("Clusters found: %d", len(clusters.data or []))
    for c in (clusters.data or []):
        logger.info("  Cluster: %s (%s) | posts: %d | urgency_max: %.2f | priority_score: %.2f | tier: %s",
                     c["id"][:8], c["category"], c["post_count"], c["urgency_max"] or 0, c["priority_score"] or 0, c.get("priority_tier", "N/A"))

    enrichments_joined = supabase.table("post_enrichments").select("id, post_id, clustered, posts!inner(constituency_id)").eq("posts.constituency_id", TEST_CONSTITUENCY).execute()
    total = len(enrichments_joined.data or [])
    clustered_count = sum(1 for e in (enrichments_joined.data or []) if e.get("clustered"))
    logger.info("Enrichments: %d total, %d clustered", total, clustered_count)
    return len(clusters.data or []) > 0


if __name__ == "__main__":
    logger.info("=== Seeding Test Data ===")
    count = seed()
    logger.info("")

    logger.info("=== Running Clustering ===")
    summary = run_clustering()

    logger.info("")
    ok = verify()
    sys.exit(0 if ok else 1)
