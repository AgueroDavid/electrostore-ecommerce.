from collections.abc import Callable
import time

from mercadopago.webhook import (
    InvalidWebhookSignatureError,
    SignatureFailureReason,
    WebhookSignatureValidator,
)


class WebhookSignatureError(Exception):
    """Error de validación de la firma de un webhook de Mercado Pago."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _extraer_ts_firma(x_signature: str) -> str | None:
    for part in x_signature.split(","):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        if key.strip().lower() == "ts":
            val = value.strip()
            return val if val else None
    return None


def validate_webhook_signature(
    x_signature: str | None,
    x_request_id: str | None,
    data_id: str | None,
    secret: str,
    tolerance_seconds: int | None = None,
    *,
    now: Callable[[], int] | None = None,
) -> None:
    if not x_signature or not x_request_id:
        raise WebhookSignatureError("missing_headers")

    if not secret:
        raise WebhookSignatureError("missing_secret")

    normalized_data_id = data_id.lower() if data_id else None

    # Validamos primero el HMAC con el ts original del manifest (sin tolerance_seconds en el SDK
    # porque el SDK 3.7.0 multiplica ts * 1000 asumiendo siempre segundos).
    try:
        WebhookSignatureValidator.validate(
            x_signature,
            x_request_id,
            normalized_data_id,
            secret,
            tolerance_seconds=None,
        )
    except InvalidWebhookSignatureError as exc:
        raise WebhookSignatureError(str(exc.reason)) from exc

    if tolerance_seconds is not None:
        ts_raw = _extraer_ts_firma(x_signature)
        if not ts_raw or not ts_raw.isdigit():
            raise WebhookSignatureError(str(SignatureFailureReason.MISSING_TIMESTAMP))
        ts_int = int(ts_raw)
        # Soporta tanto ts en segundos (10 dígitos) como en milisegundos (>= 13 dígitos)
        ts_ms = ts_int if len(ts_raw) >= 13 else ts_int * 1000
        now_ms = int(now()) if now is not None else int(time.time() * 1000)
        if abs(now_ms - ts_ms) > tolerance_seconds * 1000:
            raise WebhookSignatureError(
                str(SignatureFailureReason.TIMESTAMP_OUT_OF_TOLERANCE)
            )
