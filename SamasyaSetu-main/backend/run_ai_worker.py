import asyncio
import logging
import sys

from app.config import get_settings
from app.workers.ai_worker import AIWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("azure").setLevel(logging.WARNING)


async def main():
    settings = get_settings()
    logger = logging.getLogger("ai_worker")

    required = [
        ("SUPABASE_URL", settings.supabase_url),
        ("SUPABASE_SERVICE_KEY", settings.supabase_service_key),
        ("GOOGLE_API_KEY", settings.google_api_key),
        ("SERVICEBUS_CONNECTION_STRING", settings.servicebus_connection_string),
    ]
    missing = [name for name, val in required if not val]
    if missing:
        logger.error("Missing required config: %s", ", ".join(missing))
        sys.exit(1)

    worker = AIWorker()
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
