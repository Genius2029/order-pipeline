import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import engine
from app.models.order import Order
from app.models.outbox_event import OutboxEvent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reaper")

ORDER_TIMEOUT_MINUTES = int(os.getenv("ORDER_TIMEOUT_MINUTES", "15"))
REAPER_INTERVAL_SECONDS = int(os.getenv("REAPER_INTERVAL_SECONDS", "30"))


async def expire_stale_orders(db_engine=engine, timeout_minutes: int = ORDER_TIMEOUT_MINUTES) -> int:
    """Expire orders that have been in the "new" status for too long and create corresponding outbox events."""
    threshold = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)

    async with AsyncSession(db_engine) as session:
        result = await session.execute(
            update(Order)
            .where(Order.status == "new", Order.created_at < threshold)
            .values(status="expired")
            .returning(Order.id)
            .execution_options(synchronize_session=False)
        )
        order_ids = result.scalars().all()

        # We write events in the same transaction as the status update (outbox)
        for order_id in order_ids:
            session.add(OutboxEvent(routing_key="order.expired", payload={"order_id": order_id}))
        await session.commit()

    return len(order_ids)


async def main():
    logger.info(
        "Reaper started: orders older than %s min are expired, checked every %s s",
        ORDER_TIMEOUT_MINUTES, REAPER_INTERVAL_SECONDS,
    )
    while True:
        try:
            count = await expire_stale_orders()
            if count:
                logger.info("Expired %s stale order(s)", count)
        except Exception:
            logger.exception("Reaper failed, will retry")
        await asyncio.sleep(REAPER_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass