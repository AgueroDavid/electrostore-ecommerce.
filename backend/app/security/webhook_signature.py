from mercadopago.webhook import (
    InvalidWebhookSignatureError,
    WebhookSignatureValidator,
)


class WebhookSignatureError(Exception):
    """Error de validación de la firma de un webhook de Mercado Pago."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def validate_webhook_signature(
    x_signature: str | None,
    x_request_id: str | None,
    data_id: str | None,
    secret: str,
    tolerance_seconds: int | None = None,
) -> None:
    if not x_signature or not x_request_id:
        raise WebhookSignatureError("missing_headers")

    if not secret:
        raise WebhookSignatureError("missing_secret")

    normalized_data_id = data_id.lower() if data_id else None

    try:
        WebhookSignatureValidator.validate(
            x_signature,
            x_request_id,
            normalized_data_id,
            secret,
            tolerance_seconds=tolerance_seconds,
        )
    except InvalidWebhookSignatureError as exc:
        raise WebhookSignatureError(str(exc.reason)) from exc
