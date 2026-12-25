import hashlib
import hmac
import time
import unittest

from app.security.webhook_signature import (
    WebhookSignatureError,
    validate_webhook_signature,
)


class WebhookSignatureTests(unittest.TestCase):
    secret = "test-secret"
    request_id = "bb56a2f1-6aae-46ac-982e-9dcd3581d08e"
    data_id = "123456"

    def build_signature(self, data_id: str, timestamp: int | None = None) -> tuple[str, int]:
        ts = timestamp or int(time.time())
        manifest = f"id:{data_id.lower()};request-id:{self.request_id};ts:{ts};"
        digest = hmac.new(
            self.secret.encode("utf-8"),
            manifest.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"ts={ts},v1={digest}", ts

    def test_valid_signature(self):
        signature, _ = self.build_signature(self.data_id)
        validate_webhook_signature(
            signature,
            self.request_id,
            self.data_id,
            self.secret,
        )

    def test_alphanumeric_data_id_is_lowercased(self):
        data_id = "ORD01JQ4S4KY8HWQ6NA5PXB65B3D3"
        signature, _ = self.build_signature(data_id)
        validate_webhook_signature(
            signature,
            self.request_id,
            data_id,
            self.secret,
        )

    def test_missing_headers_are_rejected(self):
        with self.assertRaises(WebhookSignatureError) as context:
            validate_webhook_signature(None, self.request_id, self.data_id, self.secret)
        self.assertEqual(context.exception.reason, "missing_headers")

    def test_invalid_signature_is_rejected(self):
        signature, ts = self.build_signature(self.data_id)
        tampered = signature.replace("v1=", "v1=0")

        with self.assertRaises(WebhookSignatureError):
            validate_webhook_signature(
                tampered,
                self.request_id,
                self.data_id,
                self.secret,
            )

    def test_missing_secret_is_rejected(self):
        signature, _ = self.build_signature(self.data_id)
        with self.assertRaises(WebhookSignatureError) as context:
            validate_webhook_signature(
                signature,
                self.request_id,
                self.data_id,
                "",
            )
        self.assertEqual(context.exception.reason, "missing_secret")

    def test_timestamp_tolerance(self):
        old_timestamp = int(time.time()) - 120
        signature, _ = self.build_signature(self.data_id, old_timestamp)

        with self.assertRaises(WebhookSignatureError):
            validate_webhook_signature(
                signature,
                self.request_id,
                self.data_id,
                self.secret,
                tolerance_seconds=5,
            )

    def test_timestamp_in_milliseconds_within_and_outside_tolerance(self):
        now_ms = int(time.time() * 1000)
        sig_ok, _ = self.build_signature(self.data_id, now_ms - 5_000)
        validate_webhook_signature(
            sig_ok,
            self.request_id,
            self.data_id,
            self.secret,
            tolerance_seconds=300,
            now=lambda: now_ms,
        )

        sig_old, _ = self.build_signature(self.data_id, now_ms - 400_000)
        with self.assertRaises(WebhookSignatureError):
            validate_webhook_signature(
                sig_old,
                self.request_id,
                self.data_id,
                self.secret,
                tolerance_seconds=300,
                now=lambda: now_ms,
            )


if __name__ == "__main__":
    unittest.main()
