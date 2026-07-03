import json
import logging
import sys

from app.config import get_settings
from app.jobs.clustering_job import ClusteringJob

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("httpx").setLevel(logging.WARNING)


def main():
    settings = get_settings()
    logger = logging.getLogger("clustering_job")

    required = [
        ("SUPABASE_URL", settings.supabase_url),
        ("SUPABASE_SERVICE_KEY", settings.supabase_service_key),
    ]
    missing = [name for name, val in required if not val]
    if missing:
        logger.error("Missing required config: %s", ", ".join(missing))
        sys.exit(1)

    logger.info("Clustering job started")
    job = ClusteringJob()
    summary = job.run()
    logger.info("Job result: %s", json.dumps(summary))


if __name__ == "__main__":
    main()
