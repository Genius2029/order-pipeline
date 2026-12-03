import json
import logging

from app.core.logconfig import JsonFormatter, current_fields, log_fields


def make_record(message="hello"):
    return logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)


def test_json_formatter_includes_service_and_bound_fields():
    formatter = JsonFormatter("payment-worker")

    with log_fields(order_id=7, message_id="m1"):
        data = json.loads(formatter.format(make_record("charged")))

    assert data["service"] == "payment-worker"
    assert data["message"] == "charged"
    assert data["order_id"] == 7
    assert data["message_id"] == "m1"


def test_bound_fields_do_not_leak_after_the_block():
    formatter = JsonFormatter("x")

    with log_fields(order_id=7):
        pass

    assert "order_id" not in json.loads(formatter.format(make_record()))


def test_none_values_are_skipped():
    with log_fields(order_id=None):
        assert current_fields() == {}