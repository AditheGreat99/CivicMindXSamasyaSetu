from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional

from ..database.supabase_client import get_supabase
from ..middleware.auth import get_current_user, require_official
from ..database.models import UserInfo
from ..services.redis_service import RedisService, get_redis_service
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])

CACHE_TTL_PRIORITIES = 300
CACHE_TTL_STATS = 300
CACHE_TTL_CLUSTER = 120


def _constituency_filter(user: UserInfo, supabase_query, column: str = "constituency_id"):
    if user.role == "admin":
        return supabase_query
    if user.constituency_id:
        return supabase_query.eq(column, user.constituency_id)
    raise HTTPException(status_code=403, detail="User has no constituency assigned")


@router.get("/priorities")
async def list_priorities(
    category: Optional[str] = Query(None),
    status: str = Query("active"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    user: UserInfo = Depends(require_official),
    supabase=Depends(get_supabase),
    redis: Optional[RedisService] = Depends(get_redis_service),
):
    cache_key = f"dashboard:priorities:{user.constituency_id or 'all'}:{category or ''}:{status}:{page}:{per_page}"

    if redis:
        cached = await redis.get(cache_key)
        if cached:
            return cached

    offset = (page - 1) * per_page

    query = supabase.table("issue_clusters").select(
        "id, constituency_id, title, category, ward, post_count, "
        "urgency_max, sentiment_avg, priority_score, priority_tier, "
        "status, created_at, updated_at",
        count="exact",
    ).eq("status", status).order("priority_score", desc=True)

    query = _constituency_filter(user, query)

    result = query.range(offset, offset + per_page - 1).execute()

    total = result.count or len(result.data or [])
    clusters = result.data or []

    response = {
        "data": clusters,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": max(1, (total + per_page - 1) // per_page),
        },
    }

    if redis:
        await redis.set(cache_key, response, ttl=CACHE_TTL_PRIORITIES)

    return response


@router.get("/stats")
async def get_stats(
    user: UserInfo = Depends(require_official),
    supabase=Depends(get_supabase),
    redis: Optional[RedisService] = Depends(get_redis_service),
):
    cache_key = f"dashboard:stats:{user.constituency_id or 'all'}"

    if redis:
        cached = await redis.get(cache_key)
        if cached:
            return cached

    constituency_id = user.constituency_id

    posts_query = supabase.table("posts").select("id, status", count="exact")
    clusters_query = supabase.table("issue_clusters").select(
        "id, category, priority_tier, urgency_max", count="exact",
    )
    enrichments_query = supabase.table("post_enrichments").select(
        "category, sentiment, urgency", count="exact",
    )

    if user.role != "admin" and constituency_id:
        posts_query = posts_query.eq("constituency_id", constituency_id)
        clusters_query = clusters_query.eq("constituency_id", constituency_id)

    posts_result = posts_query.execute()
    clusters_result = clusters_query.execute()
    enrichments_result = enrichments_query.execute()

    posts = posts_result.data or []
    clusters = clusters_result.data or []
    enrichments = enrichments_result.data or []

    total_posts = len(posts)
    posts_by_status = {}
    for p in posts:
        s = p.get("status", "unknown")
        posts_by_status[s] = posts_by_status.get(s, 0) + 1

    total_clusters = len(clusters)
    clusters_by_category = {}
    clusters_by_tier = {}
    max_urgency = 0.0
    for c in clusters:
        cat = c.get("category", "other")
        clusters_by_category[cat] = clusters_by_category.get(cat, 0) + 1
        tier = c.get("priority_tier", "low")
        clusters_by_tier[tier] = clusters_by_tier.get(tier, 0) + 1
        max_urgency = max(max_urgency, c.get("urgency_max") or 0)

    enrichments_by_category = {}
    enrichments_by_sentiment = {}
    for e in enrichments:
        cat = e.get("category", "other")
        enrichments_by_category[cat] = enrichments_by_category.get(cat, 0) + 1
        sent = e.get("sentiment", "neutral")
        enrichments_by_sentiment[sent] = enrichments_by_sentiment.get(sent, 0) + 1

    response = {
        "total_posts": total_posts,
        "posts_by_status": posts_by_status,
        "total_clusters": total_clusters,
        "clusters_by_category": clusters_by_category,
        "clusters_by_tier": clusters_by_tier,
        "max_urgency": round(max_urgency, 2),
        "enrichments_by_sentiment": enrichments_by_sentiment,
        "constituency_id": constituency_id,
    }

    if redis:
        await redis.set(cache_key, response, ttl=CACHE_TTL_STATS)

    return response


@router.get("/clusters/{cluster_id}")
async def get_cluster_detail(
    cluster_id: str,
    user: UserInfo = Depends(require_official),
    supabase=Depends(get_supabase),
    redis: Optional[RedisService] = Depends(get_redis_service),
):
    cache_key = f"dashboard:cluster:{cluster_id}"

    if redis:
        cached = await redis.get(cache_key)
        if cached:
            return cached

    cluster = supabase.table("issue_clusters").select("*").eq("id", cluster_id).single().execute()
    if not cluster.data:
        raise HTTPException(status_code=404, detail="Cluster not found")

    cluster_data = cluster.data
    if user.role != "admin" and user.constituency_id and cluster_data.get("constituency_id") != user.constituency_id:
        raise HTTPException(status_code=403, detail="Access denied")

    post_ids = cluster_data.get("post_ids", [])
    posts_result = None
    if post_ids:
        posts_result = supabase.table("posts").select(
            "id, title, description, ward, status, created_at, "
            "post_enrichments!inner(category, subcategory, sentiment, urgency, sentiment_score, urgency_score)"
        ).in_("id", post_ids).order("created_at", desc=True).execute()

    cluster_response = {
        **cluster_data,
        "posts": posts_result.data if posts_result else [],
    }

    if redis:
        await redis.set(cache_key, cluster_response, ttl=CACHE_TTL_CLUSTER)

    return cluster_response
