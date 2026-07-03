from fastapi import Depends
from typing import Optional
import uuid
import logging

from ..config import get_settings, Settings

logger = logging.getLogger(__name__)


class StorageService:
    def __init__(self, conn_str: str, container: str = "media"):
        self.conn_str = conn_str
        self.container = container
        self._client = None

    async def _get_client(self):
        if self._client is None:
            from azure.storage.blob.aio import BlobServiceClient
            self._client = BlobServiceClient.from_connection_string(self.conn_str)
        return self._client

    async def upload(
        self,
        file_bytes: bytes,
        content_type: str,
        filename: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> str:
        client = await self._get_client()
        blob_name = f"{user_id or uuid.uuid4()}/{uuid.uuid4().hex[:8]}_{filename or 'file'}"
        blob_client = client.get_blob_client(container=self.container, blob=blob_name)
        await blob_client.upload_blob(
            file_bytes,
            blob_type="BlockBlob",
            content_settings={"content_type": content_type},
            overwrite=False,
        )
        logger.info(f"Uploaded blob: {blob_name}")
        return blob_client.url

    async def delete(self, url: str):
        from urllib.parse import urlparse
        parsed = urlparse(url)
        blob_name = parsed.path.lstrip("/").split("/", 1)[1]
        client = await self._get_client()
        blob_client = client.get_blob_client(container=self.container, blob=blob_name)
        await blob_client.delete_blob()
        logger.info(f"Deleted blob: {blob_name}")

    async def close(self):
        if self._client:
            await self._client.close()


async def get_storage_service(settings: Settings = Depends(get_settings)) -> StorageService | None:
    if not settings.azure_storage_connection_string:
        return None
    return StorageService(
        conn_str=settings.azure_storage_connection_string,
        container=settings.azure_storage_container,
    )
