from app.core import cache


async def test_hit_allows_up_to_limit_then_blocks(fake_redis):
    results = [await cache.hit("k", 3, 60) for _ in range(4)]

    assert [allowed for allowed, _ in results] == [True, True, True, False]
    assert await fake_redis.ttl("k") > 0         # A key has a lifespan: it won’t keep things locked forever


async def test_login_is_rate_limited(api):
    body = {"email": "nobody@test.com", "password": "wrong-password"}

    for _ in range(5):
        assert (await api.post("/login", json=body)).status_code == 401

    blocked = await api.post("/login", json=body)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


async def test_orders_are_rate_limited_per_user(api, user_headers, other_user_headers, products):
    keyboard, mouse, _ = products
    body = {"items": [{"product_id": keyboard, "quantity": 1}]}

    for _ in range(10):
        assert (await api.post("/orders", json=body, headers=user_headers)).status_code == 201

    blocked = await api.post("/orders", json=body, headers=user_headers)
    assert blocked.status_code == 429

    other = await api.post(
        "/orders",
        json={"items": [{"product_id": mouse, "quantity": 1}]},
        headers=other_user_headers,
    )
    assert other.status_code == 201               # another user has his own counter

async def test_rate_limit_is_skipped_when_redis_is_down(api, monkeypatch):
    class DownRedis:
        def __getattr__(self, name):
            raise ConnectionError("redis is down")

    monkeypatch.setattr(cache, "redis_client", DownRedis())
    body = {"email": "nobody@test.com", "password": "wrong-password"}

    for _ in range(7):
        assert (await api.post("/login", json=body)).status_code == 401   # not a 429