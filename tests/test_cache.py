import json
import time

from redis_cache import RedisCache, cache_ttl, is_cacheable, parse_cache_control


class FakeRedis:
    def __init__(self):
        self.values = {}

    def get(self, key):
        entry = self.values.get(key)
        if entry and entry[0] > time.time():
            return entry[1]
        self.values.pop(key, None)
        return None

    def setex(self, key, ttl, value):
        self.values[key] = (time.time() + ttl, value)

    def delete(self, key):
        self.values.pop(key, None)


def test_cache_control_and_eligibility():
    assert parse_cache_control("public, max-age=30") == {"public": True, "max-age": "30"}
    assert cache_ttl({"Cache-Control": "public, max-age=30"}) == 30
    assert cache_ttl({"Cache-Control": "private, max-age=30"}) is None
    assert is_cacheable("GET", 200, {}, {"Cache-Control": "public, max-age=30"})
    assert not is_cacheable("POST", 200, {}, {"Cache-Control": "public, max-age=30"})
    assert not is_cacheable("GET", 200, {"Authorization": "Bearer secret"}, {"Cache-Control": "public, max-age=30"})
    assert not is_cacheable("GET", 200, {"Cookie": "myhttp_session=test"}, {"Cache-Control": "public, max-age=30"})
    assert not is_cacheable("GET", 200, {"Cache-Control": "no-store"}, {"Cache-Control": "public, max-age=30"})


def test_redis_cache_round_trip_and_ttl():
    cache = RedisCache()
    cache._client = FakeRedis()
    key = cache.key("GET", "http://example.test/items", {"Accept": "application/json"})
    cache.set(key, 200, {"ETag": '"v1"', "Cache-Control": "public, max-age=1"}, b'{"ok":true}', 1)

    entry = cache.get(key)
    assert entry is not None
    assert entry.status == 200
    assert entry.body == b'{"ok":true}'
    assert json.loads(cache._client.values[key][1])["ttl"] == 1
