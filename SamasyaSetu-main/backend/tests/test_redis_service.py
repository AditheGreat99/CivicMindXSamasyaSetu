import pytest

from app.services.redis_service import _parse_redis_conn_string


def test_full_connection_string():
    cfg = _parse_redis_conn_string(
        "redis-pp.centralindia.redis.azure.net:10000,password=abc123,ssl=True,abortConnect=False"
    )
    assert cfg["host"] == "redis-pp.centralindia.redis.azure.net"
    assert cfg["port"] == 10000
    assert cfg["password"] == "abc123"
    assert cfg["ssl"] is True


def test_minimal_connection_string():
    cfg = _parse_redis_conn_string("myredis.cache.net:6380")
    assert cfg["host"] == "myredis.cache.net"
    assert cfg["port"] == 6380
    assert cfg["password"] == ""
    assert cfg["ssl"] is False


def test_ssl_false_explicit():
    cfg = _parse_redis_conn_string("host:6379,ssl=False")
    assert cfg["ssl"] is False
    assert cfg["password"] == ""


def test_empty_string():
    cfg = _parse_redis_conn_string("")
    assert cfg["port"] == 6380
    assert cfg["ssl"] is False
    assert cfg["password"] == ""


def test_no_port_defaults_to_6380():
    cfg = _parse_redis_conn_string("myredis.cache.net")
    assert cfg["host"] == "myredis.cache.net"
    assert cfg["port"] == 6380


def test_password_with_special_chars():
    cfg = _parse_redis_conn_string("host:10000,password=p@ss!word,ssl=True")
    assert cfg["password"] == "p@ss!word"
    assert cfg["ssl"] is True


def test_port_10000_for_enterprise():
    cfg = _parse_redis_conn_string(
        "redis-pp.centralindia.redis.azure.net:10000,password=key,ssl=True"
    )
    assert cfg["port"] == 10000
    assert cfg["ssl"] is True


@pytest.mark.asyncio
async def test_redis_service_import():
    from app.services.redis_service import RedisService
    svc = RedisService("host:6379")
    assert svc is not None
    assert svc._available is False
    assert svc._client is None
