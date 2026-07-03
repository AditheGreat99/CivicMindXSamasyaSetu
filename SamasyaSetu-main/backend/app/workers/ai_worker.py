import asyncio
import json
import logging
import signal
from datetime import datetime, timezone
from typing import Any
from azure.servicebus.aio import ServiceBusClient
from azure.servicebus import ServiceBusReceivedMessage
from supabase import create_client

from ..config import get_settings
from ..services.ai_service import AIService

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
HEALTH_PORT = 8000


async def _run_health_server(shutdown_event: asyncio.Event):
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            data = await asyncio.wait_for(reader.read(1024), timeout=5)
            request_line = data.split(b"\r\n")[0].decode("utf-8", errors="replace")
            method, path, _ = request_line.split(" ", 2) if " " in request_line else ("", "", "")

            if method == "GET" and path == "/health":
                body = b'{"status":"healthy"}'
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " +
                             str(len(body)).encode() + b"\r\n\r\n" + body)
            elif method == "GET" and path == "/":
                body = b'{"service":"peoples-priorities-worker","status":"running"}'
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " +
                             str(len(body)).encode() + b"\r\n\r\n" + body)
            else:
                writer.write(b"HTTP/1.1 404 NOT FOUND\r\n\r\n")
        except asyncio.TimeoutError:
            writer.write(b"HTTP/1.1 408 REQUEST TIMEOUT\r\n\r\n")
        except Exception:
            writer.write(b"HTTP/1.1 500 INTERNAL SERVER ERROR\r\n\r\n")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    server = await asyncio.start_server(handle, "0.0.0.0", HEALTH_PORT)
    logger.info("Health server listening on port %d", HEALTH_PORT)
    async with server:
        shutdown_task = asyncio.create_task(shutdown_event.wait())
        server_task = asyncio.create_task(server.serve_forever())
        done, _ = await asyncio.wait(
            [shutdown_task, server_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        server_task.cancel()
        with suppress(asyncio.CancelledError):
            await server_task


class AIWorker:
    def __init__(self):
        self.settings = get_settings()
        self._supabase = None
        self._sb_client = None
        self._ai = AIService(api_key=self.settings.google_api_key)
        self._shutdown_event = asyncio.Event()
        self._draining = False

    @property
    def supabase(self):
        if self._supabase is None:
            self._supabase = create_client(
                self.settings.supabase_url,
                self.settings.supabase_service_key,
            )
        return self._supabase

    @property
    def sb_client(self):
        if self._sb_client is None:
            self._sb_client = ServiceBusClient.from_connection_string(
                self.settings.servicebus_connection_string
            )
        return self._sb_client

    async def get_post(self, post_id: str) -> dict[str, Any] | None:
        result = self.supabase.table("posts").select("*").eq("id", post_id).execute()
        if result.data:
            return result.data[0]
        return None

    async def classify_and_embed(
        self, description: str, title: str | None, language: str
    ) -> tuple[dict[str, Any], list[float]]:
        text_for_ai = f"{title + ': ' if title else ''}{description}"
        classification, embedding = await asyncio.gather(
            self._ai.classify(text_for_ai, language),
            self._ai.generate_embedding(text_for_ai),
        )
        return classification, embedding

    async def write_enrichment(
        self,
        post_id: str,
        classification: dict[str, Any],
        embedding: list[float],
    ) -> None:
        enrichment = {
            "post_id": post_id,
            "category": classification.get("category"),
            "subcategory": classification.get("subcategory"),
            "sentiment": classification.get("sentiment"),
            "sentiment_score": classification.get("sentiment_score"),
            "urgency": classification.get("urgency"),
            "urgency_score": classification.get("urgency_score"),
            "embedding": embedding,
            "raw_classification": classification,
        }
        self.supabase.table("post_enrichments").upsert(
            enrichment, on_conflict="post_id"
        ).execute()
        logger.info("Enrichment written for post %s", post_id)

    async def update_post_status(
        self, post_id: str, status: str, failure_reason: str | None = None
    ) -> None:
        update = {
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if failure_reason:
            update["failure_reason"] = failure_reason
        self.supabase.table("posts").update(update).eq("id", post_id).execute()
        logger.info("Post %s status updated to %s", post_id, status)

    async def process_message(
        self,
        message: ServiceBusReceivedMessage,
        receiver: "ServiceBusReceiver",
    ) -> bool:
        body = json.loads(str(message.body))
        post_id = body.get("post_id") or body.get("id")
        if not post_id:
            logger.error("No post_id in message body")
            return False

        post = await self.get_post(post_id)
        if not post:
            logger.error("Post %s not found in database", post_id)
            return False

        await self.update_post_status(post_id, "processing")

        classification, embedding = await self.classify_and_embed(
            description=post.get("description", ""),
            title=post.get("title"),
            language=post.get("language", "en"),
        )

        await self.write_enrichment(post_id, classification, embedding)
        await self.update_post_status(post_id, "enriched")
        return True

    async def process_all_messages(self, max_wait_time: int = 30) -> tuple[int, int]:
        processed = 0
        failed = 0
        receiver = self.sb_client.get_queue_receiver(
            queue_name=self.settings.service_bus_queue_name,
            max_wait_time=max_wait_time,
        )
        async with receiver:
            async for message in receiver:
                if self._shutdown_event.is_set():
                    logger.info("Shutdown requested, draining in-flight messages")
                    await receiver.abandon_message(message)
                    break

                try:
                    success = await self.process_message(message, receiver)
                except Exception as e:
                    logger.error("Failed to process message: %s", e, exc_info=True)
                    try:
                        body = json.loads(str(message.body))
                        pid = body.get("post_id") or body.get("id")
                        if pid:
                            await self.update_post_status(pid, "failed", str(e))
                    except Exception:
                        pass

                    if message.delivery_count >= MAX_RETRIES:
                        logger.warning(
                            "Dead-lettering after %d deliveries (max %d)",
                            message.delivery_count, MAX_RETRIES,
                        )
                        await receiver.dead_letter_message(
                            message,
                            reason=str(e),
                            error_description=f"Failed after {message.delivery_count} attempts",
                        )
                        failed += 1
                        continue

                    await receiver.abandon_message(message)
                    failed += 1
                    continue

                await receiver.complete_message(message)
                processed += 1

        return processed, failed

    async def run(self):
        loop = asyncio.get_event_loop()
        try:
            loop.add_signal_handler(signal.SIGTERM, self._shutdown_event.set)
        except (NotImplementedError, ValueError):
            pass

        health_task = asyncio.create_task(_run_health_server(self._shutdown_event))
        logger.info("AI Worker started. Listening for messages...")

        try:
            while not self._shutdown_event.is_set():
                try:
                    processed, failed = await self.process_all_messages()
                    if processed or failed:
                        logger.info("Batch done: %d processed, %d failed", processed, failed)
                except Exception as e:
                    if not self._shutdown_event.is_set():
                        logger.error("Worker error: %s", e, exc_info=True)
                        await asyncio.sleep(5)
        finally:
            logger.info("Worker shutting down, closing Service Bus client...")
            health_task.cancel()
            with suppress(asyncio.CancelledError):
                await health_task
            if self._sb_client:
                await self._sb_client.close()
            logger.info("Worker shutdown complete")


def suppress(*exceptions):
    import contextlib
    return contextlib.suppress(*exceptions)
