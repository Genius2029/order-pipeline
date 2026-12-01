from app.core.messaging import QUEUES


def test_expired_event_reaches_stock_and_notifications_only():
    assert "order.expired" in QUEUES["stock.order_failed"]
    assert "order.expired" in QUEUES["notification.order_events"]
    assert "order.expired" not in QUEUES["payment.order_created"]