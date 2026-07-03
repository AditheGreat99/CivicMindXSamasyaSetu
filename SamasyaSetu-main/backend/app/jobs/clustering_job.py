import json
import logging
from datetime import datetime, timezone
from typing import Any

from supabase import create_client

from ..config import get_settings

logger = logging.getLogger(__name__)

SIMILARITY_THRESHOLD = 0.85
EMBEDDING_DIMS = 768


def parse_vector(value: Any) -> list[float]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as e:
            raise TypeError(f"Invalid JSON string: {e}")
        if isinstance(parsed, list):
            return parsed
        raise TypeError(f"Parsed vector is not a list: {type(parsed)}")
    raise TypeError(f"Unexpected vector type: {type(value)}")


class ClusteringJob:
    def __init__(self):
        self.settings = get_settings()
        self._supabase = None

    @property
    def supabase(self):
        if self._supabase is None:
            self._supabase = create_client(
                self.settings.supabase_url,
                self.settings.supabase_service_key,
            )
        return self._supabase

    def get_unclustered_enrichments(self) -> list[dict[str, Any]]:
        result = (
            self.supabase.table("post_enrichments")
            .select(
                "id, post_id, category, subcategory, sentiment_score, "
                "urgency_score, embedding, "
                "posts!inner(constituency_id, ward)"
            )
            .eq("clustered", False)
            .execute()
        )
        return result.data or []

    def find_similar_clusters(
        self,
        embedding: list[float],
        threshold: float,
        constituency_id: str | None,
    ) -> list[dict[str, Any]]:
        emb_str = json.dumps(embedding)
        result = (
            self.supabase.rpc("find_similar_clusters", {
                "target_embedding": emb_str,
                "threshold": threshold,
                "p_constituency_id": constituency_id,
            })
            .execute()
        )
        return result.data or []

    def get_cluster(self, cluster_id: str) -> dict[str, Any] | None:
        result = (
            self.supabase.table("issue_clusters")
            .select("centroid, post_ids, post_count, urgency_max, sentiment_avg")
            .eq("id", cluster_id)
            .single()
            .execute()
        )
        return result.data if result.data else None

    def add_post_to_cluster(
        self,
        cluster_id: str,
        post_id: str,
        embedding: list[float],
        urgency_score: float | None,
        sentiment_score: float | None,
    ) -> None:
        cluster = self.get_cluster(cluster_id)
        if not cluster:
            logger.error("Cluster %s not found", cluster_id)
            return

        old_centroid = parse_vector(cluster["centroid"])
        old_count = cluster["post_count"]
        old_urgency = cluster["urgency_max"] or 0.0
        old_sentiment = cluster["sentiment_avg"] or 0.5

        new_count = old_count + 1
        new_urgency = max(old_urgency, urgency_score or 0.0)
        new_sentiment = (
            old_sentiment * old_count + (sentiment_score or 0.5)
        ) / new_count
        new_post_ids = (cluster.get("post_ids") or []) + [post_id]

        new_centroid = [
            (old_centroid[i] * old_count + embedding[i]) / new_count
            for i in range(EMBEDDING_DIMS)
        ]

        self.supabase.table("issue_clusters").update({
            "centroid": new_centroid,
            "post_ids": new_post_ids,
            "post_count": new_count,
            "urgency_max": new_urgency,
            "sentiment_avg": new_sentiment,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", cluster_id).execute()

        try:
            self.supabase.rpc("update_cluster_priority", {
                "cluster_id": cluster_id,
            }).execute()
        except Exception as e:
            logger.warning("Failed to update priority for cluster %s: %s", cluster_id, e)

        logger.info(
            "Post %s added to cluster %s (count: %d, urgency: %.2f)",
            post_id, cluster_id, new_count, new_urgency,
        )

    def create_cluster(
        self,
        enrichment: dict[str, Any],
        embedding: list[float],
        constituency_id: str | None,
    ) -> str | None:
        posts_data = enrichment.get("posts", {})
        if isinstance(posts_data, list):
            posts_data = posts_data[0] if posts_data else {}

        ward = posts_data.get("ward") if isinstance(posts_data, dict) else None

        cluster_data = {
            "constituency_id": constituency_id or "",
            "title": enrichment.get("subcategory")
                      or enrichment.get("category", "unclassified"),
            "category": enrichment.get("category"),
            "ward": ward,
            "centroid": embedding,
            "post_ids": [enrichment["post_id"]],
            "post_count": 1,
            "urgency_max": enrichment.get("urgency_score") or 0.0,
            "sentiment_avg": enrichment.get("sentiment_score") or 0.5,
            "status": "active",
        }
        result = (
            self.supabase.table("issue_clusters")
            .insert(cluster_data)
            .execute()
        )
        if result.data:
            cluster_id = result.data[0]["id"]
            try:
                self.supabase.rpc("update_cluster_priority", {
                    "cluster_id": cluster_id,
                }).execute()
            except Exception as e:
                logger.warning("Failed to update priority for new cluster %s: %s", cluster_id, e)
            logger.info("Created cluster %s for post %s", cluster_id, enrichment["post_id"])
            return cluster_id

        logger.error("Failed to create cluster for post %s", enrichment["post_id"])
        return None

    def mark_clustered(self, enrichment_id: str) -> None:
        self.supabase.table("post_enrichments").update({
            "clustered": True,
        }).eq("id", enrichment_id).execute()

    def run(self) -> dict[str, int]:
        enrichments = self.get_unclustered_enrichments()
        logger.info("Found %d unclustered enrichments", len(enrichments))

        created = 0
        added = 0
        skipped = 0

        for enrichment in enrichments:
            enrichment_id = enrichment.get("id")
            try:
                raw_embedding = enrichment.get("embedding")
                if not raw_embedding:
                    logger.warning(
                        "Enrichment %s has no embedding, marking clustered",
                        enrichment_id,
                    )
                    self.mark_clustered(enrichment_id)
                    skipped += 1
                    continue

                embedding = parse_vector(raw_embedding)
                if len(embedding) != EMBEDDING_DIMS:
                    logger.warning(
                        "Enrichment %s has %d dims (expected %d), skipping",
                        enrichment_id, len(embedding), EMBEDDING_DIMS,
                    )
                    self.mark_clustered(enrichment_id)
                    skipped += 1
                    continue

                posts_data = enrichment.get("posts", {})
                if isinstance(posts_data, list):
                    posts_data = posts_data[0] if posts_data else {}

                constituency_id = (
                    posts_data.get("constituency_id")
                    if isinstance(posts_data, dict) else None
                )

                matches = self.find_similar_clusters(
                    embedding, SIMILARITY_THRESHOLD, constituency_id,
                )

                if matches:
                    cluster_id = matches[0]["id"]
                    self.add_post_to_cluster(
                        cluster_id,
                        enrichment["post_id"],
                        embedding,
                        enrichment.get("urgency_score"),
                        enrichment.get("sentiment_score"),
                    )
                    added += 1
                else:
                    self.create_cluster(enrichment, embedding, constituency_id)
                    created += 1

                self.mark_clustered(enrichment_id)

            except Exception as e:
                logger.error(
                    "Failed to cluster enrichment %s: %s",
                    enrichment_id, e, exc_info=True,
                )
                skipped += 1

        summary = {"created": created, "added": added, "skipped": skipped}
        logger.info("Clustering complete: %s", summary)
        return summary
