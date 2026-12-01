from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order
from app.workers.reaper import expire_stale_orders


async def add_aged_order(engine, user_id, status, minutes_old):
    async with AsyncSession(engine) as session:
        order = Order(
            user_id=user_id,
            status=status,
            total_amount=Decimal("10.00"),
            created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes_old),
        )
        session.add(order)
        await session.flush()
        order_id = order.id
        await session.commit()
    return order_id


async def get_status(engine, order_id):
    async with AsyncSession(engine) as session:
        return (await session.get(Order, order_id)).status


async def test_stale_new_order_is_expired(engine, make_order, outbox):
    user_id, _ = await make_order(status="paid")        # need only a user
    order_id = await add_aged_order(engine, user_id, "new", minutes_old=30)

    expired = await expire_stale_orders(db_engine=engine, timeout_minutes=15)

    assert expired == 1
    assert await get_status(engine, order_id) == "expired"
    assert await outbox() == [("order.expired", {"order_id": order_id})]


async def test_fresh_order_is_left_alone(engine, make_order, outbox):
    user_id, _ = await make_order(status="paid")
    order_id = await add_aged_order(engine, user_id, "new", minutes_old=1)

    assert await expire_stale_orders(db_engine=engine, timeout_minutes=15) == 0
    assert await get_status(engine, order_id) == "new"
    assert await outbox() == []


async def test_paid_order_is_never_expired(engine, make_order, outbox):
    user_id, _ = await make_order(status="paid")
    order_id = await add_aged_order(engine, user_id, "paid", minutes_old=600)

    assert await expire_stale_orders(db_engine=engine, timeout_minutes=15) == 0
    assert await get_status(engine, order_id) == "paid"
    assert await outbox() == []


async def test_running_twice_expires_once(engine, make_order, outbox):
    user_id, _ = await make_order(status="paid")
    order_id = await add_aged_order(engine, user_id, "new", minutes_old=30)

    assert await expire_stale_orders(db_engine=engine, timeout_minutes=15) == 1
    assert await expire_stale_orders(db_engine=engine, timeout_minutes=15) == 0
    assert await outbox() == [("order.expired", {"order_id": order_id})]