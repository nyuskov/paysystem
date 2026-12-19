import time

import pytest

from core.security import (
    generate_api_key,
    generate_webhook_secret,
    hash_api_key,
    hmac_sha256_hex,
    sign_webhook_payload,
    verify_hmac_sha256,
    verify_webhook_signature,
)


def test_generate_api_key_live_and_test():
    live_key, live_prefix, live_hash = generate_api_key(livemode=True)
    test_key, test_prefix, test_hash = generate_api_key(livemode=False)

    assert live_key.startswith("sk_live_")
    assert test_key.startswith("sk_test_")
    assert live_key != test_key
    assert live_hash != test_hash
    assert live_key.startswith(live_prefix)
    assert test_key.startswith(test_prefix)
    assert live_hash == hash_api_key(live_key)
    assert test_hash == hash_api_key(test_key)


def test_generate_webhook_secret_prefix():
    secret = generate_webhook_secret()
    assert secret.startswith("whsec_")
    assert len(secret) > 40


def test_webhook_signature_roundtrip_and_tamper():
    secret = "whsec_test_secret"
    body = b'{"event":"payment.succeeded"}'
    timestamp = int(time.time())

    header = sign_webhook_payload(secret, timestamp, body)

    assert header.startswith(f"t={timestamp},v1=")
    assert verify_webhook_signature(secret, header, body) is True
    assert verify_webhook_signature("other", header, body) is False
    assert verify_webhook_signature(secret, header, body + b" ") is False


def test_webhook_signature_rejects_old_timestamp_and_bad_format():
    secret = "whsec_test_secret"
    body = b"{}"
    old_timestamp = int(time.time()) - 3600
    header = sign_webhook_payload(secret, old_timestamp, body)

    assert verify_webhook_signature(secret, header, body, tolerance_seconds=60) is False
    assert verify_webhook_signature(secret, "garbage", body) is False
    assert verify_webhook_signature(secret, "t=abc,v1=123", body) is False


@pytest.mark.parametrize("prefix", ["", "sha256="])
def test_hmac_sha256_helpers(prefix):
    secret = "provider-secret"
    body = b'{"type":"payment.succeeded"}'
    signature = prefix + hmac_sha256_hex(secret, body)

    assert verify_hmac_sha256(secret, body, signature) is True
    assert verify_hmac_sha256(secret, body + b"x", signature) is False
    assert verify_hmac_sha256("other-secret", body, signature) is False
