import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.health import beat
from app.core.logconfig import log_fields, setup_logging
from app.database import engine
from app.models.order import Order
from app.models.outbox_event import OutboxEvent
from app.models.processed_message import ProcessedMessage
from app.models.telegram_link_code import TelegramLinkCode

logger = logging.getLogger("reaper")

ORDER_TIMEOUT_MINUTES = int(os.getenv("ORDER_TIMEOUT_MINUTES", "15"))
REAPER_INTERVAL_SECONDS = int(os.getenv("REAPER_INTERVAL_SECONDS", "30"))
OUTBOX_RETENTION_DAYS = int(os.getenv("OUTBOX_RETENTION_DAYS", "7"))
PROCESSED_RETENTION_DAYS = int(os.getenv("PROCESSED_RETENTION_DAYS", "30"))
CLEANUP_INTERVAL_SECONDS = int(os.getenv("CLEANUP_INTERVAL_SECONDS", "3600"))


async def expire_stale_orders(db_engine=engine, timeout_minutes: int = ORDER_TIMEOUT_MINUTES) -> int:
    """Cancels orders that have remained in the 'new' status for too long. Returns the number of such orders."""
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

        # We write the events within the same transaction as the status change (outbox).
        for order_id in order_ids:
            session.add(OutboxEvent(routing_key="order.expired", payload={"order_id": order_id}))
        await session.commit()

    for order_id in order_ids:
        with log_fields(order_id=order_id):
            logger.info("Order expired after %s min without payment", timeout_minutes)
    return len(order_ids)


async def cleanup_old_records(
    db_engine=engine,
    outbox_days: int = OUTBOX_RETENTION_DAYS,
    processed_days: int = PROCESSED_RETENTION_DAYS,
) -> dict:
    """Removes stale records. Unsent outbox events are never touched."""
    now = datetime.now(timezone.utc)

    async with AsyncSession(db_engine) as session:
        outbox = await session.execute(
            delete(OutboxEvent)
            .where(
                OutboxEvent.published_at.is_not(None),
                OutboxEvent.published_at < now - timedelta(days=outbox_days),
            )
            .execution_options(synchronize_session=False)
        )
        processed = await session.execute(
            delete(ProcessedMessage)
            .where(ProcessedMessage.processed_at < now - timedelta(days=processed_days))
            .execution_options(synchronize_session=False)
        )
        codes = await session.execute(
            delete(TelegramLinkCode)
            .where(TelegramLinkCode.expires_at < now)
            .execution_options(synchronize_session=False)
        )
        removed = {
            "outbox": outbox.rowcount,
            "processed_messages": processed.rowcount,
            "link_codes": codes.rowcount,
        }
        await session.commit()

    return removed


async def main():
    logger.info(
        "Reaper started: orders unpaid for %s min are expired, checked every %s s",
        ORDER_TIMEOUT_MINUTES, REAPER_INTERVAL_SECONDS,
    )
    last_cleanup = None
    while True:
        beat()
        try:
            count = await expire_stale_orders()
            if count:
                logger.info("Expired %s stale order(s)", count)

            if last_cleanup is None or time.monotonic() - last_cleanup >= CLEANUP_INTERVAL_SECONDS:
                removed = await cleanup_old_records()
                last_cleanup = time.monotonic()
                if any(removed.values()):
                    logger.info("Cleanup removed %s", removed)
        except Exception:
            logger.exception("Reaper failed, will retry")
        await asyncio.sleep(REAPER_INTERVAL_SECONDS)


if __name__ == "__main__":
    setup_logging("reaper")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass