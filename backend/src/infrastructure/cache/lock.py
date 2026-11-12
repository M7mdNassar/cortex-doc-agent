import asyncio
import uuid

from src.domain.ports.lock import Lock as ILock
from src.infrastructure.cache.redis_client import get_redis_client


class RedisLock(ILock):
    """Distributed lock backed by Redis SET NX + Lua-based safe release.

    Usage:
        lock = RedisLock()
        token = await lock.acquire("ingest:doc_abc", timeout=30.0)
        if token is None:
            raise RuntimeError("Could not acquire lock")
        try:
            ...
        finally:
            await lock.release("ingest:doc_abc", token)

    The TTL of the lock equals `timeout` seconds. If the holder crashes
    without calling release(), the key auto-expires after that window.
    """

    def __init__(self) -> None:
        self.redis = get_redis_client()

    async def acquire(self, key: str, timeout: float = 10.0) -> str | None:
        """Try to acquire the lock, polling every 100ms until `timeout`.

        Returns the lock token on success, None on timeout.
        """
        token = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        ttl_ms = max(1000, int(timeout * 1000))  # never below 1 second

        while loop.time() < deadline:
            success = await self.redis.set(key, token, nx=True, px=ttl_ms)
            if success:
                return token
            await asyncio.sleep(0.1)

        return None

    async def release(self, key: str, token: str) -> None:
        """Release the lock only if `token` matches the stored value.

        Uses Lua for atomicity — prevents deleting a lock acquired by another
        caller after our lock expired.
        """
        lua_script = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("del", KEYS[1])
        else
            return 0
        end
        """
        await self.redis.eval(lua_script, 1, key, token)
