from datetime import timedelta

from core.config import settings
from models.payment import PaymentStatus
from services.payments import ALLOWED_TRANSITIONS, WEBHOOK_EVENTS
from services.webhooks import retry_delay


def test_terminal_states_have_no_transitions():
    assert ALLOWED_TRANSITIONS[PaymentStatus.FAILED] == set()
    assert ALLOWED_TRANSITIONS[PaymentStatus.CANCELED] == set()
    assert ALLOWED_TRANSITIONS[PaymentStatus.REFUNDED] == set()


def test_expected_transitions_exist():
    assert PaymentStatus.REQUIRES_ACTION in ALLOWED_TRANSITIONS[PaymentStatus.CREATED]
    assert PaymentStatus.SUCCEEDED in ALLOWED_TRANSITIONS[PaymentStatus.REQUIRES_ACTION]
    assert (
        PaymentStatus.AUTHORIZED in ALLOWED_TRANSITIONS[PaymentStatus.REQUIRES_ACTION]
    )
    assert (
        PaymentStatus.PARTIALLY_REFUNDED in ALLOWED_TRANSITIONS[PaymentStatus.SUCCEEDED]
    )
    assert (
        PaymentStatus.REFUNDED in ALLOWED_TRANSITIONS[PaymentStatus.PARTIALLY_REFUNDED]
    )
    # Нельзя вернуть терминальный статус в активный
    assert (
        PaymentStatus.REQUIRES_ACTION
        not in ALLOWED_TRANSITIONS[PaymentStatus.SUCCEEDED]
    )
    assert PaymentStatus.SUCCEEDED not in ALLOWED_TRANSITIONS[PaymentStatus.FAILED]


def test_webhook_event_mapping():
    assert WEBHOOK_EVENTS[PaymentStatus.SUCCEEDED] == "payment.succeeded"
    assert WEBHOOK_EVENTS[PaymentStatus.FAILED] == "payment.failed"
    assert WEBHOOK_EVENTS[PaymentStatus.CANCELED] == "payment.canceled"


def test_retry_delay_grows_exponentially():
    base = max(settings.webhook_retry_base_seconds, 1)
    assert retry_delay(1) == timedelta(seconds=base)
    assert retry_delay(2) == timedelta(seconds=base * 2)
    assert retry_delay(3) == timedelta(seconds=base * 4)
    assert retry_delay(0) == timedelta(seconds=base)
