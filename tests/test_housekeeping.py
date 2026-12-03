from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.outbox_event import OutboxEvent
from app.models.processed_message import ProcessedMessage
from app.models.telegram_link_code import TelegramLinkCode
from app.workers.reaper import cleanup_old_records


def days_ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


async def add_outbox(engine, published_at):
    async with AsyncSession(engine) as session:
        event = OutboxEvent(
            routing_key="order.created", payload={"order_id": 1}, published_at=published_at
        )
        session.add(event)
        await session.flush()
        event_id = event.id
        await session.commit()
    return event_id


async def test_old_published_events_deleted_but_unpublished_kept(engine):
    old_published = await add_outbox(engine, days_ago(10))
    never_published = await add_outbox(engine, None)         # застрявшее, но живое событие
    recent_published = await add_outbox(engine, days_ago(1))

    removed = await cleanup_old_records(db_engine=engine, outbox_days=7)

    assert removed["outbox"] == 1
    async with AsyncSession(engine) as session:
        remaining = set((await session.execute(select(OutboxEvent.id))).scalars().all())
    assert remaining == {never_published, recent_published}
    assert old_published not in remaining


async def test_old_processed_messages_are_deleted(engine):
    async with AsyncSession(engine) as session:
        session.add(ProcessedMessage(consumer="stock", message_id="old", processed_at=days_ago(40)))
        session.add(ProcessedMessage(consumer="stock", message_id="new", processed_at=days_ago(1)))
        await session.commit()

    await cleanup_old_records(db_engine=engine, processed_days=30)

    async with AsyncSession(engine) as session:
        remaining = set((await session.execute(select(ProcessedMessage.message_id))).scalars().all())
    assert remaining == {"new"}


async def test_expired_link_codes_are_deleted(engine, make_order):
    user_id, _ = await make_order()
    async with AsyncSession(engine) as session:
        session.add(TelegramLinkCode(
            code="expired", user_id=user_id,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        session.add(TelegramLinkCode(
            code="valid", user_id=user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
        await session.commit()

    await cleanup_old_records(db_engine=engine)

    async with AsyncSession(engine) as session:
        remaining = set((await session.execute(select(TelegramLinkCode.code))).scalars().all())
    assert remaining == {"valid"}