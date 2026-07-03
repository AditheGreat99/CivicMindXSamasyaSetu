from fastapi import Depends
import json
import logging

from ..config import get_settings, Settings

logger = logging.getLogger(__name__)


class QueueService:
    def __init__(self, conn_str: str, queue_name: str = "feedback-raw"):
        self.conn_str = conn_str
        self.queue_name = queue_name
        self._client = None

    async def _get_client(self):
        if self._client is None:
            from azure.servicebus.aio import ServiceBusClient
            self._client = ServiceBusClient.from_connection_string(self.conn_str)
        return self._client

    async def publish(self, message: dict):
        from azure.servicebus import ServiceBusMessage

        client = await self._get_client()
        async with client:
            sender = client.get_queue_sender(self.queue_name)
            async with sender:
                msg = ServiceBusMessage(
                    json.dumps(message),
                    content_type="application/json",
                    message_id=message.get("post_id"),
                )
                await sender.send_messages(msg)
                logger.info(f"Published message for post: {message.get('post_id')}")

    async def close(self):
        if self._client:
            await self._client.close()


async def get_queue_service(settings: Settings = Depends(get_settings)) -> QueueService | None:
    if not settings.servicebus_connection_string:
        return None
    return QueueService(
        conn_str=settings.servicebus_connection_string,
        queue_name=settings.service_bus_queue_name,
    )
