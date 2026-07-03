import json
import logging
from typing import Any

logger = logging.getLogger(__name__)


def _parse_redis_conn_string(conn_str: str) -> dict[str, Any]:
    parts = conn_str.split(",")
    host_port = parts[0].strip()
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.strip().split("=", 1)
            params[k.lower()] = v

    if ":" in host_port:
        host, port_str = host_port.rsplit(":", 1)
        try:
            port = int(port_str)
        except ValueError:
            host = host_port
            port = 6380
    else:
        host = host_port
        port = 6380

    return {
        "host": host,
        "port": port,
        "password": params.get("password", ""),
        "ssl": params.get("ssl", "").lower() == "true",
    }


class RedisService:
    def __init__(self, connection_string: str | None):
        self._conn_str = connection_string
        self._client = None
        self._available = False

    async def _connect(self):
        if self._client is not None:
            return
        if not self._conn_str:
            self._available = False
            return
        try:
            import redis.asyncio as aioredis
            cfg = _parse_redis_conn_string(self._conn_str)
            self._client = aioredis.Redis(
                host=cfg["host"],
                port=cfg["port"],
                password=cfg["password"] or None,
                ssl=cfg["ssl"],
                socket_connect_timeout=3,
                socket_timeout=3,
                retry_on_timeout=False,
            )
            await self._client.ping()
            self._available = True
            logger.info("Redis connected: %s:%d", cfg["host"], cfg["port"])
        except Exception as e:
            logger.warning("Redis unavailable, running without cache: %s", e)
            self._client = None
            self._available = False

    async def get(self, key: str) -> Any | None:
        if not self._available:
            return None
        try:
            data = await self._client.get(key)
            if data:
                return json.loads(data)
            return None
        except Exception as e:
            logger.warning("Redis get failed: %s", e)
            return None

    async def set(self, key: str, value: Any, ttl: int = 300) -> None:
        if not self._available:
            return
        try:
            await self._client.set(key, json.dumps(value, default=str), ex=ttl)
        except Exception as e:
            logger.warning("Redis set failed: %s", e)

    async def delete_pattern(self, pattern: str) -> None:
        if not self._available:
            return
        try:
            keys = await self._client.keys(pattern)
            if keys:
                await self._client.delete(*keys)
        except Exception as e:
            logger.warning("Redis delete pattern failed: %s", e)

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None
            self._available = False


async def get_redis_service() -> RedisService | None:
    from ..config import get_settings
    settings = get_settings()
    svc = RedisService(settings.azure_redis_connection_string)
    await svc._connect()
    return svc if svc._available else None
