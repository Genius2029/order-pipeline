from app.core import cache

async def test_products_list_is_cached(api, products):
    first = await api.get("/products")
    second = await api.get("/products")

    assert first.headers["X-Cache"] == "MISS"
    assert second.headers["X-Cache"] == "HIT"
    assert first.json() == second.json()


async def test_product_item_is_cached(api, products):
    first = await api.get(f"/products/{products[0]}")
    second = await api.get(f"/products/{products[0]}")

    assert first.headers["X-Cache"] == "MISS"
    assert second.headers["X-Cache"] == "HIT"


async def test_order_invalidates_product_cache(api, user_headers, products):
    keyboard = products[0]                                      # остаток 10
    await api.get(f"/products/{keyboard}")
    assert (await api.get(f"/products/{keyboard}")).headers["X-Cache"] == "HIT"

    await api.post(
        "/orders",
        json={"items": [{"product_id": keyboard, "quantity": 2}]},
        headers=user_headers,
    )

    after = await api.get(f"/products/{keyboard}")
    assert after.headers["X-Cache"] == "MISS"
    assert after.json()["stock"] == 8                          # current data.


async def test_product_update_invalidates_cache(api, admin_headers, products):
    keyboard = products[0]
    await api.get(f"/products/{keyboard}")

    await api.patch(f"/products/{keyboard}", json={"name": "Renamed"}, headers=admin_headers)

    after = await api.get(f"/products/{keyboard}")
    assert after.headers["X-Cache"] == "MISS"
    assert after.json()["name"] == "Renamed"


async def test_api_works_when_redis_is_down(api, products, monkeypatch):
    class DownRedis:
        def __getattr__(self, name):
            raise ConnectionError("redis is down")

    monkeypatch.setattr(cache, "redis_client", DownRedis())

    response = await api.get("/products")

    assert response.status_code == 200
    assert len(response.json()) == 3