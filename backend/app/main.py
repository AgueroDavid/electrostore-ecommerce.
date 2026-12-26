import os
import re
import sys
import html
import math
import json
import hmac
import hashlib
import shutil
import threading
import time
import uuid
import logging
import asyncio
import unicodedata
import openpyxl
import pandas as pd
import mercadopago
from mercadopago.config import RequestOptions
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import List, Literal
from urllib.parse import urlencode, urlparse

from dotenv import load_dotenv
from fpdf import FPDF

from fastapi import FastAPI, Depends, HTTPException, status, Request, BackgroundTasks, UploadFile, File, Form, Header, Query
from starlette.datastructures import Headers
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi.responses import JSONResponse, StreamingResponse, RedirectResponse, Response

from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from pydantic import BaseModel, Field, SecretStr, field_validator
from fastapi_mail import FastMail, MessageSchema, MessageType, ConnectionConfig

from sqlalchemy import CheckConstraint, Column, Index, Integer, String, Numeric, Boolean, DateTime, ForeignKey, delete, func, select, desc, Text, text, update, or_, JSON
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, relationship, Mapped, mapped_column, joinedload, selectinload

from app.core.config import es_public_api_url_valida, get_settings, validar_secretos_produccion
from app.db.session import Base, engine, get_db, SessionLocal
from app.security.admin_auth import (
    ADMIN_SESSION_COOKIE_NAME,
    MUTATING_HTTP_METHODS,
    crear_admin_session_cookie,
    resolver_atributos_cookie,
    revocar_admin_session_cookie,
    validar_admin_session_cookie,
    validar_origen_csrf,
)
from app.security.file_validation import (
    leer_y_validar_imagen_async,
    leer_y_validar_imagen_sync,
    leer_y_validar_xlsx,
    resolver_ruta_borrado_imagen_local,
    validar_ruta_static_segura,
)
from app.security.webhook_signature import (
    WebhookSignatureError,
    validate_webhook_signature,
)

from app.andreani import cotizar_envio
from app.comprobante_pdf import (
    ALICUOTAS_IVA_PERMITIDAS,
    DEFAULT_ALICUOTA_IVA,
    ESTADOS_COMPROBANTE_HABILITADOS,
    SELLO_ANULADO_REEMBOLSADO,
    _pdf_text,
    calcular_precio_sin_impuestos,
    construir_url_comprobante_cliente,
    generar_comprobante_pdf_bytes,
    generar_comprobante_token,
    generar_retorno_token,
    validar_comprobante_token,
    validar_retorno_token,
)

from apscheduler.schedulers.asyncio import AsyncIOScheduler

RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "200/minute").strip() or "200/minute"
RATE_LIMIT_STORAGE_URI = (
    (get_settings().rate_limit_storage_uri or "").strip() or "memory://"
)
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[RATE_LIMIT_DEFAULT],
    storage_uri=RATE_LIMIT_STORAGE_URI,
)


# Carga variables
load_dotenv()

logger = logging.getLogger(__name__)
_LOG_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")


def _sanitize_log_value(value: object, max_len: int = 120) -> str:
    """Elimina CR/LF y caracteres de control y acota longitud para prevenir Log Injection."""
    limpio = _LOG_CONTROL_CHARS_RE.sub(" ", "" if value is None else str(value)).strip()
    if len(limpio) > max_len:
        return limpio[:max_len] + "..."
    return limpio


def _client_ip_segura(request: Request) -> str:
    return _sanitize_log_value(get_remote_address(request), max_len=64)


def _obtener_admin_token() -> str:
    """Obtiene el ADMIN_TOKEN activo desde get_settings()."""
    token_obj = get_settings().admin_token
    return token_obj.get_secret_value().strip() if token_obj else ""


def _es_admin_autenticado(
    request: Request,
    x_admin_token: str | None = None,
) -> bool:
    token_real = _obtener_admin_token()
    if not token_real:
        return False

    if x_admin_token and hmac.compare_digest(x_admin_token, token_real):
        return True

    session_cookie = request.cookies.get(ADMIN_SESSION_COOKIE_NAME)
    return bool(
        session_cookie and validar_admin_session_cookie(session_cookie, token_real)
    )


def verificar_admin(
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    token_real = _obtener_admin_token()
    if not token_real:
        logger.warning(
            "security.admin_auth_failed reason=missing_server_token method=%s path=%s ip=%s",
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
        raise HTTPException(status_code=401, detail="No autorizado")

    if x_admin_token and hmac.compare_digest(x_admin_token, token_real):
        return

    session_cookie = request.cookies.get(ADMIN_SESSION_COOKIE_NAME)
    if session_cookie and validar_admin_session_cookie(session_cookie, token_real):
        if request.method.upper() in MUTATING_HTTP_METHODS:
            if not validar_origen_csrf(request, _cors_origins):
                logger.warning(
                    "security.admin_csrf_rejected method=%s path=%s ip=%s",
                    _sanitize_log_value(request.method, 16),
                    _sanitize_log_value(request.url.path),
                    _client_ip_segura(request),
                )
                raise HTTPException(
                    status_code=403,
                    detail="Origen de solicitud no permitido (CSRF).",
                )
        return

    logger.warning(
        "security.admin_auth_failed reason=invalid_credentials method=%s path=%s ip=%s",
        _sanitize_log_value(request.method, 16),
        _sanitize_log_value(request.url.path),
        _client_ip_segura(request),
    )
    raise HTTPException(status_code=401, detail="No autorizado")


MP_PREFERENCE_TIMEOUT_SECONDS = 10.0
MP_PREFERENCE_MAX_RETRIES = 1
MP_PAYMENT_TIMEOUT_SECONDS = 6.0
MP_PAYMENT_MAX_RETRIES = 1
MP_REFUND_TIMEOUT_SECONDS = 10.0
MP_REFUND_MAX_RETRIES = 1


def _mp_request_options(
    *,
    timeout_s: float,
    max_retries: int,
    idempotency_key: str | None = None,
) -> RequestOptions:
    custom_headers = (
        {"x-idempotency-key": idempotency_key}
        if idempotency_key
        else None
    )
    return RequestOptions(
        connection_timeout=float(timeout_s),
        max_retries=int(max_retries),
        custom_headers=custom_headers,
    )


mp_token_obj = get_settings().mercadopago_access_token
mp_access_token = mp_token_obj.get_secret_value().strip() if mp_token_obj else ""
_mp_sdk_default_instance = mercadopago.SDK(
    mp_access_token,
    request_options=_mp_request_options(
        timeout_s=MP_PREFERENCE_TIMEOUT_SECONDS,
        max_retries=MP_PREFERENCE_MAX_RETRIES,
    ),
)
mp_sdk = _mp_sdk_default_instance
_mp_sdk_cached_token = mp_access_token


def _obtener_mp_access_token() -> str:
    """Obtiene el Access Token vigente de Mercado Pago permitiendo rotación vía get_settings()."""
    token_obj = get_settings().mercadopago_access_token
    token_settings = token_obj.get_secret_value().strip() if token_obj else ""
    if token_settings:
        return token_settings
    return (mp_access_token or "").strip()


def _obtener_mp_sdk() -> mercadopago.SDK:
    """Devuelve el cliente SDK de Mercado Pago sincronizado con el token vigente (compatible con mocks en tests)."""
    global _mp_sdk_default_instance, _mp_sdk_cached_token, mp_sdk
    if mp_sdk is not _mp_sdk_default_instance:
        return mp_sdk
    token_actual = _obtener_mp_access_token()
    if token_actual != _mp_sdk_cached_token:
        _mp_sdk_default_instance = mercadopago.SDK(
            token_actual,
            request_options=_mp_request_options(
                timeout_s=MP_PREFERENCE_TIMEOUT_SECONDS,
                max_retries=MP_PREFERENCE_MAX_RETRIES,
            ),
        )
        mp_sdk = _mp_sdk_default_instance
        _mp_sdk_cached_token = token_actual
    return mp_sdk

# Configuración de email desde variables de entorno
EMAIL_SENDER = os.getenv("SMTP_USERNAME", "")
EMAIL_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("SMTP_PORT", "587"))
EMAIL_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
ALERT_EMAIL_RECEIVER = os.getenv("ALERT_EMAIL_RECEIVER", "")
LOW_STOCK_THRESHOLD = int(os.getenv("LOW_STOCK_THRESHOLD", "5"))
ORDEN_PENDIENTE_TTL_MINUTOS = int(os.getenv("ORDEN_PENDIENTE_TTL_MINUTOS", "30"))
ORDEN_PENDIENTE_GRACE_MINUTOS = int(os.getenv("ORDEN_PENDIENTE_GRACE_MINUTOS", "5"))
WEBHOOK_EVENTOS_RETENCION_DIAS = int(os.getenv("WEBHOOK_EVENTOS_RETENCION_DIAS", "90"))

_MP_ALLOWED_TLDS = ("com", "com.ar", "com.br", "com.mx", "com.co", "com.pe", "com.uy", "cl")

_AR_AREA_CODES_3 = frozenset({
    "220", "221", "223", "230", "236", "237", "249", "260", "261", "263",
    "264", "266", "280", "291", "294", "297", "298", "299", "341", "342",
    "343", "345", "348", "351", "353", "358", "362", "364", "370", "376",
    "379", "380", "381", "383", "385", "387", "388",
})


def _mapear_categoria_mp(categoria_nombre: str | None) -> str:
    """Mapea categorías de ElectroStore a category_id oficiales de Mercado Pago (fallback: electronics)."""
    if not categoria_nombre:
        return "electronics"
    norm = (
        unicodedata.normalize("NFKD", str(categoria_nombre))
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
        .strip()
    )
    if any(
        k in norm
        for k in (
            "notebook", "laptop", "comput", "pc", "hardware", "componente",
            "monitor", "periferico", "teclado", "mouse", "almacenamiento",
            "disco", "ssd", "memoria", "ram", "procesador", "placa",
            "fuente", "gabinete", "impresora", "redes", "router",
        )
    ):
        return "computing"
    if any(k in norm for k in ("celular", "smartphone", "telefon", "tablet")):
        return "phones"
    if any(k in norm for k in ("gaming", "gamer", "consola", "videojuego", "playstation", "xbox", "nintendo")):
        return "games"
    if any(k in norm for k in ("hogar", "electrodomestic", "cocina", "climatizacion", "heladera", "lavarropa")):
        return "home"
    return "electronics"


def _resolver_picture_url_mp(imagen_url: str | None, public_api_url: str) -> str | None:
    """Resuelve una picture_url HTTPS pública válida para Mercado Pago, o None si no es elegible."""
    if not isinstance(imagen_url, str) or not imagen_url.strip():
        return None
    raw = imagen_url.strip()
    if raw.startswith("/"):
        candidate = f"{public_api_url.rstrip('/')}{raw}"
    else:
        candidate = raw
    if _LOG_CONTROL_CHARS_RE.search(candidate):
        return None
    try:
        parsed = urlparse(candidate)
    except Exception:
        return None
    host = (parsed.hostname or "").strip().lower()
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username
        or parsed.password
        or host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
        or host.endswith(".local")
    ):
        return None
    return candidate


def _parsear_telefono_argentino_mp(telefono_raw: str | None) -> dict[str, str] | None:
    """Separa area_code y number para teléfonos argentinos; ante ambigüedad devuelve solo number."""
    if not telefono_raw:
        return None
    digits = "".join(filter(str.isdigit, str(telefono_raw)))
    if not digits:
        return None

    # Limpiar prefijo internacional +54 / 549
    if digits.startswith("549") and len(digits) >= 13:
        digits = digits[3:]
    elif digits.startswith("54") and len(digits) >= 12:
        digits = digits[2:]

    # Limpiar 0 interurbano inicial
    if digits.startswith("0") and len(digits) >= 11:
        digits = digits[1:]

    # Formato doméstico con 15 intercalado (12 dígitos)
    if len(digits) == 12:
        if digits.startswith("1115"):
            return {"area_code": "11", "number": digits[4:]}
        if digits[:3] in _AR_AREA_CODES_3 and digits[3:5] == "15":
            return {"area_code": digits[:3], "number": digits[5:]}
        if digits[0] in ("2", "3") and digits[4:6] == "15":
            return {"area_code": digits[:4], "number": digits[6:]}

    # Formato estándar nacional argentino (10 dígitos: área + abonado)
    if len(digits) == 10:
        if digits.startswith("11"):
            return {"area_code": "11", "number": digits[2:]}
        if digits[:3] in _AR_AREA_CODES_3:
            return {"area_code": digits[:3], "number": digits[3:]}
        if digits[0] in ("2", "3"):
            return {"area_code": digits[:4], "number": digits[4:]}

    # Formato ambiguo o no estándar: no inventar area_code
    return {"number": digits}


def _es_init_point_mercadopago_valido(raw_url: object) -> bool:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return False
    if _LOG_CONTROL_CHARS_RE.search(raw_url):
        return False
    try:
        parsed = urlparse(raw_url)
    except Exception:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username or parsed.password or parsed.port is not None:
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    return any(
        host == f"mercadopago.{tld}" or host.endswith(f".mercadopago.{tld}")
        for tld in _MP_ALLOWED_TLDS
    )

conf = ConnectionConfig(
    MAIL_USERNAME=EMAIL_SENDER,
    MAIL_PASSWORD=SecretStr(EMAIL_PASSWORD) if EMAIL_PASSWORD else SecretStr(""),
    MAIL_FROM=EMAIL_SENDER,
    MAIL_PORT=EMAIL_PORT,
    MAIL_SERVER=EMAIL_SERVER,
    MAIL_STARTTLS=EMAIL_USE_TLS,
    MAIL_SSL_TLS=not EMAIL_USE_TLS,
    USE_CREDENTIALS=True,
    VALIDATE_CERTS=True
)
fm = FastMail(conf)


_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")


def _esc(valor) -> str:
    """Escapa texto controlado por usuarios/productos antes de interpolarlo en correos HTML."""
    return html.escape("" if valor is None else str(valor), quote=True)


def _sanitizar_asunto_email(valor) -> str:
    """Elimina caracteres de control (CR, LF, NUL, etc.) en cabeceras Subject de SMTP."""
    return _CONTROL_CHARS_RE.sub(" ", "" if valor is None else str(valor)).strip()


def _escapar_patron_like(valor: str) -> str:
    """Escapa comodines de SQL LIKE (\\, %, _) para tratar la búsqueda como texto literal."""
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _render_email_html(titulo: str, gradiente: str, contenido_html: str, pie: str) -> str:
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #1f2937; max-width: 600px; margin: 0 auto; padding: 24px;">
        <div style="background: linear-gradient(135deg, {gradiente}); border-radius: 12px 12px 0 0; padding: 24px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-weight: 700;">{titulo}</h1>
        </div>

        <div style="background: white; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 12px 12px; padding: 24px;">
            {contenido_html}

            <div style="text-align: center; margin-top: 32px; padding-top: 24px; border-top: 1px solid #e5e7eb;">
                <p style="margin: 0; color: #9ca3af; font-size: 14px;">{pie}</p>
                <p style="margin: 8px 0 0 0; color: #9ca3af; font-size: 12px;">Este es un correo automático, no responda a este mensaje.</p>
            </div>
        </div>
    </body>
    </html>
    """


async def enviar_alerta_venta(detalles_venta: dict):
    email_receiver = ALERT_EMAIL_RECEIVER
    if not email_receiver:
        return

    orden_id = detalles_venta.get('orden_id')
    total = detalles_venta.get('total', 0)
    tipo_envio = detalles_venta.get('tipo_envio', 'retiro_local')
    items = detalles_venta.get('items', [])
    cliente = detalles_venta.get('cliente', {})
    direccion_envio = detalles_venta.get('direccion_envio', {})

    items_html = ""
    for item in items:
        items_html += f"""
        <tr style="border-bottom: 1px solid #e5e7eb;">
            <td style="padding: 12px; text-align: center;">{int(item.get('cantidad', 0))}</td>
            <td style="padding: 12px;">{_esc(item.get('producto_nombre', 'Producto'))}</td>
            <td style="padding: 12px; text-align: right;">${float(item.get('precio_unitario', 0)):,.2f}</td>
            <td style="padding: 12px; text-align: right;">${float(item.get('cantidad', 0)) * float(item.get('precio_unitario', 0)):,.2f}</td>
        </tr>
        """

    cliente_html = ""
    if cliente.get('nombre'):
        cliente_html = f"""
        <div style="margin-top: 24px; padding: 16px; background-color: #f3f4f6; border-radius: 8px;">
            <h3 style="margin: 0 0 12px 0; color: #374151; font-size: 16px;">Datos del Cliente</h3>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Nombre:</strong> {_esc(cliente.get('nombre', ''))} {_esc(cliente.get('apellido', ''))}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Email:</strong> {_esc(cliente.get('email', 'No proporcionado'))}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Teléfono:</strong> {_esc(cliente.get('telefono', 'No proporcionado'))}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Dirección:</strong> {_esc(cliente.get('direccion', 'No proporcionada'))}</p>
        </div>
        """

    # Bloque de dirección de entrega para envíos a domicilio
    direccion_entrega_html = ""
    if tipo_envio == 'envio_domicilio' and direccion_envio:
        try:
            dir_data = json.loads(direccion_envio) if isinstance(direccion_envio, str) else direccion_envio
            piso_html = (' ' + _esc(dir_data.get('piso'))) if dir_data.get('piso') else ''
            indicaciones_html = (
                f"<p style=\"margin: 4px 0; color: #047857;\"><strong>Indicaciones:</strong> {_esc(dir_data.get('indicaciones'))}</p>"
                if dir_data.get('indicaciones')
                else ''
            )
            direccion_entrega_html = f"""
            <div style="margin-top: 24px; padding: 16px; background-color: #ecfdf5; border-radius: 8px; border: 1px solid #a7f3d0;">
                <h3 style="margin: 0 0 12px 0; color: #065f46; font-size: 16px;">📦 Dirección de Entrega</h3>
                <p style="margin: 4px 0; color: #047857;"><strong>Destinatario:</strong> {_esc(dir_data.get('nombre_destinatario', ''))}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>DNI:</strong> {_esc(dir_data.get('dni_destinatario', ''))}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Teléfono:</strong> {_esc(dir_data.get('telefono_destinatario', ''))}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Calle:</strong> {_esc(dir_data.get('calle', ''))} {_esc(dir_data.get('numero', ''))}{piso_html}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Localidad:</strong> {_esc(dir_data.get('localidad', ''))}, {_esc(dir_data.get('provincia', ''))}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Código Postal:</strong> {_esc(dir_data.get('codigo_postal', ''))}</p>
                {indicaciones_html}
            </div>
            """
        except Exception:
            direccion_entrega_html = ""

    contenido_html = f"""
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px;">
                <div style="background: #f9fafb; padding: 16px; border-radius: 8px;">
                    <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Orden ID</p>
                    <p style="margin: 4px 0 0 0; color: #111827; font-size: 20px; font-weight: 700;">#{_esc(orden_id)}</p>
                </div>
                <div style="background: #f9fafb; padding: 16px; border-radius: 8px;">
                    <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Total</p>
                    <p style="margin: 4px 0 0 0; color: #059669; font-size: 24px; font-weight: 700;">${float(total):,.2f}</p>
                </div>
            </div>

            <div style="background: #f9fafb; padding: 16px; border-radius: 8px; margin-bottom: 24px;">
                <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Tipo de Envío</p>
                <p style="margin: 4px 0 0 0; color: #111827; font-weight: 600;">{_esc(str(tipo_envio).replace('_', ' ').title())}</p>
            </div>

            {direccion_entrega_html}

            <h3 style="color: #374151; font-size: 16px; margin: 0 0 12px 0; border-bottom: 2px solid #e5e7eb; padding-bottom: 8px;">Productos</h3>

            <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Cant.</th>
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Producto</th>
                        <th style="padding: 12px; text-align: right; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Precio</th>
                        <th style="padding: 12px; text-align: right; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Subtotal</th>
                    </tr>
                </thead>
                <tbody>
                    {items_html}
                </tbody>
            </table>

            {cliente_html}
    """

    mensaje_html = _render_email_html(
        "¡Nueva Venta Registrada! 🎉",
        "#1e40af 0%, #3b82f6 100%",
        contenido_html,
        "ElectroStore - Sistema de E-commerce",
    )

    message = MessageSchema(
        subject=f"Nueva venta #{orden_id} - ElectroStore",
        recipients=[email_receiver],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html
    )
    try:
        await fm.send_message(message)
    except Exception:
        logger.exception("Error SMTP enviando alerta de nueva venta para orden %s", orden_id)


async def enviar_alerta_stock_bajo(producto_id: int, producto_nombre: str, stock_actual: int):
    """
    Envía correo de alerta cuando el stock de un producto cae por debajo del umbral.
    Se ejecuta en background para no bloquear la respuesta HTTP.
    """
    if not ALERT_EMAIL_RECEIVER:
        return

    contenido_html = f"""
            <div style="background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 16px; margin-bottom: 24px;">
                <p style="margin: 0; color: #991b1b; font-size: 14px; font-weight: 600;">
                    El siguiente producto ha caído por debajo del umbral de stock mínimo ({LOW_STOCK_THRESHOLD} unidades).
                </p>
            </div>

            <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Producto</th>
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">ID</th>
                        <th style="padding: 12px; text-align: right; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 2px solid #e5e7eb;">Stock Actual</th>
                    </tr>
                </thead>
                <tbody>
                    <tr style="background: #fffbeb; border: 1px solid #fde68a;">
                        <td style="padding: 12px; font-weight: 600; color: #92400e;">{_esc(producto_nombre)}</td>
                        <td style="padding: 12px; text-align: center; font-family: monospace; color: #92400e;">#{producto_id}</td>
                        <td style="padding: 12px; text-align: right; font-weight: 700; color: #dc2626; font-size: 18px;">{stock_actual} unidades</td>
                    </tr>
                </tbody>
            </table>
    """

    mensaje_html = _render_email_html(
        "⚠️ Alerta de Stock Bajo",
        "#dc2626 0%, #ef4444 100%",
        contenido_html,
        "ElectroStore - Sistema de Alertas Automáticas",
    )

    asunto_stock_bajo = _sanitizar_asunto_email(
        f"⚠️ Alerta Stock Bajo: {producto_nombre} (ID: {producto_id}) - ElectroStore"
    )
    message = MessageSchema(
        subject=asunto_stock_bajo,
        recipients=[ALERT_EMAIL_RECEIVER],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html
    )
    try:
        await fm.send_message(message)
    except Exception:
        logger.exception("Error SMTP enviando alerta de stock bajo para producto %s", producto_id)


async def enviar_alerta_stock_agotado(producto_id: int, producto_nombre: str):
    """
    Envía correo de alerta crítica cuando el stock llega exactamente a 0.
    """
    if not ALERT_EMAIL_RECEIVER:
        return

    contenido_html = f"""
            <div style="background: #111827; border: 2px solid #000000; border-radius: 8px; padding: 16px; margin-bottom: 24px;">
                <p style="margin: 0; color: #f87171; font-size: 16px; font-weight: 700; text-align: center;">
                    🛑 ¡PRODUCTO TOTALMENTE AGOTADO! 🛑
                </p>
                <p style="margin: 8px 0 0 0; color: #d1d5db; font-size: 14px; text-align: center;">
                    El stock ha llegado a cero. El producto permanecerá oculto en el catálogo público hasta que se reponga el stock (permanece activo en el panel de administración).
                </p>
            </div>

            <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase; border-bottom: 2px solid #e5e7eb;">Producto</th>
                        <th style="padding: 12px; text-align: center; color: #6b7280; font-size: 12px; text-transform: uppercase; border-bottom: 2px solid #e5e7eb;">ID</th>
                    </tr>
                </thead>
                <tbody>
                    <tr style="background: #fef2f2; border: 1px solid #fca5a5;">
                        <td style="padding: 12px; font-weight: 600; color: #991b1b;">{_esc(producto_nombre)}</td>
                        <td style="padding: 12px; text-align: center; font-family: monospace; color: #991b1b; font-weight: bold;">#{producto_id}</td>
                    </tr>
                </tbody>
            </table>
    """

    mensaje_html = _render_email_html(
        "🛑 Producto Agotado",
        "#000000 0%, #374151 100%",
        contenido_html,
        "ElectroStore - Sistema de Seguridad y Alertas",
    )

    asunto_agotado = _sanitizar_asunto_email(
        f"🛑 AGOTADO: {producto_nombre} (ID: {producto_id}) - ElectroStore"
    )
    message = MessageSchema(
        subject=asunto_agotado,
        recipients=[ALERT_EMAIL_RECEIVER],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html
    )
    try:
        await fm.send_message(message)
    except Exception:
        logger.exception("Error SMTP enviando alerta de stock agotado para producto %s", producto_id)


async def enviar_alerta_evento_pago_admin(
    orden_id: int,
    payment_id: str,
    evento: str,
    detalle: str,
):
    """Notifica al administrador eventos críticos de pago (disputas, contracargos, reembolsos parciales o post-despacho)."""
    if not ALERT_EMAIL_RECEIVER:
        return

    contenido_html = f"""
            <div style="background: #fef2f2; border: 1px solid #fca5a5; border-radius: 8px; padding: 16px; margin-bottom: 20px;">
                <p style="margin: 0; color: #991b1b; font-size: 15px; font-weight: 700;">
                    Evento crítico de Mercado Pago: {_esc(evento)}
                </p>
                <p style="margin: 8px 0 0 0; color: #7f1d1d; font-size: 14px;">
                    {_esc(detalle)}
                </p>
            </div>
            <p style="margin: 4px 0; color: #374151;"><strong>Orden ID:</strong> #{_esc(orden_id)}</p>
            <p style="margin: 4px 0; color: #374151;"><strong>Payment ID:</strong> {_esc(payment_id)}</p>
    """
    mensaje_html = _render_email_html(
        "⚠️ Alerta de Pago / Disputa",
        "#b91c1c 0%, #ef4444 100%",
        contenido_html,
        "ElectroStore - Monitoreo de Pagos Mercado Pago",
    )
    asunto = _sanitizar_asunto_email(
        f"⚠️ Alerta MP ({evento}) - Orden #{orden_id} - ElectroStore"
    )
    message = MessageSchema(
        subject=asunto,
        recipients=[ALERT_EMAIL_RECEIVER],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html,
    )
    try:
        await fm.send_message(message)
    except Exception:
        logger.exception(
            "Error SMTP enviando alerta de evento de pago (%s) para orden %s",
            evento,
            orden_id,
        )


async def enviar_comprobante_email(
    orden_id: int,
    destinatario: str,
    nombre_cliente: str,
    estado_orden: str,
    total: float,
    pdf_bytes: bytes,
    *,
    es_reembolso: bool = False,
) -> bool:
    """Envía por SMTP el comprobante interno A4 en PDF adjunto + enlace firmado (RN-18)."""
    correo = (destinatario or "").strip()
    if not correo:
        logger.info("Orden %s sin email de cliente; se omite envío de comprobante PDF", orden_id)
        return False

    es_anulado = es_reembolso or (estado_orden or "").lower() == "reembolsado"
    numero_comprobante = f"CMP-{int(orden_id):06d}"
    saludo = f"Hola {_esc(nombre_cliente.strip())}," if (nombre_cliente or "").strip() else "Hola,"
    enlace_descarga = _esc(construir_url_comprobante_cliente(orden_id))
    total_str = f"$ {float(total):,.2f}"

    if es_anulado:
        asunto = f"Comprobante {SELLO_ANULADO_REEMBOLSADO} - Orden #{orden_id} ({numero_comprobante}) | ElectroStore"
        titulo = f"{SELLO_ANULADO_REEMBOLSADO}"
        gradiente = "#dc2626 0%, #991b1b 100%"
        contenido_html = f"""
            <p style="margin: 0 0 16px 0; font-size: 16px; color: #1f2937;">{saludo}</p>
            <p style="margin: 0 0 16px 0; font-size: 15px; color: #374151;">
                Te confirmamos que el reembolso de tu orden <strong>#{orden_id}</strong> ({numero_comprobante}) por <strong>{total_str}</strong> fue procesado correctamente.
            </p>
            <div style="background: #fef2f2; border: 1px solid #fca5a5; border-radius: 8px; padding: 14px; margin-bottom: 18px; text-align: center;">
                <strong style="color: #991b1b; font-size: 15px;">{SELLO_ANULADO_REEMBOLSADO}</strong>
                <p style="margin: 6px 0 0 0; color: #7f1d1d; font-size: 13px;">Adjuntamos tu comprobante actualizado con el sello de anulación.</p>
            </div>
            <p style="margin: 0 0 18px 0; text-align: center;">
                <a href="{enlace_descarga}" style="display: inline-block; background: #991b1b; color: #ffffff; text-decoration: none; padding: 12px 22px; border-radius: 8px; font-weight: 700;">
                    Descargar comprobante anulado (PDF)
                </a>
            </p>
            <p style="margin: 0; font-size: 12px; color: #6b7280;">Documento interno no válido como factura fiscal.</p>
        """
    else:
        asunto = f"Tu comprobante de compra - Orden #{orden_id} ({numero_comprobante}) | ElectroStore"
        titulo = f"¡Pago confirmado! Orden #{orden_id}"
        gradiente = "#059669 0%, #047857 100%"
        contenido_html = f"""
            <p style="margin: 0 0 16px 0; font-size: 16px; color: #1f2937;">{saludo}</p>
            <p style="margin: 0 0 16px 0; font-size: 15px; color: #374151;">
                Confirmamos tu compra correspondiente a la orden <strong>#{orden_id}</strong> ({numero_comprobante}) por un total de <strong>{total_str}</strong>.
            </p>
            <p style="margin: 0 0 18px 0; font-size: 14px; color: #4b5563;">
                Adjuntamos tu comprobante interno en formato PDF. También podés descargarlo nuevamente desde el siguiente enlace:
            </p>
            <p style="margin: 0 0 18px 0; text-align: center;">
                <a href="{enlace_descarga}" style="display: inline-block; background: #059669; color: #ffffff; text-decoration: none; padding: 12px 22px; border-radius: 8px; font-weight: 700;">
                    Descargar comprobante (PDF)
                </a>
            </p>
            <p style="margin: 0; font-size: 12px; color: #6b7280;">Documento interno no válido como factura fiscal.</p>
        """

    mensaje_html = _render_email_html(
        titulo,
        gradiente,
        contenido_html,
        "ElectroStore - Comprobantes de Compra",
    )

    adjunto_pdf = UploadFile(
        filename=f"comprobante_orden_{orden_id}.pdf",
        file=BytesIO(pdf_bytes),
        headers=Headers({"content-type": "application/pdf"}),
    )

    message = MessageSchema(
        subject=asunto,
        recipients=[correo],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html,
        attachments=[adjunto_pdf],
    )
    await fm.send_message(message)
    return True


async def enviar_comprobante_email_seguro(
    orden_id: int,
    destinatario: str,
    nombre_cliente: str,
    estado_orden: str,
    total: float,
    pdf_bytes: bytes,
    *,
    es_reembolso: bool = False,
) -> bool:
    """Envoltorio tolerante a fallos SMTP para envíos post-commit no bloqueantes (CO-02 / CO-05)."""
    try:
        return await enviar_comprobante_email(
            orden_id=orden_id,
            destinatario=destinatario,
            nombre_cliente=nombre_cliente,
            estado_orden=estado_orden,
            total=total,
            pdf_bytes=pdf_bytes,
            es_reembolso=es_reembolso,
        )
    except Exception:
        logger.exception(
            "Error SMTP al enviar comprobante PDF de orden %s (es_reembolso=%s)",
            orden_id,
            es_reembolso,
        )
        return False


def _snapshot_orden_para_pdf(orden: "Orden") -> SimpleNamespace:
    """Construye una instantánea inmutable en memoria para generar PDF en background sin sesión BD."""
    cliente = orden.cliente
    cliente_snap = (
        SimpleNamespace(
            nombre=cliente.nombre,
            email=cliente.email,
            telefono=cliente.telefono,
        )
        if cliente is not None
        else None
    )
    items_snap = []
    for item in orden.items or []:
        prod = item.producto
        prod_snap = (
            SimpleNamespace(
                nombre=prod.nombre,
                alicuota_iva=prod.alicuota_iva,
            )
            if prod is not None
            else None
        )
        items_snap.append(
            SimpleNamespace(
                producto_id=item.producto_id,
                cantidad=item.cantidad,
                precio_unitario=item.precio_unitario,
                producto=prod_snap,
            )
        )
    return SimpleNamespace(
        id=orden.id,
        estado=orden.estado,
        fecha_creacion=orden.fecha_creacion,
        tipo_envio=orden.tipo_envio,
        costo_envio=orden.costo_envio,
        direccion_envio=orden.direccion_envio,
        total=orden.total,
        id_pago=orden.id_pago,
        cliente=cliente_snap,
        items=items_snap,
    )


async def generar_y_enviar_comprobante_background(
    orden_snapshot: SimpleNamespace,
    destinatario: str,
    nombre_cliente: str,
    estado_orden: str,
    total: float,
    *,
    es_reembolso: bool = False,
) -> bool:
    """Genera el PDF fuera del camino crítico HTTP del webhook y lo envía por SMTP sin bloquear."""
    try:
        pdf_bytes = await asyncio.to_thread(generar_comprobante_pdf_bytes, orden_snapshot)
    except Exception:
        logger.exception(
            "Error generando comprobante PDF en background para orden %s (es_reembolso=%s)",
            orden_snapshot.id,
            es_reembolso,
        )
        return False
    return await enviar_comprobante_email_seguro(
        orden_id=orden_snapshot.id,
        destinatario=destinatario,
        nombre_cliente=nombre_cliente,
        estado_orden=estado_orden,
        total=total,
        pdf_bytes=pdf_bytes,
        es_reembolso=es_reembolso,
    )


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
class Categoria(Base):
    __tablename__ = "categorias"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nombre: Mapped[str] = mapped_column(String, unique=True, index=True)
    orden: Mapped[int] = mapped_column(Integer, default=0)
    productos: Mapped[list["Producto"]] = relationship(back_populates="categoria_rel")


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("stock >= 0", name="ck_productos_stock_non_negative"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nombre: Mapped[str] = mapped_column(String, index=True)
    precio: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    stock: Mapped[int] = mapped_column(Integer, default=10)
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias.id"), index=True, nullable=True)
    categoria_rel: Mapped["Categoria"] = relationship(back_populates="productos")
    items_orden: Mapped[list["ItemOrden"]] = relationship(back_populates="producto")
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    marca: Mapped[str | None] = mapped_column(String(80), nullable=True, default=None)
    envio_gratis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cuotas_sin_interes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_cuotas: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    alicuota_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("21.00"))
    especificaciones_tecnicas: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    imagenes: Mapped[list["ProductoImagen"]] = relationship(
        back_populates="producto",
        cascade="all, delete-orphan",
        order_by="ProductoImagen.orden",
    )

    @property
    def categoria(self) -> str:
        return self.categoria_rel.nombre if self.categoria_rel else "General"

    @property
    def precio_sin_impuestos(self) -> float:
        return calcular_precio_sin_impuestos(self.precio, self.alicuota_iva)

    @property
    def imagen_url(self) -> str | None:
        if not self.imagenes:
            return None
        return self.imagenes[0].url


class ProductoImagen(Base):
    __tablename__ = "producto_imagenes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(String, nullable=False)
    orden: Mapped[int] = mapped_column(Integer, default=0)
    producto: Mapped["Producto"] = relationship(back_populates="imagenes")


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nombre: Mapped[str] = mapped_column(String, index=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    telefono: Mapped[str | None] = mapped_column(String, nullable=True)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ordenes: Mapped[list["Orden"]] = relationship(back_populates="cliente")


class Orden(Base):
    __tablename__ = "ordenes"
    __table_args__ = (
        Index(
            "uq_ordenes_id_pago",
            "id_pago",
            unique=True,
            postgresql_where=text("id_pago IS NOT NULL"),
            sqlite_where=text("id_pago IS NOT NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tipo_envio: Mapped[str] = mapped_column(String, default="retiro_local")
    costo_envio: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.0"))
    direccion_envio: Mapped[str | None] = mapped_column(String, nullable=True)
    estado: Mapped[str] = mapped_column(String, default="pendiente")
    estado_envio: Mapped[str | None] = mapped_column(String, nullable=True)
    id_pago: Mapped[str | None] = mapped_column(String(100), nullable=True)
    preferencia_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(100), unique=True, nullable=True
    )
    init_point: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    cliente: Mapped["Usuario"] = relationship(back_populates="ordenes")
    items: Mapped[list["ItemOrden"]] = relationship(back_populates="orden", cascade="all, delete-orphan")


class ItemOrden(Base):
    __tablename__ = "items_orden"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    orden_id: Mapped[int] = mapped_column(ForeignKey("ordenes.id", ondelete="CASCADE"), index=True)
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), index=True)
    cantidad: Mapped[int] = mapped_column(Integer)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    orden: Mapped["Orden"] = relationship(back_populates="items")
    producto: Mapped["Producto"] = relationship(back_populates="items_orden")


class Banner(Base):
    __tablename__ = "banners"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    titulo: Mapped[str] = mapped_column(String(120), nullable=False)
    imagen_url: Mapped[str] = mapped_column(String(500), nullable=False)
    enlace_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookEvento(Base):
    __tablename__ = "webhook_eventos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    request_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    payment_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payment_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resultado: Mapped[str] = mapped_column(String(64), nullable=False)
    recibido_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


if "pytest" not in sys.modules:
    Base.metadata.create_all(bind=engine)
    try:
        conn_patch = psycopg2.connect(get_settings().database_url)
        cur_patch = conn_patch.cursor()
        cur_patch.execute("ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS id_pago VARCHAR(100);")
        cur_patch.execute("ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS preferencia_id VARCHAR(100);")
        cur_patch.execute("ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(100);")
        cur_patch.execute("ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS init_point VARCHAR(2000);")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS marca VARCHAR(80);")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS envio_gratis BOOLEAN NOT NULL DEFAULT FALSE;")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS cuotas_sin_interes INTEGER NOT NULL DEFAULT 0;")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS max_cuotas INTEGER;")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS alicuota_iva NUMERIC(5, 2) NOT NULL DEFAULT 21.0;")
        cur_patch.execute("ALTER TABLE productos ADD COLUMN IF NOT EXISTS especificaciones_tecnicas JSONB NOT NULL DEFAULT '[]'::jsonb;")
        cur_patch.execute(
            """
            CREATE TABLE IF NOT EXISTS banners (
                id SERIAL PRIMARY KEY,
                titulo VARCHAR(120) NOT NULL,
                imagen_url VARCHAR(500) NOT NULL,
                enlace_url VARCHAR(500),
                orden INTEGER NOT NULL DEFAULT 0,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur_patch.execute(
            """
            CREATE TABLE IF NOT EXISTS webhook_eventos (
                id SERIAL PRIMARY KEY,
                request_id VARCHAR(128) NOT NULL UNIQUE,
                payment_id VARCHAR(64) NOT NULL,
                action VARCHAR(64),
                payment_status VARCHAR(64),
                resultado VARCHAR(64) NOT NULL,
                recibido_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur_patch.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_webhook_eventos_payment_id
            ON webhook_eventos(payment_id);
            """
        )
        cur_patch.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_ordenes_idempotency_key
            ON ordenes(idempotency_key)
            WHERE idempotency_key IS NOT NULL;
            """
        )
        cur_patch.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_ordenes_id_pago
            ON ordenes(id_pago)
            WHERE id_pago IS NOT NULL;
            """
        )
        cur_patch.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'ck_productos_stock_non_negative'
                ) THEN
                    ALTER TABLE productos
                    ADD CONSTRAINT ck_productos_stock_non_negative CHECK (stock >= 0);
                END IF;
            END $$;
            """
        )
        conn_patch.commit()
        cur_patch.close()
        conn_patch.close()
    except Exception:
        logger.exception("Error aplicando parche de esquema para ordenes e idempotencia")


# ---------------------------------------------------------------------------
# Esquemas
# ---------------------------------------------------------------------------
_EMAIL_FORMAT_RE = re.compile(
    r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$"
)
MAX_ORDER_ITEMS_LIMIT = get_settings().max_order_items


class ItemOrdenCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0, le=50)


class OrdenCreate(BaseModel):
    items: list[ItemOrdenCreate] = Field(min_length=1, max_length=MAX_ORDER_ITEMS_LIMIT)
    tipo_envio: Literal["retiro_local", "envio_domicilio"] = "retiro_local"
    direccion_envio: str | None = Field(default=None, max_length=2000)
    # Datos del cliente
    cliente_nombre: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[a-zA-Z0-9\s,.\-áéíóúÁÉÍÓÚñÑ]+$",
    )
    cliente_apellido: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[a-zA-Z0-9\s,.\-áéíóúÁÉÍÓÚñÑ]+$",
    )
    cliente_email: str | None = Field(default=None, max_length=254)
    cliente_telefono: str | None = Field(
        default=None,
        max_length=30,
        pattern=r"^[0-9+\-\s()]+$",
    )
    cliente_dni: str | None = Field(default=None, max_length=20)

    @field_validator("cliente_dni")
    @classmethod
    def _validar_cliente_dni(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        if not limpio:
            return None
        if not re.match(r"^[0-9.\-\s]+$", limpio):
            raise ValueError("El formato de cliente_dni no es válido.")
        return limpio

    @field_validator("items")
    @classmethod
    def _validar_items_sin_duplicados(cls, value: list[ItemOrdenCreate]) -> list[ItemOrdenCreate]:
        vistos: set[int] = set()
        for item in value:
            if item.producto_id in vistos:
                raise ValueError(
                    "No se permiten productos duplicados en la misma orden; agrupá las cantidades en un solo ítem."
                )
            vistos.add(item.producto_id)
        return value

    @field_validator("cliente_email")
    @classmethod
    def _validar_cliente_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        if not limpio:
            return None
        if not _EMAIL_FORMAT_RE.match(limpio):
            raise ValueError("El formato de cliente_email no es válido.")
        return limpio


class UsuarioOut(BaseModel):
    id: int
    nombre: str
    email: str
    telefono: str | None = None
    model_config = {"from_attributes": True}


class ImagenOut(BaseModel):
    id: int
    url: str
    orden: int = 0
    model_config = {"from_attributes": True}


MAX_ESPECIFICACIONES_BYTES = 32 * 1024  # 32 KB
MAX_ESPECIFICACIONES_GRUPOS = 20
MAX_ESPECIFICACIONES_ITEMS_POR_GRUPO = 30


class EspecificacionItem(BaseModel):
    clave: str = Field(min_length=1, max_length=100)
    valor: str = Field(min_length=1, max_length=300)


class EspecificacionGrupo(BaseModel):
    grupo: str = Field(min_length=1, max_length=80)
    items: list[EspecificacionItem] = Field(
        min_length=1,
        max_length=MAX_ESPECIFICACIONES_ITEMS_POR_GRUPO,
    )


class ProductoOut(BaseModel):
    id: int
    nombre: str
    precio: float
    activo: bool
    stock: int
    categoria: str
    categoria_id: int | None = None
    descripcion: str | None = None
    marca: str | None = None
    envio_gratis: bool = False
    cuotas_sin_interes: int = 0
    max_cuotas: int | None = None
    alicuota_iva: float = DEFAULT_ALICUOTA_IVA
    precio_sin_impuestos: float = 0.0
    especificaciones_tecnicas: list[EspecificacionGrupo] = Field(default_factory=list)
    imagen_url: str | None = None
    imagenes: list[ImagenOut] = []
    model_config = {"from_attributes": True}

    @field_validator("especificaciones_tecnicas", mode="before")
    @classmethod
    def _default_especificaciones(cls, value):
        return [] if value is None else value


class ItemOrdenOut(BaseModel):
    producto_id: int
    cantidad: int
    precio_unitario: float
    producto: ProductoOut | None = None
    model_config = {"from_attributes": True}


class OrdenOut(BaseModel):
    id: int
    total: float
    fecha_creacion: datetime
    items: list[ItemOrdenOut]
    tipo_envio: str
    costo_envio: float = 0.0
    direccion_envio: str | None = None
    estado: str
    estado_envio: str | None = None
    cliente: UsuarioOut | None = None
    model_config = {"from_attributes": True}


class CategoriaOut(BaseModel):
    id: int
    nombre: str
    orden: int
    model_config = {"from_attributes": True}


class BannerOut(BaseModel):
    id: int
    titulo: str
    imagen_url: str
    enlace_url: str | None = None
    orden: int
    activo: bool
    creado_en: datetime | None = None
    model_config = {"from_attributes": True}


class BannerReordenarItem(BaseModel):
    id: int
    orden: int


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")
IMAGES_DIR = os.path.join(STATIC_DIR, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_BANNER_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_BANNER_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGENES_POR_PRODUCTO = 6

_settings_boot = get_settings()
_is_production = _settings_boot.environment.strip().lower() == "production"
if "pytest" not in sys.modules:
    validar_secretos_produccion(_settings_boot)

app = FastAPI(
    title="ElectroStore API",
    description="API para e-commerce de tecnología",
    version="1.0.0",
    docs_url=None if _is_production else "/docs",
    redoc_url=None if _is_production else "/redoc",
    openapi_url=None if _is_production else "/openapi.json",
)

app.state.limiter = limiter
from slowapi.errors import RateLimitExceeded as _RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

def manejar_rate_limit_excedido(request: Request, exc: RateLimitExceeded):
    logger.warning(
        "security.rate_limit_exceeded method=%s path=%s ip=%s detail=%s",
        _sanitize_log_value(request.method, 16),
        _sanitize_log_value(request.url.path),
        _client_ip_segura(request),
        _sanitize_log_value(getattr(exc, "detail", "rate_limit"), 80),
    )
    return _rate_limit_exceeded_handler(request, exc)


app.add_exception_handler(RateLimitExceeded, manejar_rate_limit_excedido)  # type: ignore


@app.exception_handler(Exception)
async def manejar_error_inesperado(request: Request, exc: Exception):
    logger.exception(
        "Error interno no controlado en %s %s",
        _sanitize_log_value(request.method, 16),
        _sanitize_log_value(request.url.path),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Error interno del servidor."},
    )


app.add_middleware(SlowAPIMiddleware)

_cors_origins: list[str] = []
for _origin in list(_settings_boot.cors_origin_list) + [
    _settings_boot.frontend_url.strip().rstrip("/")
]:
    if _origin and _origin not in _cors_origins:
        _cors_origins.append(_origin)
if not _cors_origins:
    _cors_origins = ["http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Accept",
        "Content-Type",
        "Idempotency-Key",
        "X-Admin-Token",
        "X-Comprobante-Token",
    ],
    expose_headers=["Content-Disposition"],
)

_allowed_hosts = list(_settings_boot.allowed_host_list)
_public_api_host = urlparse(_settings_boot.public_api_url).hostname
if _public_api_host and _public_api_host not in _allowed_hosts:
    _allowed_hosts.append(_public_api_host)
if not _is_production:
    for _dev_host in ("localhost", "127.0.0.1", "testserver"):
        if _dev_host not in _allowed_hosts:
            _allowed_hosts.append(_dev_host)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)


@app.middleware("http")
async def agregar_cabeceras_seguridad(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path
    if path.startswith("/api/admin/") or path == "/api/admin" or path.startswith("/api/ordenes"):
        response.headers["Cache-Control"] = "no-store"
    if _is_production:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

logger_uvicorn = logging.getLogger("uvicorn.error")
logger_uvicorn.info("STATIC_DIR=%s (existe=%s)", STATIC_DIR, os.path.isdir(STATIC_DIR))
logger_uvicorn.info("IMAGES_DIR=%s (existe=%s)", IMAGES_DIR, os.path.isdir(IMAGES_DIR))
logger_uvicorn.info("Estáticos montados en /static -> %s", STATIC_DIR)


@app.get("/")
def root():
    return {"estado": "Servidor backend de e-commerce funcionando correctamente"}


class AdminLoginIn(BaseModel):
    token: str = Field(min_length=1, max_length=512)


@app.post("/api/admin/login")
@limiter.limit("10/minute")
def admin_login(
    request: Request,
    payload: AdminLoginIn,
    response: Response,
):
    token_real = _obtener_admin_token()
    if not token_real or not hmac.compare_digest(payload.token.strip(), token_real):
        logger.warning(
            "security.admin_login_failed method=%s path=%s ip=%s",
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
        raise HTTPException(status_code=401, detail="Credenciales de administrador inválidas")

    cookie_val, ttl = crear_admin_session_cookie(token_real)
    settings = get_settings()
    secure, samesite = resolver_atributos_cookie(settings.environment, request.url.scheme)
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE_NAME,
        value=cookie_val,
        max_age=ttl,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    logger.info(
        "security.admin_login_success method=%s path=%s ip=%s",
        _sanitize_log_value(request.method, 16),
        _sanitize_log_value(request.url.path),
        _client_ip_segura(request),
    )
    return {"authenticated": True, "expires_in": ttl}


@app.post("/api/admin/logout")
def admin_logout(
    request: Request,
    response: Response,
):
    session_cookie = request.cookies.get(ADMIN_SESSION_COOKIE_NAME)
    if session_cookie:
        if not validar_origen_csrf(request, _cors_origins):
            logger.warning(
                "security.admin_logout_csrf_rejected method=%s path=%s ip=%s",
                _sanitize_log_value(request.method, 16),
                _sanitize_log_value(request.url.path),
                _client_ip_segura(request),
            )
            raise HTTPException(
                status_code=403,
                detail="Origen de solicitud no permitido (CSRF).",
            )
        token_real = _obtener_admin_token()
        if token_real and revocar_admin_session_cookie(session_cookie, token_real):
            logger.info(
                "security.admin_logout_revoked method=%s path=%s ip=%s",
                _sanitize_log_value(request.method, 16),
                _sanitize_log_value(request.url.path),
                _client_ip_segura(request),
            )
    settings = get_settings()
    secure, samesite = resolver_atributos_cookie(settings.environment, request.url.scheme)
    response.delete_cookie(
        key=ADMIN_SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=secure,
        samesite=samesite,
    )
    return {"authenticated": False}


@app.get("/api/admin/me")
def admin_me(_admin: None = Depends(verificar_admin)):
    return {"authenticated": True}


@app.get("/api/ordenes", response_model=list[OrdenOut])
def listar_ordenes(
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    return db.scalars(select(Orden).options(
        joinedload(Orden.cliente),
        joinedload(Orden.items).joinedload(ItemOrden.producto)
    ).order_by(Orden.fecha_creacion.desc())).unique().all()


@app.get("/api/pedidos/mis-pedidos")
def mis_pedidos(_admin: None = Depends(verificar_admin)):
    settings = get_settings()
    conn = None
    cur = None
    try:
        conn = psycopg2.connect(settings.database_url)
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(
            """
            SELECT o.id, o.total, o.fecha_creacion, o.tipo_envio, o.costo_envio, o.direccion_envio, o.estado
            FROM ordenes o
            ORDER BY o.fecha_creacion DESC
            """
        )
        ordenes = cur.fetchall()
        resultado = []
        for orden in ordenes:
            cur.execute(
                """
                SELECT io.producto_id, io.cantidad, io.precio_unitario, p.nombre
                FROM items_orden io
                JOIN productos p ON p.id = io.producto_id
                WHERE io.orden_id = %s
                """,
                (orden["id"],),
            )
            items = cur.fetchall()
            items_formateados = []
            for item in items:
                items_formateados.append(
                    {
                        "producto_id": item["producto_id"],
                        "cantidad": item["cantidad"],
                        "precio_unitario": float(item["precio_unitario"]) if item["precio_unitario"] is not None else 0.0,
                        "nombre": item["nombre"],
                        "producto": {
                            "id": item["producto_id"],
                            "nombre": item["nombre"],
                        },
                    }
                )
            resultado.append(
                {
                    "id": orden["id"],
                    "total": float(orden["total"]) if orden["total"] is not None else 0.0,
                    "fecha_creacion": orden["fecha_creacion"].isoformat() if orden["fecha_creacion"] else None,
                    "tipo_envio": orden["tipo_envio"],
                    "costo_envio": float(orden["costo_envio"]) if orden["costo_envio"] is not None else 0.0,
                    "direccion_envio": orden["direccion_envio"],
                    "estado": orden["estado"],
                    "items": items_formateados,
                }
            )
        return resultado
    except Exception:
        logger.exception("Error crítico obteniendo pedidos en /api/pedidos/mis-pedidos")
        raise HTTPException(status_code=500, detail="Error al obtener pedidos")
    finally:
        if cur:
            try:
                cur.close()
            except Exception:
                pass
        if conn:
            try:
                conn.close()
            except Exception:
                pass


class EstadoPagoOut(BaseModel):
    orden_id: int
    estado: str
    estado_envio: str | None = None


class OrdenConsultaIn(BaseModel):
    orden_id: int = Field(gt=0)
    email: str = Field(min_length=3, max_length=254)


class OrdenConsultaOut(BaseModel):
    id: int
    total: float
    fecha_creacion: datetime
    items: list[ItemOrdenOut]
    tipo_envio: str
    costo_envio: float = 0.0
    estado: str
    estado_envio: str | None = None
    comprobante_disponible: bool = False
    comprobante_token: str | None = None
    comprobante_url: str | None = None


def _extraer_email_orden(orden: Orden) -> str:
    if orden.cliente and (orden.cliente.email or "").strip():
        return orden.cliente.email.strip().lower()
    if orden.direccion_envio:
        try:
            dir_data = (
                json.loads(orden.direccion_envio)
                if isinstance(orden.direccion_envio, str)
                else orden.direccion_envio
            )
            if isinstance(dir_data, dict):
                email_dest = str(dir_data.get("email_destinatario") or "").strip().lower()
                if email_dest:
                    return email_dest
        except Exception:
            pass
    return ""


@app.post("/api/ordenes/consultar", response_model=OrdenConsultaOut)
@limiter.limit("10/minute")
def consultar_orden_cliente(
    request: Request,
    payload: OrdenConsultaIn,
    db: Session = Depends(get_db),
):
    email_ingresado = payload.email.strip().lower()
    if "@" not in email_ingresado or "." not in email_ingresado.split("@", 1)[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Ingresá un correo electrónico válido.",
        )

    orden = db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == payload.orden_id)
    ).unique().first()

    mensaje_no_encontrado = (
        "No encontramos una compra que coincida con ese número de orden y correo electrónico."
    )
    if orden is None:
        raise HTTPException(status_code=404, detail=mensaje_no_encontrado)

    email_orden = _extraer_email_orden(orden)
    if not email_orden or not hmac.compare_digest(email_orden, email_ingresado):
        raise HTTPException(status_code=404, detail=mensaje_no_encontrado)

    estado_norm = (orden.estado or "").lower()
    comprobante_disponible = estado_norm in ESTADOS_COMPROBANTE_HABILITADOS
    comprobante_token: str | None = None
    comprobante_url: str | None = None
    if comprobante_disponible:
        comprobante_token = generar_comprobante_token(orden.id)
        comprobante_url = f"/api/ordenes/{orden.id}/comprobante.pdf?token={comprobante_token}"

    return OrdenConsultaOut(
        id=orden.id,
        total=float(orden.total),
        fecha_creacion=orden.fecha_creacion,
        items=[ItemOrdenOut.model_validate(item) for item in orden.items],
        tipo_envio=orden.tipo_envio,
        costo_envio=float(orden.costo_envio or 0.0),
        estado=orden.estado,
        estado_envio=orden.estado_envio,
        comprobante_disponible=comprobante_disponible,
        comprobante_token=comprobante_token,
        comprobante_url=comprobante_url,
    )


@app.get("/api/ordenes/{orden_id}/estado-pago", response_model=EstadoPagoOut)
@limiter.limit("30/minute")
def obtener_estado_pago(
    request: Request,
    orden_id: int,
    x_comprobante_token: str | None = Header(default=None, alias="X-Comprobante-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
):
    if (
        not _es_admin_autenticado(request, x_admin_token)
        and not validar_comprobante_token(orden_id, x_comprobante_token)
        and not validar_retorno_token(orden_id, x_comprobante_token)
    ):
        logger.warning(
            "security.comprobante_token_rejected event=estado_pago orden_id=%s method=%s path=%s ip=%s",
            orden_id,
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
        raise HTTPException(
            status_code=403,
            detail="Token de comprobante inválido o ausente",
        )
    row = db.execute(
        select(Orden.estado, Orden.estado_envio).where(Orden.id == orden_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    return EstadoPagoOut(
        orden_id=orden_id,
        estado=row[0],
        estado_envio=row[1],
    )


class EstadoOrdenUpdate(BaseModel):
    estado: str


class EstadoEnvioUpdate(BaseModel):
    estado_envio: str


@app.put("/api/admin/ordenes/{orden_id}/estado", response_model=OrdenOut)
def actualizar_estado_orden(
    orden_id: int,
    payload: EstadoOrdenUpdate,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estados_validos = ["pendiente", "pagado", "enviado", "entregado", "cancelado"]
    if payload.estado not in estados_validos:
        raise HTTPException(status_code=400, detail=f"Estado inválido. Valores permitidos: {', '.join(estados_validos)}")

    if payload.estado == "cancelado":
        if not cancelar_orden_y_restaurar_stock(
            db,
            orden_id,
            estados_permitidos=("pendiente",),
        ):
            raise HTTPException(409, "La orden ya no puede cancelarse")
    else:
        transiciones = {
            "pendiente": {"pagado"},
            "pagado": {"enviado"},
            "enviado": {"entregado"},
            "entregado": set(),
            "cancelado": set(),
            "reembolsado": set(),
            "refunded": set(),
        }

        with db.begin():
            orden = db.scalars(
                select(Orden)
                .where(Orden.id == orden_id)
                .with_for_update()
            ).first()
            if orden is None:
                raise HTTPException(404, "Orden no encontrada")
            if payload.estado not in transiciones.get(orden.estado, set()):
                raise HTTPException(
                    409,
                    f"Transición inválida: {orden.estado} -> {payload.estado}",
                )
            orden.estado = payload.estado

    return db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == orden_id)
    ).unique().first()


# TODO: Proteger ruta con dependencia de autenticación JWT de administrador.
@app.put("/api/admin/ordenes/{orden_id}/estado_envio")
def actualizar_estado_envio(
    orden_id: int,
    payload: EstadoEnvioUpdate,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estados_envio_validos = ["Preparando", "Listo para Retiro", "Enviado", "Entregado"]
    if payload.estado_envio not in estados_envio_validos:
        raise HTTPException(status_code=400, detail=f"Estado de envío inválido. Valores permitidos: {', '.join(estados_envio_validos)}")

    with db.begin():
        orden = db.scalars(
            select(Orden)
            .where(Orden.id == orden_id)
            .with_for_update()
        ).first()
        if orden is None:
            raise HTTPException(404, "Orden no encontrada")
        if orden.estado not in {"pagado", "enviado"}:
            raise HTTPException(409, "La orden no admite gestión logística")
        orden.estado_envio = payload.estado_envio

    return {"mensaje": "Estado de envío actualizado", "estado_envio": orden.estado_envio}


class OrdenRevertirEstadoEnvioIn(BaseModel):
    estado_envio_anterior: str | None = None
    estado_envio_esperado: str | None = None


class OrdenRevertirEstadoEnvioOut(BaseModel):
    orden_id: int
    estado_envio: str | None
    detail: str


@app.post(
    "/api/admin/ordenes/{orden_id}/revertir-estado-envio",
    response_model=OrdenRevertirEstadoEnvioOut,
)
def revertir_estado_envio(
    orden_id: int,
    payload: OrdenRevertirEstadoEnvioIn,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estados_envio_validos = {"Preparando", "Listo para Retiro", "Enviado", "Entregado"}
    if payload.estado_envio_anterior is not None and payload.estado_envio_anterior not in estados_envio_validos:
        raise HTTPException(
            status_code=400,
            detail="Estado de envío anterior inválido. Valores permitidos: Preparando, Listo para Retiro, Enviado, Entregado o null",
        )

    orden = db.scalars(
        select(Orden)
        .where(Orden.id == orden_id)
        .with_for_update()
    ).first()
    if orden is None:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if orden.estado not in {"pagado", "enviado"}:
        raise HTTPException(
            status_code=409,
            detail=f"No se puede revertir el estado logístico: la orden está en estado '{orden.estado}'",
        )
    if (
        "estado_envio_esperado" in payload.model_fields_set
        and orden.estado_envio != payload.estado_envio_esperado
    ):
        raise HTTPException(
            status_code=409,
            detail="El estado de envío fue modificado concurrentemente por otra operación",
        )

    orden.estado_envio = payload.estado_envio_anterior
    db.commit()
    db.refresh(orden)

    etiqueta = orden.estado_envio or "Sin estado"
    return OrdenRevertirEstadoEnvioOut(
        orden_id=orden.id,
        estado_envio=orden.estado_envio,
        detail=f"Estado de envío de orden #{orden.id} revertido a '{etiqueta}'.",
    )


def _restaurar_stock_items(db: Session, items: list[ItemOrden]) -> None:
    cantidades: dict[int, int] = defaultdict(int)
    for item in items:
        cantidades[item.producto_id] += item.cantidad

    if not cantidades:
        return

    productos = db.scalars(
        select(Producto)
        .where(Producto.id.in_(sorted(cantidades)))
        .order_by(Producto.id)
        .with_for_update()
    ).all()
    productos_por_id = {producto.id: producto for producto in productos}

    for producto_id in sorted(cantidades):
        producto = productos_por_id.get(producto_id)
        if producto is not None:
            producto.stock += cantidades[producto_id]


@app.delete("/api/admin/ordenes/{orden_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_orden(
    request: Request,
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estado_previo = ""
    with db.begin():
        orden = db.scalars(
            select(Orden)
            .options(selectinload(Orden.items))
            .where(Orden.id == orden_id)
            .with_for_update()
        ).unique().first()
        if orden is None:
            raise HTTPException(404, "Orden no encontrada")
        if orden.estado not in {"pendiente", "cancelado"}:
            raise HTTPException(400, "Estado no eliminable")
        estado_previo = orden.estado or ""
        if orden.estado == "pendiente":
            _restaurar_stock_items(db, orden.items)
        db.delete(orden)
    logger.info(
        "audit.admin_order_deleted orden_id=%s previous_status=%s result=deleted method=%s path=%s ip=%s",
        orden_id,
        _sanitize_log_value(estado_previo, 32),
        _sanitize_log_value(request.method, 16),
        _sanitize_log_value(request.url.path),
        _client_ip_segura(request),
    )


def _siguiente_orden_categoria(db: Session) -> int:
    max_orden = db.scalar(select(func.max(Categoria.orden)))
    return 0 if max_orden is None else int(max_orden) + 1


def _normalizar_orden_categorias(db: Session) -> list[Categoria]:
    categorias = list(
        db.scalars(select(Categoria).order_by(Categoria.orden.asc(), Categoria.id.asc())).all()
    )
    ordenes = [cat.orden for cat in categorias]
    if len(set(ordenes)) != len(ordenes) or any(o is None for o in ordenes):
        for idx, cat in enumerate(categorias):
            cat.orden = idx
        db.commit()
    return categorias


@app.get("/api/categorias", response_model=list[CategoriaOut])
def listar_categorias(db: Session = Depends(get_db)):
    return _normalizar_orden_categorias(db)


class CategoriaCreate(BaseModel):
    nombre: str = Field(min_length=1)


class CategoriaUpdate(BaseModel):
    nombre: str = Field(min_length=1)


class CategoriaDeleteOut(BaseModel):
    id: int
    nombre: str
    orden: int
    productos_desvinculados: int
    productos_desvinculados_ids: list[int]
    detail: str


class CategoriaRestoreIn(BaseModel):
    nombre: str = Field(min_length=1)
    orden: int | None = Field(default=None, ge=0)
    producto_ids: list[int] = Field(default_factory=list)


class CategoriaRestoreOut(BaseModel):
    categoria: CategoriaOut
    productos_restaurados: int
    productos_omitidos: int
    detail: str


def _validar_nombre_categoria(nombre_raw: str) -> str:
    nombre = nombre_raw.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre de la categoría no puede estar vacío")
    if nombre.lower() == "general":
        raise HTTPException(
            status_code=400,
            detail="El nombre 'General' está reservado para productos sin categoría",
        )
    return nombre


@app.post("/api/categorias", response_model=CategoriaOut, status_code=status.HTTP_201_CREATED)
def crear_categoria(
    payload: CategoriaCreate,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    nombre = _validar_nombre_categoria(payload.nombre)

    categoria_existente = db.scalar(
        select(Categoria).where(func.lower(func.trim(Categoria.nombre)) == nombre.lower())
    )
    if categoria_existente:
        raise HTTPException(status_code=409, detail="La categoría ya existe")

    nueva = Categoria(nombre=nombre, orden=_siguiente_orden_categoria(db))
    db.add(nueva)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="La categoría ya existe")
    db.refresh(nueva)
    return nueva


class CategoriaReordenarItem(BaseModel):
    id: int
    orden: int


@app.put("/api/categorias/reordenar", response_model=list[CategoriaOut])
def reordenar_categorias(
    items: list[CategoriaReordenarItem],
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    for item in items:
        categoria = db.get(Categoria, item.id)
        if categoria:
            categoria.orden = item.orden
    db.commit()
    return _normalizar_orden_categorias(db)


@app.put("/api/categorias/{categoria_id}", response_model=CategoriaOut)
def renombrar_categoria(
    categoria_id: int,
    payload: CategoriaUpdate,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    nuevo_nombre = _validar_nombre_categoria(payload.nombre)

    categoria = db.scalar(
        select(Categoria).where(Categoria.id == categoria_id).with_for_update()
    )
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")

    duplicada = db.scalar(
        select(Categoria).where(
            Categoria.id != categoria_id,
            func.lower(func.trim(Categoria.nombre)) == nuevo_nombre.lower(),
        )
    )
    if duplicada:
        raise HTTPException(status_code=409, detail="Ya existe otra categoría con ese nombre")

    categoria.nombre = nuevo_nombre
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ya existe otra categoría con ese nombre")
    db.refresh(categoria)
    return categoria


@app.post("/api/categorias/restaurar", response_model=CategoriaRestoreOut, status_code=status.HTTP_201_CREATED)
def restaurar_categoria(
    payload: CategoriaRestoreIn,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    nombre = _validar_nombre_categoria(payload.nombre)

    categoria_existente = db.scalar(
        select(Categoria).where(func.lower(func.trim(Categoria.nombre)) == nombre.lower())
    )
    if categoria_existente:
        raise HTTPException(
            status_code=409,
            detail="No se puede restaurar: ya existe una categoría con ese nombre",
        )

    orden_final = (
        payload.orden
        if payload.orden is not None
        else _siguiente_orden_categoria(db)
    )

    nueva = Categoria(nombre=nombre, orden=orden_final)
    db.add(nueva)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se puede restaurar: ya existe una categoría con ese nombre",
        )

    ids_unicos = sorted(set(payload.producto_ids))
    productos_restaurados = 0
    if ids_unicos:
        productos_bloqueados = db.scalars(
            select(Producto)
            .where(Producto.id.in_(ids_unicos))
            .order_by(Producto.id.asc())
            .with_for_update()
        ).all()
        for prod in productos_bloqueados:
            if prod.categoria_id is None:
                prod.categoria_id = nueva.id
                productos_restaurados += 1

    productos_omitidos = len(ids_unicos) - productos_restaurados

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se puede restaurar: ya existe una categoría con ese nombre",
        )
    db.refresh(nueva)

    detalle = f"Categoría '{nueva.nombre}' restaurada ({productos_restaurados} producto(s) reasociados"
    if productos_omitidos > 0:
        detalle += f", {productos_omitidos} omitido(s) por ya tener otra categoría o no existir"
    detalle += ")."

    return CategoriaRestoreOut(
        categoria=CategoriaOut.model_validate(nueva),
        productos_restaurados=productos_restaurados,
        productos_omitidos=productos_omitidos,
        detail=detalle,
    )


@app.delete("/api/categorias/{categoria_id}", response_model=CategoriaDeleteOut, status_code=status.HTTP_200_OK)
def eliminar_categoria(
    categoria_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    categoria = db.scalar(
        select(Categoria).where(Categoria.id == categoria_id).with_for_update()
    )
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")

    nombre_eliminada = categoria.nombre
    orden_eliminada = categoria.orden
    productos_ids = list(
        db.scalars(
            select(Producto.id)
            .where(Producto.categoria_id == categoria_id)
            .order_by(Producto.id.asc())
        ).all()
    )

    resultado_update = db.execute(
        update(Producto)
        .where(Producto.categoria_id == categoria_id)
        .values(categoria_id=None)
    )
    productos_desvinculados = resultado_update.rowcount or 0

    db.delete(categoria)
    db.commit()
    return CategoriaDeleteOut(
        id=categoria_id,
        nombre=nombre_eliminada,
        orden=orden_eliminada,
        productos_desvinculados=productos_desvinculados,
        productos_desvinculados_ids=productos_ids,
        detail=(
            f"Categoría '{nombre_eliminada}' eliminada. "
            f"{productos_desvinculados} producto(s) pasaron a 'General'."
        ),
    )


# ---------------------------------------------------------------------------
# Banners promocionales (Spec 12)
# ---------------------------------------------------------------------------
def _siguiente_orden_banner(db: Session) -> int:
    max_orden = db.scalar(select(func.max(Banner.orden)))
    return 0 if max_orden is None else int(max_orden) + 1


def _normalizar_orden_banners(db: Session) -> list[Banner]:
    banners = list(
        db.scalars(select(Banner).order_by(Banner.orden.asc(), Banner.id.asc())).all()
    )
    ordenes = [b.orden for b in banners]
    esperado = list(range(len(banners)))
    if ordenes != esperado:
        for idx, b in enumerate(banners):
            b.orden = idx
        db.commit()
    return banners


def _validar_titulo_banner(titulo_raw: str | None) -> str:
    titulo = (titulo_raw or "").strip()
    if not titulo:
        raise HTTPException(status_code=400, detail="El título del banner es obligatorio")
    if len(titulo) > 120:
        raise HTTPException(status_code=400, detail="El título del banner no puede superar los 120 caracteres")
    return titulo


_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _contiene_caracteres_control(valor: str) -> bool:
    return bool(_CONTROL_CHAR_RE.search(valor))


def _es_url_externa_permitida(url: str) -> bool:
    """Permite únicamente `https://` con host válido (y `http://localhost|127.0.0.1` solo fuera de producción)."""
    if _contiene_caracteres_control(url):
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if parsed.scheme == "https":
        return True
    if (
        parsed.scheme == "http"
        and get_settings().environment.strip().lower() != "production"
        and host in {"localhost", "127.0.0.1"}
    ):
        return True
    return False


def _normalizar_enlace_banner(enlace_raw: str | None) -> str | None:
    if enlace_raw is None:
        return None
    enlace = enlace_raw.strip()
    if not enlace:
        return None
    if len(enlace) > 500:
        raise HTTPException(status_code=400, detail="El enlace destino no puede superar los 500 caracteres")
    if _contiene_caracteres_control(enlace):
        raise HTTPException(
            status_code=400,
            detail="El enlace destino contiene caracteres de control no permitidos",
        )
    if enlace.startswith("/"):
        if enlace.startswith("//") or enlace.startswith("/\\"):
            raise HTTPException(
                status_code=400,
                detail="El enlace destino no puede ser una URL protocol-relative ('//')",
            )
        return enlace
    if _es_url_externa_permitida(enlace):
        return enlace
    raise HTTPException(
        status_code=400,
        detail="El enlace destino debe comenzar con '/' (ruta interna) o 'https://'",
    )


def _validar_imagen_url_banner(url_raw: str | None) -> str:
    url = (url_raw or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="Debe subir una imagen o especificar una URL válida")
    if len(url) > 500:
        raise HTTPException(status_code=400, detail="La URL de imagen no puede superar los 500 caracteres")
    if url.startswith("/static/"):
        if not url.startswith("/static/images/") or not validar_ruta_static_segura(url, STATIC_DIR):
            raise HTTPException(
                status_code=400,
                detail="La ruta local de imagen no es válida.",
            )
        return url
    if not _es_url_externa_permitida(url):
        raise HTTPException(
            status_code=400,
            detail="La URL de imagen debe comenzar con '/static/images/' o 'https://'",
        )
    return url


def _parsear_bool_banner(raw: str | None, default: bool = True) -> bool:
    if raw is None:
        return default
    texto = str(raw).strip().lower()
    if texto == "":
        return default
    if texto in {"true", "1", "si", "sí", "yes", "on", "verdadero"}:
        return True
    if texto in {"false", "0", "no", "off", "falso"}:
        return False
    raise HTTPException(status_code=400, detail="Valor inválido para el campo 'activo'")


async def _guardar_imagen_banner(imagen: UploadFile) -> str:
    max_bytes = min(MAX_BANNER_IMAGE_BYTES, get_settings().max_upload_mb * 1024 * 1024)
    contenido, ext = await leer_y_validar_imagen_async(
        imagen,
        allowed_exts=ALLOWED_BANNER_IMAGE_EXTS,
        max_bytes=max_bytes,
        ext_error_detail="Formato de imagen no permitido. Usá JPG, JPEG, PNG o WebP.",
    )
    os.makedirs(IMAGES_DIR, exist_ok=True)
    nombre_archivo = f"banner_{uuid.uuid4().hex}{ext}"
    destino = Path(IMAGES_DIR).resolve() / nombre_archivo
    with open(destino, "wb") as buffer:
        buffer.write(contenido)
    return f"/static/images/{nombre_archivo}"


def _eliminar_archivo_banner_local(imagen_url: str | None) -> None:
    ruta = resolver_ruta_borrado_imagen_local(imagen_url, IMAGES_DIR)
    if ruta is None:
        return
    try:
        if ruta.is_file():
            ruta.unlink()
    except OSError:
        logger.warning("No se pudo eliminar archivo local de banner: %s", ruta)


@app.get("/api/banners", response_model=list[BannerOut])
def listar_banners_publicos(db: Session = Depends(get_db)):
    banners = _normalizar_orden_banners(db)
    return [b for b in banners if b.activo]


@app.get("/api/admin/banners", response_model=list[BannerOut])
def listar_banners_admin(
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    return _normalizar_orden_banners(db)


@app.post("/api/admin/banners", response_model=BannerOut, status_code=status.HTTP_201_CREATED)
async def crear_banner(
    titulo: str = Form(...),
    enlace_url: str | None = Form(default=None),
    activo: str | None = Form(default="true"),
    imagen_url: str | None = Form(default=None),
    imagen: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    titulo_limpio = _validar_titulo_banner(titulo)
    enlace_limpio = _normalizar_enlace_banner(enlace_url)
    activo_bool = _parsear_bool_banner(activo, default=True)

    archivo_guardado: str | None = None
    if imagen is not None and (imagen.filename or "").strip():
        url_final = await _guardar_imagen_banner(imagen)
        archivo_guardado = url_final
    elif imagen_url is not None and imagen_url.strip():
        url_final = _validar_imagen_url_banner(imagen_url)
    else:
        raise HTTPException(
            status_code=400,
            detail="Debe subir una imagen (JPG, PNG, WebP) o ingresar una imagen_url",
        )

    nuevo = Banner(
        titulo=titulo_limpio,
        imagen_url=url_final,
        enlace_url=enlace_limpio,
        orden=_siguiente_orden_banner(db),
        activo=activo_bool,
    )
    db.add(nuevo)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if archivo_guardado:
            _eliminar_archivo_banner_local(archivo_guardado)
        raise
    db.refresh(nuevo)
    return nuevo


@app.put("/api/admin/banners/reordenar", response_model=list[BannerOut])
def reordenar_banners(
    items: list[BannerReordenarItem],
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    for item in items:
        banner = db.get(Banner, item.id)
        if banner:
            banner.orden = item.orden
    db.commit()
    return _normalizar_orden_banners(db)


@app.put("/api/admin/banners/{banner_id}", response_model=BannerOut)
async def actualizar_banner(
    banner_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    banner = db.get(Banner, banner_id)
    if not banner:
        raise HTTPException(status_code=404, detail="Banner no encontrado")

    form = await request.form()

    if "titulo" in form:
        banner.titulo = _validar_titulo_banner(str(form.get("titulo") or ""))
    if "enlace_url" in form:
        banner.enlace_url = _normalizar_enlace_banner(str(form.get("enlace_url") or ""))
    if "activo" in form:
        banner.activo = _parsear_bool_banner(str(form.get("activo") or ""), default=banner.activo)

    imagen_anterior: str | None = None
    nuevo_archivo_guardado: str | None = None

    imagen_campo = form.get("imagen")
    if (
        imagen_campo is not None
        and hasattr(imagen_campo, "filename")
        and hasattr(imagen_campo, "read")
        and (getattr(imagen_campo, "filename", None) or "").strip()
    ):
        nueva_url = await _guardar_imagen_banner(imagen_campo)  # type: ignore[arg-type]
        nuevo_archivo_guardado = nueva_url
        imagen_anterior = banner.imagen_url
        banner.imagen_url = nueva_url
    elif "imagen_url" in form:
        url_recibida = str(form.get("imagen_url") or "").strip()
        if url_recibida and url_recibida != banner.imagen_url:
            nueva_url = _validar_imagen_url_banner(url_recibida)
            imagen_anterior = banner.imagen_url
            banner.imagen_url = nueva_url

    try:
        db.commit()
    except Exception:
        db.rollback()
        if nuevo_archivo_guardado:
            _eliminar_archivo_banner_local(nuevo_archivo_guardado)
        raise

    if imagen_anterior and imagen_anterior != banner.imagen_url:
        _eliminar_archivo_banner_local(imagen_anterior)

    db.refresh(banner)
    return banner


@app.delete("/api/admin/banners/{banner_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_banner(
    banner_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    banner = db.get(Banner, banner_id)
    if not banner:
        raise HTTPException(status_code=404, detail="Banner no encontrado")

    imagen_url_previa = banner.imagen_url
    db.delete(banner)
    db.commit()
    _eliminar_archivo_banner_local(imagen_url_previa)
    _normalizar_orden_banners(db)


CUOTAS_SIN_INTERES_PERMITIDAS = frozenset({0, 3, 6, 9, 12, 18})

MP_INSTALLMENTS_CACHE_TTL_SECONDS = 30 * 60
MP_INSTALLMENTS_ERROR_CACHE_TTL_SECONDS = 60
MP_INSTALLMENTS_TIMEOUT_SECONDS = 5.0
MP_INSTALLMENTS_REFERENCE_AMOUNT = 100000
MP_INSTALLMENTS_DEFAULT_PLANES = (1, 3, 6, 9, 12)
MP_INSTALLMENTS_PLANES_CATALOGO = (1, 3, 6, 9, 12, 18)

_mp_installments_cache_lock = threading.Lock()
_mp_installments_cache: dict[str, object] | None = None


def _invalidar_cache_config_pagos_mp() -> None:
    global _mp_installments_cache
    with _mp_installments_cache_lock:
        _mp_installments_cache = None


def _es_tasa_cero(raw_rate: object) -> bool:
    if raw_rate is None or isinstance(raw_rate, bool):
        return False
    try:
        valor = Decimal(str(raw_rate))
    except (InvalidOperation, ValueError, TypeError):
        return False
    return valor.is_finite() and valor == 0


def _parsear_installments_mp(entries: list) -> tuple[list[int], int] | None:
    """Extrae (cuotas_disponibles, max_cuotas_sin_interes_cuenta) desde /v1/payment_methods/installments."""
    if not isinstance(entries, list) or not entries:
        return None

    conteo_planes: dict[int, int] = defaultdict(int)
    max_si_por_emisor: list[int] = []
    emisores_validos = 0

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        payer_costs = entry.get("payer_costs")
        if not isinstance(payer_costs, list) or not payer_costs:
            continue

        planes_emisor: set[int] = set()
        max_si_emisor = 0
        for pc in payer_costs:
            if not isinstance(pc, dict):
                continue
            cuota_raw = pc.get("installments")
            if isinstance(cuota_raw, bool) or not isinstance(cuota_raw, int):
                continue
            if cuota_raw in MP_INSTALLMENTS_PLANES_CATALOGO:
                planes_emisor.add(cuota_raw)
            if cuota_raw > 1 and cuota_raw in MP_INSTALLMENTS_PLANES_CATALOGO and _es_tasa_cero(pc.get("installment_rate")):
                if cuota_raw > max_si_emisor:
                    max_si_emisor = cuota_raw

        if not planes_emisor:
            continue
        emisores_validos += 1
        for plan in planes_emisor:
            conteo_planes[plan] += 1
        max_si_por_emisor.append(max_si_emisor)

    if emisores_validos == 0:
        return None

    umbral_mayoria = max(1, (emisores_validos + 1) // 2)
    cuotas_disponibles = sorted(
        plan
        for plan, count in conteo_planes.items()
        if plan == 1 or count >= umbral_mayoria
    )
    if 1 not in cuotas_disponibles:
        cuotas_disponibles = [1, *cuotas_disponibles]

    # Solo anunciamos cuotas sin interés de cuenta si aplican de forma general a los emisores
    min_si_general = min(max_si_por_emisor) if max_si_por_emisor else 0
    if min_si_general <= 1:
        max_si_cuenta = 0
    else:
        elegibles = [c for c in cuotas_disponibles if 1 < c <= min_si_general]
        max_si_cuenta = max(elegibles) if elegibles else 0

    return cuotas_disponibles, max_si_cuenta


def _obtener_config_pagos_mp(*, force_refresh: bool = False) -> dict[str, object]:
    """Consulta disponibilidad real de cuotas en MP con caché en memoria (TTL 30 min) y fallback seguro."""
    global _mp_installments_cache

    settings = get_settings()
    fallback_si = int(settings.mercadopago_cuotas_sin_interes)
    fallback_planes = list(MP_INSTALLMENTS_DEFAULT_PLANES)
    if fallback_si > 1 and fallback_si not in fallback_planes:
        fallback_planes = sorted({*fallback_planes, fallback_si})
    fallback_data: dict[str, object] = {
        "cuotas_disponibles": fallback_planes,
        "max_cuotas_sin_interes_cuenta": fallback_si,
    }

    token = _obtener_mp_access_token()
    sdk = _obtener_mp_sdk()
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16] if token else "no-token"
    cache_key = (id(sdk), token_hash)
    ahora = time.monotonic()

    if not force_refresh:
        with _mp_installments_cache_lock:
            if (
                _mp_installments_cache is not None
                and _mp_installments_cache.get("key") == cache_key
                and float(_mp_installments_cache.get("expires_at", 0.0)) > ahora
            ):
                cached = _mp_installments_cache["data"]
                return {
                    "cuotas_disponibles": list(cached["cuotas_disponibles"]),
                    "max_cuotas_sin_interes_cuenta": int(cached["max_cuotas_sin_interes_cuenta"]),
                }

    if not token:
        return fallback_data

    req_opts = _mp_request_options(
        timeout_s=MP_INSTALLMENTS_TIMEOUT_SECONDS,
        max_retries=0,
    )
    resultado_parseado: tuple[list[int], int] | None = None
    hubo_error_http = False

    for pm_id in ("visa", "master"):
        try:
            pm_resource = sdk.payment_methods()
            getter = getattr(pm_resource, "_get", None)
            if not callable(getter):
                break
            resp = getter(
                uri="/v1/payment_methods/installments",
                filters={
                    "amount": MP_INSTALLMENTS_REFERENCE_AMOUNT,
                    "payment_method_id": pm_id,
                },
                request_options=req_opts,
            )
        except Exception as exc:
            hubo_error_http = True
            logger.warning(
                "No se pudo consultar /v1/payment_methods/installments (%s): %s",
                pm_id,
                type(exc).__name__,
            )
            continue

        if isinstance(resp, dict) and resp.get("status") == 200 and isinstance(resp.get("response"), list):
            parsed = _parsear_installments_mp(resp["response"])
            if parsed is not None:
                resultado_parseado = parsed
                break
        elif isinstance(resp, dict):
            hubo_error_http = True
            mp_status, mp_err = _resumen_error_mp(resp)
            logger.warning(
                "Mercado Pago devolvió respuesta no utilizable en /v1/payment_methods/installments "
                "(payment_method=%s, status=%s, error=%s)",
                pm_id,
                mp_status,
                _sanitize_log_value(mp_err, 128),
            )
        else:
            # Mock genérico en tests que no implementa respuesta dict: no cachear ni reintentar
            break

    if resultado_parseado is not None:
        cuotas_disp, max_si = resultado_parseado
        data: dict[str, object] = {
            "cuotas_disponibles": cuotas_disp,
            "max_cuotas_sin_interes_cuenta": max_si,
        }
        ttl = MP_INSTALLMENTS_CACHE_TTL_SECONDS
    else:
        data = fallback_data
        ttl = MP_INSTALLMENTS_ERROR_CACHE_TTL_SECONDS if hubo_error_http else 0

    if ttl > 0:
        with _mp_installments_cache_lock:
            _mp_installments_cache = {
                "key": cache_key,
                "expires_at": ahora + ttl,
                "data": {
                    "cuotas_disponibles": list(data["cuotas_disponibles"]),
                    "max_cuotas_sin_interes_cuenta": int(data["max_cuotas_sin_interes_cuenta"]),
                },
            }

    return {
        "cuotas_disponibles": list(data["cuotas_disponibles"]),
        "max_cuotas_sin_interes_cuenta": int(data["max_cuotas_sin_interes_cuenta"]),
    }


def _validar_max_cuotas(valor: int, cuotas_disponibles: list[int]) -> int:
    disponibles = sorted({int(c) for c in cuotas_disponibles if isinstance(c, int) and c >= 1}) or [1]
    if valor not in disponibles:
        raise HTTPException(
            status_code=422,
            detail=(
                "max_cuotas debe ser uno de los planes disponibles en Mercado Pago: "
                + ", ".join(str(c) for c in disponibles)
            ),
        )
    return valor


def _resolver_cuotas_efectivas_producto(
    producto: Producto,
    cuotas_disponibles: list[int],
) -> int:
    disponibles = sorted({int(c) for c in cuotas_disponibles if isinstance(c, int) and c >= 1}) or [1]
    max_disp = max(disponibles)

    if producto.max_cuotas is not None:
        objetivo = int(producto.max_cuotas)
        if objetivo in disponibles:
            return objetivo
        menores = [c for c in disponibles if c <= objetivo]
        return max(menores) if menores else disponibles[0]

    cuotas_legacy = int(producto.cuotas_sin_interes or 0)
    if cuotas_legacy > 0:
        menores = [c for c in disponibles if c <= cuotas_legacy]
        return max(menores) if menores else disponibles[0]

    return max_disp


def _resolver_cuotas_sin_interes_efectivas(
    cuotas_producto: int,
    max_cuotas_sin_interes_cuenta: int,
) -> int:
    if max_cuotas_sin_interes_cuenta <= 1 or cuotas_producto <= 1:
        return 0
    return min(int(cuotas_producto), int(max_cuotas_sin_interes_cuenta))


def _validar_cuotas_sin_interes(valor: int) -> int:
    if valor not in CUOTAS_SIN_INTERES_PERMITIDAS:
        raise HTTPException(
            status_code=422,
            detail="cuotas_sin_interes debe ser uno de los valores permitidos: 0, 3, 6, 9, 12, 18",
        )
    return valor


def _validar_alicuota_iva(valor: float | Decimal | str | None) -> Decimal:
    if valor is None:
        return Decimal("21.00")
    texto = str(valor).strip().rstrip("%").strip().replace(",", ".")
    if not texto:
        return Decimal("21.00")
    try:
        numero = round(float(texto), 2)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="alicuota_iva debe ser un número válido: 0, 10.5 o 21",
        )
    if numero not in ALICUOTAS_IVA_PERMITIDAS:
        raise HTTPException(
            status_code=422,
            detail="alicuota_iva debe ser uno de los valores permitidos: 0, 10.5 o 21",
        )
    return Decimal(f"{numero:.2f}")


def _validar_especificaciones_tecnicas(raw) -> list[dict]:
    """
    Valida y sanea `especificaciones_tecnicas`:
    - Acepta lista de dicts o string JSON serializado.
    - Recorta espacios y descarta filas/grupos completamente vacíos de formularios.
    - Rechaza con 422 grupos/ítems malformados o incompletos.
    """
    if raw is None:
        return []

    datos = raw
    if isinstance(raw, str):
        texto = raw.strip()
        if not texto:
            return []
        if len(texto.encode("utf-8")) > MAX_ESPECIFICACIONES_BYTES:
            raise HTTPException(
                status_code=422,
                detail="especificaciones_tecnicas supera el tamaño máximo permitido de 32 KB",
            )
        try:
            datos = json.loads(texto)
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=422,
                detail="especificaciones_tecnicas debe ser un JSON válido con lista de grupos",
            )

    if not isinstance(datos, list):
        raise HTTPException(
            status_code=422,
            detail="especificaciones_tecnicas debe ser una lista de grupos",
        )
    if len(datos) > MAX_ESPECIFICACIONES_GRUPOS:
        raise HTTPException(
            status_code=422,
            detail=f"especificaciones_tecnicas no puede superar los {MAX_ESPECIFICACIONES_GRUPOS} grupos",
        )

    resultado: list[dict] = []
    for idx_g, entrada in enumerate(datos, start=1):
        if not isinstance(entrada, dict):
            raise HTTPException(
                status_code=422,
                detail=f"El grupo #{idx_g} de especificaciones_tecnicas tiene formato inválido",
            )
        grupo_raw = entrada.get("grupo")
        if grupo_raw is not None and not isinstance(grupo_raw, str):
            raise HTTPException(
                status_code=422,
                detail=f"El nombre del grupo #{idx_g} debe ser texto",
            )
        grupo_nombre = (grupo_raw or "").strip()

        items_raw = entrada.get("items")
        if items_raw is None:
            items_raw = []
        if not isinstance(items_raw, list):
            raise HTTPException(
                status_code=422,
                detail=f"El campo 'items' del grupo #{idx_g} debe ser una lista",
            )
        if len(items_raw) > MAX_ESPECIFICACIONES_ITEMS_POR_GRUPO:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"El grupo '{grupo_nombre or f'#{idx_g}'}' supera el máximo de "
                    f"{MAX_ESPECIFICACIONES_ITEMS_POR_GRUPO} características"
                ),
            )

        items_limpios: list[dict] = []
        for idx_i, item in enumerate(items_raw, start=1):
            if not isinstance(item, dict):
                raise HTTPException(
                    status_code=422,
                    detail=f"La característica #{idx_i} del grupo #{idx_g} tiene formato inválido",
                )
            clave_raw = item.get("clave")
            valor_raw = item.get("valor")
            if clave_raw is not None and not isinstance(clave_raw, str):
                raise HTTPException(
                    status_code=422,
                    detail=f"La clave de la característica #{idx_i} del grupo #{idx_g} debe ser texto",
                )
            if valor_raw is not None and not isinstance(valor_raw, str):
                raise HTTPException(
                    status_code=422,
                    detail=f"El valor de la característica #{idx_i} del grupo #{idx_g} debe ser texto",
                )
            clave = (clave_raw or "").strip()
            valor = (valor_raw or "").strip()
            if not clave and not valor:
                # Descartar fila completamente vacía proveniente de formulario
                continue
            if not clave or not valor:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"La característica #{idx_i} del grupo '{grupo_nombre or f'#{idx_g}'}' "
                        "debe completar tanto clave como valor"
                    ),
                )
            if len(clave) > 100 or len(valor) > 300:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"La característica '{clave[:30]}' supera la longitud máxima permitida "
                        "(clave <= 100, valor <= 300)"
                    ),
                )
            items_limpios.append({"clave": clave, "valor": valor})

        if not grupo_nombre and not items_limpios:
            # Descartar grupo completamente vacío proveniente de formulario
            continue
        if not grupo_nombre:
            raise HTTPException(
                status_code=422,
                detail=f"El grupo #{idx_g} contiene características pero no tiene nombre",
            )
        if len(grupo_nombre) > 80:
            raise HTTPException(
                status_code=422,
                detail=f"El nombre del grupo '{grupo_nombre[:30]}' supera los 80 caracteres",
            )
        if not items_limpios:
            raise HTTPException(
                status_code=422,
                detail=f"El grupo '{grupo_nombre}' debe tener al menos una característica con clave y valor",
            )

        resultado.append({"grupo": grupo_nombre, "items": items_limpios})

    if len(json.dumps(resultado, ensure_ascii=False).encode("utf-8")) > MAX_ESPECIFICACIONES_BYTES:
        raise HTTPException(
            status_code=422,
            detail="especificaciones_tecnicas supera el tamaño máximo permitido de 32 KB",
        )

    return resultado


def _normalizar_marca(raw: str | None) -> str | None:
    if raw is None:
        return None
    limpia = raw.strip()
    if not limpia:
        return None
    if len(limpia) > 80:
        raise HTTPException(
            status_code=422,
            detail="La marca no puede superar los 80 caracteres",
        )
    return limpia


@app.get("/api/productos", response_model=list[ProductoOut])
@limiter.limit("60/minute")
def obtener_productos(
    request: Request,
    nombre: str | None = Query(default=None, max_length=120),
    categoria_id: int | None = None,
    categoria: str | None = None,
    precio_min: float | None = Query(default=None, ge=0),
    precio_max: float | None = Query(default=None, ge=0),
    marca: list[str] | None = Query(default=None),
    envio_gratis: bool | None = None,
    solo_cuotas: bool | None = None,
    cuotas: list[str] | None = Query(default=None),
    en_stock: bool | None = None,
    orden: str | None = None,
    sort: str | None = None,
    ver_todos: bool = False,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
):
    if ver_todos:
        verificar_admin(request, x_admin_token)
    query = (
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.activo == True)
    )
    if nombre:
        nombre_escapado = _escapar_patron_like(nombre)
        query = query.where(Producto.nombre.ilike(f"%{nombre_escapado}%", escape="\\"))
    if (categoria or "").strip().lower() == "general":
        query = query.where(Producto.categoria_id.is_(None))
    elif categoria_id:
        query = query.where(Producto.categoria_id == categoria_id)

    if precio_min is not None:
        query = query.where(Producto.precio >= Decimal(str(precio_min)))
    if precio_max is not None:
        query = query.where(Producto.precio <= Decimal(str(precio_max)))

    if marca:
        marcas_tokens = [
            token.strip()
            for item in marca
            for token in item.split(",")
            if token.strip()
        ]
        if marcas_tokens:
            incluir_generico = False
            marcas_reales: list[str] = []
            for tok in marcas_tokens:
                norm = unicodedata.normalize("NFKD", tok.lower())
                sin_acentos = "".join(c for c in norm if not unicodedata.combining(c))
                if sin_acentos == "generico":
                    incluir_generico = True
                else:
                    marcas_reales.append(tok.lower())

            condiciones_marca = []
            if incluir_generico:
                condiciones_marca.append(
                    or_(Producto.marca.is_(None), func.trim(Producto.marca) == "")
                )
            if marcas_reales:
                condiciones_marca.append(func.lower(func.trim(Producto.marca)).in_(marcas_reales))
            if condiciones_marca:
                query = query.where(or_(*condiciones_marca))

    if envio_gratis is True:
        query = query.where(Producto.envio_gratis == True)
    if solo_cuotas is True:
        query = query.where(Producto.cuotas_sin_interes > 0)

    if cuotas:
        cuotas_vals: list[int] = []
        for item in cuotas:
            for token in item.split(","):
                t = token.strip()
                if not t:
                    continue
                try:
                    val = int(t)
                except ValueError:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Valor de cuota inválido en filtro: '{t}'",
                    )
                if val not in CUOTAS_SIN_INTERES_PERMITIDAS:
                    raise HTTPException(
                        status_code=422,
                        detail="cuotas debe contener solo valores de {0, 3, 6, 9, 12, 18}",
                    )
                cuotas_vals.append(val)
        if cuotas_vals:
            query = query.where(Producto.cuotas_sin_interes.in_(cuotas_vals))

    if en_stock is True or not ver_todos:
        query = query.where(Producto.stock > 0)

    criterio_orden = (orden or sort or "").strip().lower()
    if criterio_orden in {"price_asc", "precio_asc"}:
        query = query.order_by(Producto.precio.asc())
    elif criterio_orden in {"price_desc", "precio_desc"}:
        query = query.order_by(Producto.precio.desc())
    elif criterio_orden in {"newest", "recientes"}:
        query = query.order_by(Producto.id.desc())

    return db.scalars(query.offset(offset).limit(limit)).all()


@app.get("/api/productos/categoria/{categoria_id}", response_model=list[ProductoOut])
def obtener_productos_por_categoria(
    request: Request,
    categoria_id: int,
    ver_todos: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
):
    if ver_todos:
        verificar_admin(request, x_admin_token)
    query = (
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.activo == True, Producto.categoria_id == categoria_id)
    )
    if not ver_todos:
        query = query.where(Producto.stock > 0)
    return db.scalars(query.order_by(Producto.id.asc()).offset(skip).limit(limit)).all()


@app.get("/api/productos/{producto_id}", response_model=ProductoOut)
def obtener_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = db.scalars(
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.id == producto_id, Producto.activo == True)
    ).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto


def _eliminar_archivo_imagen_producto_local(imagen_url: str | None) -> bool:
    ruta = resolver_ruta_borrado_imagen_local(imagen_url, IMAGES_DIR)
    if ruta is None:
        return False
    try:
        if ruta.is_file():
            ruta.unlink()
            return True
    except OSError:
        logger.warning("No se pudo eliminar archivo local de producto: %s", ruta)
    return False


def _guardar_imagenes_producto(
    producto: Producto,
    images: List[UploadFile],
    db: Session,
) -> list[str]:
    """Valida todas las imágenes antes de escribir en disco y retorna las URLs guardadas para cleanup en rollback."""
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    validadas: list[tuple[str, bytes, str]] = []
    for imagen in images:
        if not imagen.filename:
            continue
        contenido, ext = leer_y_validar_imagen_sync(
            imagen,
            allowed_exts=ALLOWED_IMAGE_EXTS,
            max_bytes=max_bytes,
            ext_error_detail="Formato de imagen no permitido. Usá JPG, JPEG, PNG, WebP o GIF.",
        )
        validadas.append((imagen.filename, contenido, ext))

    if not validadas:
        return []

    os.makedirs(IMAGES_DIR, exist_ok=True)
    urls_guardadas: list[str] = []
    try:
        for idx, (orig_name, contenido, ext) in enumerate(validadas):
            nombre_archivo = f"{uuid.uuid4().hex}{ext}"
            destino = Path(IMAGES_DIR).resolve() / nombre_archivo
            with open(destino, "wb") as buffer:
                buffer.write(contenido)
            url_local = f"/static/images/{nombre_archivo}"
            urls_guardadas.append(url_local)
            logger.info(
                "Imagen guardada para producto %s: %s -> %s (bytes=%s, existe=%s)",
                producto.id, orig_name, destino,
                destino.stat().st_size if destino.exists() else 0,
                destino.exists(),
            )
            db.add(
                ProductoImagen(
                    producto_id=producto.id,
                    url=url_local,
                    orden=idx,
                )
            )
    except Exception:
        for url_limpiar in urls_guardadas:
            _eliminar_archivo_imagen_producto_local(url_limpiar)
        raise

    return urls_guardadas


def _eliminar_imagenes_producto(producto: Producto, db: Session) -> None:
    for imagen in list(producto.imagenes):
        if imagen.url.startswith("/static/"):
            eliminada = _eliminar_archivo_imagen_producto_local(imagen.url)
            logger.info(
                "Imagen eliminada de producto %s: %s (archivo existía=%s)",
                producto.id, imagen.url, eliminada,
            )
        db.delete(imagen)


def _parsear_urls_imagen_externa(raw: str | None) -> list[str]:
    """
    Valida una o varias URLs de imagen:
    - Acepta lista JSON `["https://...", ...]` o texto separado por `|` o salto de línea (`\\n`).
    - NO hace split por coma `,` para no romper URLs de CDN con transformaciones (ej. `w_800,q_auto`).
    - Acepta URLs externas `http://` / `https://` y rutas relativas locales seguras `/static/`.
    """
    if raw is None:
        return []
    texto = str(raw).strip()
    if not texto:
        return []

    candidatos: list[str]
    if texto.startswith("["):
        try:
            parsed = json.loads(texto)
            if not isinstance(parsed, list):
                raise ValueError("imagenes_urls JSON debe ser una lista de URLs")
            candidatos = [str(item).strip() for item in parsed if str(item).strip()]
        except json.JSONDecodeError:
            raise ValueError("imagenes_urls contiene un JSON inválido")
    else:
        candidatos = [
            parte.strip()
            for parte in texto.replace("\r\n", "\n").replace("|", "\n").split("\n")
            if parte.strip()
        ]

    urls_validas: list[str] = []
    for url in candidatos:
        if len(url) > 2000:
            raise ValueError("la URL de imagen supera los 2000 caracteres")
        if url.startswith("/static/"):
            if not url.startswith("/static/images/") or not validar_ruta_static_segura(url, STATIC_DIR):
                raise ValueError(
                    f"imagen_url inválida ('{url[:60]}'): ruta /static/images/ no permitida"
                )
        elif not _es_url_externa_permitida(url):
            raise ValueError(
                f"imagen_url inválida ('{url[:60]}'): debe comenzar con https:// o /static/images/"
            )
        if url not in urls_validas:
            urls_validas.append(url)
    return urls_validas


def _parsear_categoria_id_form(raw: str | None, db: Session) -> tuple[bool, int | None]:
    """
    Parsea `categoria_id` proveniente de FormData diferenciando:
    - campo omitido (`None`) -> (False, None)
    - desvinculación explícita a General ("", "null", "none", "0", "general") -> (True, None)
    - ID entero positivo -> valida existencia en BD (404 si no existe) y retorna (True, id)
    """
    if raw is None:
        return False, None

    texto = raw.strip()
    if texto == "" or texto.lower() in {"null", "none", "0", "general"}:
        return True, None

    try:
        cat_id = int(texto)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="categoria_id debe ser un entero válido o vacío para General",
        )
    if cat_id <= 0:
        return True, None

    if not db.get(Categoria, cat_id):
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    return True, cat_id


@app.post("/api/productos", response_model=ProductoOut, status_code=status.HTTP_201_CREATED)
def crear_producto(
    nombre: str = Form(...),
    precio: float = Form(..., ge=0),
    stock: int = Form(10, ge=0),
    categoria_id: str | None = Form(None),
    descripcion: str | None = Form(None),
    marca: str | None = Form(None),
    envio_gratis: bool = Form(False),
    cuotas_sin_interes: int = Form(0),
    max_cuotas: int | None = Form(None),
    alicuota_iva: str | None = Form(None),
    especificaciones_tecnicas: str | None = Form(None),
    imagen_url: str | None = Form(None),
    imagenes_urls: str | None = Form(None),
    images: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    if not math.isfinite(precio):
        raise HTTPException(status_code=422, detail="El precio debe ser un número finito >= 0")
    _, cat_id_final = _parsear_categoria_id_form(categoria_id, db)
    marca_final = _normalizar_marca(marca)
    cuotas_final = _validar_cuotas_sin_interes(cuotas_sin_interes)
    max_cuotas_final: int | None = None
    if max_cuotas is not None:
        config_pagos = _obtener_config_pagos_mp()
        max_cuotas_final = _validar_max_cuotas(max_cuotas, config_pagos["cuotas_disponibles"])
    alicuota_final = _validar_alicuota_iva(alicuota_iva)
    especs_final = _validar_especificaciones_tecnicas(especificaciones_tecnicas)
    try:
        urls_externas: list[str] = []
        for url_cand in _parsear_urls_imagen_externa(imagen_url) + _parsear_urls_imagen_externa(imagenes_urls):
            if url_cand not in urls_externas:
                urls_externas.append(url_cand)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    nuevo_producto = Producto(
        nombre=nombre,
        precio=Decimal(str(precio)),
        stock=stock,
        categoria_id=cat_id_final,
        descripcion=descripcion,
        marca=marca_final,
        envio_gratis=bool(envio_gratis),
        cuotas_sin_interes=cuotas_final,
        max_cuotas=max_cuotas_final,
        alicuota_iva=alicuota_final,
        especificaciones_tecnicas=especs_final,
        activo=True,
    )
    archivos_guardados: list[str] = []
    try:
        db.add(nuevo_producto)
        db.flush()

        archivos_guardados = _guardar_imagenes_producto(
            nuevo_producto,
            images[:MAX_IMAGENES_POR_PRODUCTO],
            db,
        )
        db.flush()
        orden_actual = db.scalar(
            select(func.count(ProductoImagen.id)).where(ProductoImagen.producto_id == nuevo_producto.id)
        ) or 0
        cupo_restante = max(0, MAX_IMAGENES_POR_PRODUCTO - orden_actual)
        for idx_url, url_ext in enumerate(urls_externas[:cupo_restante]):
            db.add(
                ProductoImagen(
                    producto_id=nuevo_producto.id,
                    url=url_ext,
                    orden=orden_actual + idx_url,
                )
            )

        db.commit()
    except Exception:
        db.rollback()
        for url_limpiar in archivos_guardados:
            _eliminar_archivo_imagen_producto_local(url_limpiar)
        raise
    db.expire_all()
    creado = db.scalars(
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.id == nuevo_producto.id)
    ).first()
    return creado or nuevo_producto


def _normalizar_columna_excel(valor) -> str:
    """Normaliza cabeceras: minúsculas, sin acentos y espacios internos convertidos a guion bajo."""
    texto = unicodedata.normalize("NFKD", str(valor).strip().lower())
    sin_acentos = "".join(c for c in texto if not unicodedata.combining(c))
    return "_".join(sin_acentos.replace("-", " ").split())


def _parsear_envio_gratis_excel(valor) -> bool:
    if valor is None or pd.isna(valor):
        return False
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        if float(valor) == 1.0:
            return True
        if float(valor) == 0.0:
            return False
        raise ValueError(f"valor inválido para envio_gratis: '{valor}'")

    texto = unicodedata.normalize("NFKD", str(valor).strip().lower())
    limpio = "".join(c for c in texto if not unicodedata.combining(c))
    if limpio == "":
        return False
    if limpio in {"si", "true", "1", "yes", "verdadero"}:
        return True
    if limpio in {"no", "false", "0", "falso"}:
        return False
    raise ValueError(f"valor inválido para envio_gratis: '{valor}'")


def _parsear_cuotas_excel(valor) -> int:
    if valor is None or pd.isna(valor):
        return 0
    texto = str(valor).strip()
    if not texto:
        return 0
    try:
        numero = float(texto)
    except ValueError:
        raise ValueError(f"cuotas_sin_interes inválido: '{valor}'")
    if not numero.is_integer():
        raise ValueError(f"cuotas_sin_interes debe ser un número entero: '{valor}'")
    cuotas = int(numero)
    if cuotas not in CUOTAS_SIN_INTERES_PERMITIDAS:
        raise ValueError(
            f"cuotas_sin_interes inválido ({cuotas}); valores permitidos: 0, 3, 6, 9, 12, 18"
        )
    return cuotas


def _parsear_alicuota_iva_excel(valor) -> Decimal:
    if valor is None or pd.isna(valor):
        return Decimal("21.00")
    texto = str(valor).strip().rstrip("%").strip().replace(",", ".")
    if not texto:
        return Decimal("21.00")
    try:
        numero = round(float(texto), 2)
    except ValueError:
        raise ValueError(f"alicuota_iva inválida: '{valor}'")
    if numero not in ALICUOTAS_IVA_PERMITIDAS:
        raise ValueError(
            f"alicuota_iva inválida ({numero}); valores permitidos: 0, 10.5, 21"
        )
    return Decimal(f"{numero:.2f}")


def _parsear_especificaciones_excel(valor) -> list[dict]:
    """
    Parsea `especificaciones_tecnicas` desde Excel soportando:
    - Vacío/NaN -> []
    - JSON válido: [{"grupo": "...", "items": [{"clave": "...", "valor": "..."}]}]
    - Texto compacto: "Grupo: Clave=Valor | Clave2=Valor2; Grupo2: Clave3=Valor3" (o saltos de línea)
    """
    if valor is None or pd.isna(valor):
        return []
    texto = str(valor).strip()
    if not texto:
        return []

    if texto.startswith("["):
        try:
            return _validar_especificaciones_tecnicas(texto)
        except HTTPException as exc:
            raise ValueError(str(exc.detail))

    grupos_parseados: list[dict] = []
    bloques = [b.strip() for b in texto.replace("\n", ";").split(";") if b.strip()]
    for bloque in bloques:
        if ":" not in bloque:
            raise ValueError(
                f"especificaciones_tecnicas inválidas en '{bloque[:40]}': use 'Grupo: Clave=Valor | Clave2=Valor2' o JSON"
            )
        nombre_grupo, resto = bloque.split(":", 1)
        items_bloque: list[dict] = []
        for par in resto.split("|"):
            par_limpio = par.strip()
            if not par_limpio:
                continue
            if "=" not in par_limpio:
                raise ValueError(
                    f"especificaciones_tecnicas inválidas en '{par_limpio[:40]}': se esperaba 'Clave=Valor'"
                )
            clave, val = par_limpio.split("=", 1)
            items_bloque.append({"clave": clave.strip(), "valor": val.strip()})
        grupos_parseados.append({"grupo": nombre_grupo.strip(), "items": items_bloque})

    try:
        return _validar_especificaciones_tecnicas(grupos_parseados)
    except HTTPException as exc:
        raise ValueError(str(exc.detail))


# Importación masiva de productos desde un archivo Excel (.xlsx)
@app.post("/api/productos/importar")
async def importar_productos_excel(
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    contenido = await leer_y_validar_xlsx(archivo, max_bytes=max_bytes)

    try:
        wb = openpyxl.load_workbook(BytesIO(contenido), read_only=True, data_only=True)
        try:
            ws = wb.active
            if ws is None:
                df = pd.DataFrame()
            else:
                filas_iter = ws.iter_rows(values_only=True)
                cabeceras = next(filas_iter, None)
                if cabeceras is None:
                    df = pd.DataFrame()
                else:
                    filas_datos: list[tuple] = []
                    for fila in filas_iter:
                        if all(c is None or str(c).strip() == "" for c in fila):
                            continue
                        filas_datos.append(fila)
                        if len(filas_datos) > settings.max_excel_rows:
                            raise HTTPException(
                                status_code=400,
                                detail=(
                                    f"El archivo supera el máximo permitido de {settings.max_excel_rows} filas."
                                ),
                            )
                    df = pd.DataFrame(filas_datos, columns=list(cabeceras))
        finally:
            wb.close()
    except HTTPException:
        raise
    except Exception:
        logger.warning("No se pudo parsear el archivo Excel subido", exc_info=True)
        raise HTTPException(
            status_code=400,
            detail="No se pudo leer el archivo Excel. Verificá que sea un .xlsx válido.",
        )

    df.columns = [_normalizar_columna_excel(col) for col in df.columns]

    faltantes = [col for col in ("nombre", "precio") if col not in df.columns]
    if faltantes:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Faltan columnas obligatorias: {', '.join(faltantes)}. "
                "Cabeceras obligatorias: nombre, precio. "
                "Opcionales: descripcion, stock, categoria, marca, envio_gratis, cuotas_sin_interes, alicuota_iva, especificaciones_tecnicas, imagen_url"
            ),
        )

    creados = 0
    actualizados = 0
    errores: list[dict] = []
    cache_categorias: dict[str, int] = {}
    columna_imagen_excel = next(
        (
            col
            for col in (
                "imagen_url",
                "imagenes_urls",
                "imagenes_url",
                "url_imagen",
                "imagen_principal",
                "imagen",
                "imagenes",
                "foto",
                "url_foto",
            )
            if col in df.columns
        ),
        None,
    )
    columnas_imagen_extra = [
        col
        for col in (
            "imagen_url_2",
            "imagen_url_3",
            "imagen_url_4",
            "imagen_url_5",
            "imagen_url_6",
        )
        if col in df.columns
    ]

    for numero_fila, (_, fila) in enumerate(df.iterrows(), start=2):
        nombre_producto = ""
        clave_categoria: str | None = None
        categoria_id: int | None = None

        try:
            # Un savepoint por fila: si falla, solo se revierte esa fila.
            with db.begin_nested():
                nombre_val = fila.get("nombre", "")
                nombre_producto = str(nombre_val).strip() if pd.notna(nombre_val) else ""
                if not nombre_producto:
                    raise ValueError("el nombre está vacío")

                precio_val = fila.get("precio", 0.0)
                if pd.isna(precio_val) or not str(precio_val).strip():
                    raise ValueError("el precio está vacío")
                precio_num = float(str(precio_val).strip())
                if precio_num < 0:
                    raise ValueError("el precio no puede ser negativo")
                precio = Decimal(str(precio_num))

                stock_val = fila.get("stock", 0)
                stock = int(float(str(stock_val).strip())) if pd.notna(stock_val) and str(stock_val).strip() else 0
                if stock < 0:
                    raise ValueError("el stock no puede ser negativo")

                descripcion_val = fila.get("descripcion", "")
                descripcion: str | None = str(descripcion_val).strip() if pd.notna(descripcion_val) else ""
                if not descripcion:
                    descripcion = None

                marca_val = fila.get("marca") if "marca" in df.columns else None
                marca: str | None = str(marca_val).strip() if pd.notna(marca_val) else ""
                if not marca:
                    marca = None
                elif len(marca) > 80:
                    raise ValueError("la marca no puede superar los 80 caracteres")

                envio_gratis_val = fila.get("envio_gratis") if "envio_gratis" in df.columns else None
                envio_gratis = _parsear_envio_gratis_excel(envio_gratis_val)

                cuotas_val = (
                    fila.get("cuotas_sin_interes")
                    if "cuotas_sin_interes" in df.columns
                    else None
                )
                cuotas_sin_interes = _parsear_cuotas_excel(cuotas_val)

                alicuota_val = (
                    fila.get("alicuota_iva")
                    if "alicuota_iva" in df.columns
                    else None
                )
                alicuota_iva = _parsear_alicuota_iva_excel(alicuota_val)

                especs_val = (
                    fila.get("especificaciones_tecnicas")
                    if "especificaciones_tecnicas" in df.columns
                    else None
                )
                especificaciones_tecnicas = _parsear_especificaciones_excel(especs_val)

                urls_imagen_excel: list[str] = []
                if columna_imagen_excel is not None:
                    imagen_excel_val = fila.get(columna_imagen_excel)
                    if imagen_excel_val is not None and pd.notna(imagen_excel_val):
                        for u in _parsear_urls_imagen_externa(str(imagen_excel_val)):
                            if u not in urls_imagen_excel:
                                urls_imagen_excel.append(u)
                for col_extra in columnas_imagen_extra:
                    val_extra = fila.get(col_extra)
                    if val_extra is not None and pd.notna(val_extra):
                        for u in _parsear_urls_imagen_externa(str(val_extra)):
                            if u not in urls_imagen_excel:
                                urls_imagen_excel.append(u)
                urls_imagen_excel = urls_imagen_excel[:MAX_IMAGENES_POR_PRODUCTO]

                categoria_val = fila.get("categoria", "")
                categoria_nombre = str(categoria_val).strip() if pd.notna(categoria_val) else ""
                if categoria_nombre and categoria_nombre.lower() != "general":
                    clave_categoria = categoria_nombre.lower()

                    if clave_categoria in cache_categorias:
                        categoria_id = cache_categorias[clave_categoria]
                    else:
                        categoria = db.scalars(
                            select(Categoria).where(func.lower(func.trim(Categoria.nombre)) == clave_categoria)
                        ).first()
                        if not categoria:
                            categoria = Categoria(
                                nombre=categoria_nombre,
                                orden=_siguiente_orden_categoria(db),
                            )
                            db.add(categoria)
                            db.flush()
                        categoria_id = categoria.id

                producto_existente = db.scalars(
                    select(Producto)
                    .options(selectinload(Producto.imagenes))
                    .where(
                        Producto.activo == True,
                        func.lower(func.trim(Producto.nombre)) == nombre_producto.lower(),
                    )
                ).first()

                if producto_existente is not None:
                    producto_existente.precio = precio
                    if "stock" in df.columns:
                        producto_existente.stock = stock
                    if "categoria" in df.columns and categoria_nombre:
                        producto_existente.categoria_id = categoria_id
                    if "descripcion" in df.columns and descripcion is not None:
                        producto_existente.descripcion = descripcion
                    if "marca" in df.columns:
                        producto_existente.marca = marca
                    if "envio_gratis" in df.columns:
                        producto_existente.envio_gratis = envio_gratis
                    if "cuotas_sin_interes" in df.columns:
                        producto_existente.cuotas_sin_interes = cuotas_sin_interes
                    if "alicuota_iva" in df.columns:
                        producto_existente.alicuota_iva = alicuota_iva
                    if "especificaciones_tecnicas" in df.columns and especificaciones_tecnicas:
                        producto_existente.especificaciones_tecnicas = especificaciones_tecnicas

                    urls_ya_asociadas = {img.url for img in producto_existente.imagenes}
                    cantidad_actual = len(producto_existente.imagenes)
                    orden_siguiente = (
                        max((img.orden for img in producto_existente.imagenes), default=-1) + 1
                    )
                    for url_img in urls_imagen_excel:
                        if cantidad_actual >= MAX_IMAGENES_POR_PRODUCTO:
                            break
                        if url_img in urls_ya_asociadas:
                            continue
                        db.add(
                            ProductoImagen(
                                producto_id=producto_existente.id,
                                url=url_img,
                                orden=orden_siguiente,
                            )
                        )
                        urls_ya_asociadas.add(url_img)
                        orden_siguiente += 1
                        cantidad_actual += 1
                    db.flush()
                    fue_actualizado = True
                else:
                    producto = Producto(
                        nombre=nombre_producto,
                        precio=precio,
                        stock=stock,
                        categoria_id=categoria_id,
                        descripcion=descripcion,
                        marca=marca,
                        envio_gratis=envio_gratis,
                        cuotas_sin_interes=cuotas_sin_interes,
                        alicuota_iva=alicuota_iva,
                        especificaciones_tecnicas=especificaciones_tecnicas,
                        activo=True,
                    )
                    db.add(producto)
                    db.flush()

                    for idx_img, url_img in enumerate(urls_imagen_excel):
                        db.add(
                            ProductoImagen(
                                producto_id=producto.id,
                                url=url_img,
                                orden=idx_img,
                            )
                        )
                    if urls_imagen_excel:
                        db.flush()
                    fue_actualizado = False

            if clave_categoria and categoria_id is not None:
                cache_categorias.setdefault(clave_categoria, categoria_id)
            if fue_actualizado:
                actualizados += 1
            else:
                creados += 1

        except ValueError as exc:
            errores.append({
                "fila": numero_fila,
                "nombre": nombre_producto or None,
                "error": str(exc),
            })
        except Exception:
            logger.exception("Error interno procesando fila %s de importación Excel", numero_fila)
            errores.append({
                "fila": numero_fila,
                "nombre": nombre_producto or None,
                "error": "No se pudo procesar esta fila.",
            })

    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Error guardando productos importados desde Excel")
        raise HTTPException(
            status_code=500,
            detail="Error interno al guardar los productos importados.",
        )

    return {
        "total_filas": int(len(df)),
        "creados": creados,
        "actualizados": actualizados,
        "errores": len(errores),
        "detalle_errores": errores,
    }


@app.delete("/api/productos/{producto_id}")
def eliminar_producto(
    producto_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    producto.activo = False
    db.commit()
    return {"mensaje": "Producto eliminado correctamente"}


@app.put("/api/admin/productos/{producto_id}", response_model=ProductoOut)
@app.put("/api/productos/{producto_id}", response_model=ProductoOut)
async def actualizar_producto(
    producto_id: int,
    request: Request,
    nombre: str = Form(None),
    precio: float | None = Form(None, ge=0),
    stock: int | None = Form(None, ge=0),
    categoria_id: str | None = Form(None),
    descripcion: str = Form(None),
    marca: str | None = Form(None),
    envio_gratis: bool | None = Form(None),
    cuotas_sin_interes: int | None = Form(None),
    max_cuotas: str | None = Form(None),
    alicuota_iva: str | None = Form(None),
    especificaciones_tecnicas: str | None = Form(None),
    imagen_url: str | None = Form(None),
    imagenes_urls: str | None = Form(None),
    activo: bool = Form(None),
    imagenes_existentes: str = Form(default="[]"),
    images: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    if nombre is not None:
        producto.nombre = nombre
    if precio is not None:
        if not math.isfinite(precio):
            raise HTTPException(status_code=422, detail="El precio debe ser un número finito >= 0")
        producto.precio = Decimal(str(precio))
    if stock is not None:
        producto.stock = stock

    form_data = await request.form()
    categoria_enviada = "categoria_id" in form_data
    categoria_raw = form_data.get("categoria_id") if categoria_enviada else None
    categoria_str = categoria_raw if isinstance(categoria_raw, str) else categoria_id
    if categoria_enviada:
        _, cat_id_final = _parsear_categoria_id_form(categoria_str or "", db)
        producto.categoria_id = cat_id_final
    elif categoria_id is not None:
        actualizar_cat, cat_id_final = _parsear_categoria_id_form(categoria_id, db)
        if actualizar_cat:
            producto.categoria_id = cat_id_final

    if "marca" in form_data:
        marca_raw = form_data.get("marca")
        producto.marca = _normalizar_marca(marca_raw if isinstance(marca_raw, str) else marca)
    elif marca is not None:
        producto.marca = _normalizar_marca(marca)

    if envio_gratis is not None:
        producto.envio_gratis = bool(envio_gratis)

    if cuotas_sin_interes is not None:
        producto.cuotas_sin_interes = _validar_cuotas_sin_interes(cuotas_sin_interes)

    if "max_cuotas" in form_data:
        max_cuotas_raw = form_data.get("max_cuotas")
        max_cuotas_str = (
            max_cuotas_raw.strip()
            if isinstance(max_cuotas_raw, str)
            else (max_cuotas.strip() if isinstance(max_cuotas, str) else "")
        )
        if not max_cuotas_str:
            producto.max_cuotas = None
        else:
            try:
                max_cuotas_int = int(max_cuotas_str)
            except ValueError:
                raise HTTPException(
                    status_code=422,
                    detail="max_cuotas debe ser un número entero válido",
                )
            config_pagos = await asyncio.to_thread(_obtener_config_pagos_mp)
            producto.max_cuotas = _validar_max_cuotas(
                max_cuotas_int, config_pagos["cuotas_disponibles"]
            )
    elif max_cuotas is not None and max_cuotas.strip():
        try:
            max_cuotas_int = int(max_cuotas.strip())
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="max_cuotas debe ser un número entero válido",
            )
        config_pagos = await asyncio.to_thread(_obtener_config_pagos_mp)
        producto.max_cuotas = _validar_max_cuotas(
            max_cuotas_int, config_pagos["cuotas_disponibles"]
        )

    if "alicuota_iva" in form_data:
        alicuota_raw = form_data.get("alicuota_iva")
        alicuota_str = alicuota_raw if isinstance(alicuota_raw, str) else alicuota_iva
        if alicuota_str is not None and alicuota_str.strip() != "":
            producto.alicuota_iva = _validar_alicuota_iva(alicuota_str)
    elif alicuota_iva is not None:
        producto.alicuota_iva = _validar_alicuota_iva(alicuota_iva)

    if "especificaciones_tecnicas" in form_data:
        especs_raw = form_data.get("especificaciones_tecnicas")
        especs_str = especs_raw if isinstance(especs_raw, str) else especificaciones_tecnicas
        producto.especificaciones_tecnicas = _validar_especificaciones_tecnicas(especs_str)
    elif especificaciones_tecnicas is not None:
        producto.especificaciones_tecnicas = _validar_especificaciones_tecnicas(especificaciones_tecnicas)

    if descripcion is not None:
        producto.descripcion = descripcion
    if activo is not None:
        producto.activo = activo

    # Procesar imágenes existentes (solo eliminar si `imagenes_existentes` vino explícitamente en FormData)
    if "imagenes_existentes" in form_data:
        try:
            ids_mantener = json.loads(imagenes_existentes)
        except Exception:
            ids_mantener = [img.id for img in producto.imagenes]
    else:
        ids_mantener = [img.id for img in producto.imagenes]

    # Validar URLs externas y archivos nuevos ANTES de borrar imágenes previas o escribir en disco
    imagen_url_raw = form_data.get("imagen_url") if "imagen_url" in form_data else imagen_url
    imagen_url_str = imagen_url_raw if isinstance(imagen_url_raw, str) else imagen_url
    imagenes_urls_raw = form_data.get("imagenes_urls") if "imagenes_urls" in form_data else imagenes_urls
    imagenes_urls_str = imagenes_urls_raw if isinstance(imagenes_urls_raw, str) else imagenes_urls

    urls_nuevas: list[str] = []
    try:
        for campo_raw in (imagen_url_str, imagenes_urls_str):
            if campo_raw and campo_raw.strip():
                for u in _parsear_urls_imagen_externa(campo_raw):
                    if u not in urls_nuevas:
                        urls_nuevas.append(u)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Calcular imágenes conservadas y marcar las eliminadas (el borrado físico ocurre post-commit)
    imagenes_actuales = list(producto.imagenes)
    urls_conservadas: set[str] = set()
    urls_a_eliminar_post_commit: list[str] = []
    imagenes_a_borrar_bd: list[ProductoImagen] = []
    for img in imagenes_actuales:
        if img.id not in ids_mantener:
            if img.url.startswith("/static/"):
                urls_a_eliminar_post_commit.append(img.url)
            imagenes_a_borrar_bd.append(img)
        else:
            urls_conservadas.add(img.url)

    cupo_nuevos_archivos = max(0, MAX_IMAGENES_POR_PRODUCTO - len(urls_conservadas))
    nuevas_imagenes_validadas: list[tuple[bytes, str]] = []
    if cupo_nuevos_archivos > 0 and any(imagen.filename for imagen in images):
        max_bytes = get_settings().max_upload_mb * 1024 * 1024
        for imagen in images:
            if len(nuevas_imagenes_validadas) >= cupo_nuevos_archivos:
                break
            if not imagen.filename:
                continue
            contenido_img, ext = await leer_y_validar_imagen_async(
                imagen,
                allowed_exts=ALLOWED_IMAGE_EXTS,
                max_bytes=max_bytes,
                ext_error_detail="Formato de imagen no permitido. Usá JPG, JPEG, PNG, WebP o GIF.",
            )
            nuevas_imagenes_validadas.append((contenido_img, ext))

    # Aplicar cambios en BD y escribir archivos nuevos con rollback seguro
    nuevos_archivos_guardados: list[str] = []
    try:
        for img in imagenes_a_borrar_bd:
            db.delete(img)
        for img in imagenes_actuales:
            if img.id in ids_mantener:
                img.orden = ids_mantener.index(img.id)

        db.flush()

        orden_base = len(urls_conservadas)
        if nuevas_imagenes_validadas:
            os.makedirs(IMAGES_DIR, exist_ok=True)
            for contenido_img, ext in nuevas_imagenes_validadas:
                nombre_archivo = f"{uuid.uuid4().hex}{ext}"
                destino = Path(IMAGES_DIR).resolve() / nombre_archivo
                with open(destino, "wb") as buffer:
                    buffer.write(contenido_img)
                url_local = f"/static/images/{nombre_archivo}"
                nuevos_archivos_guardados.append(url_local)
                db.add(
                    ProductoImagen(
                        producto_id=producto.id,
                        url=url_local,
                        orden=orden_base,
                    )
                )
                urls_conservadas.add(url_local)
                orden_base += 1

        for url_ext in urls_nuevas:
            if orden_base >= MAX_IMAGENES_POR_PRODUCTO:
                break
            if url_ext in urls_conservadas:
                continue
            db.add(
                ProductoImagen(
                    producto_id=producto.id,
                    url=url_ext,
                    orden=orden_base,
                )
            )
            urls_conservadas.add(url_ext)
            orden_base += 1

        db.commit()
    except Exception:
        db.rollback()
        for url_limpiar in nuevos_archivos_guardados:
            _eliminar_archivo_imagen_producto_local(url_limpiar)
        raise

    # Solo tras COMMIT exitoso eliminamos de disco los archivos quitados por el usuario
    for url_vieja in urls_a_eliminar_post_commit:
        if url_vieja not in urls_conservadas:
            _eliminar_archivo_imagen_producto_local(url_vieja)
            logger.info("Imagen eliminada individualmente de producto %s: %s", producto.id, url_vieja)
    db.expire_all()
    actualizado = db.scalars(
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.id == producto_id)
    ).first()
    return actualizado or producto


@app.patch("/api/productos/{producto_id}/stock", response_model=ProductoOut)
def actualizar_stock(
    producto_id: int,
    stock: int = Form(ge=0),
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    with db.begin():
        producto = db.scalars(
            select(Producto)
            .where(Producto.id == producto_id)
            .with_for_update()
        ).first()
        if not producto:
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        producto.stock = stock

    db.expire_all()
    actualizado = db.scalars(
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.id == producto_id)
    ).first()
    return actualizado or producto


class ProductoRevertirIn(BaseModel):
    nombre: str | None = None
    precio: Decimal | None = Field(default=None, ge=0)
    descripcion: str | None = None
    categoria_id: int | None = None
    marca: str | None = None
    envio_gratis: bool | None = None
    cuotas_sin_interes: int | None = None
    max_cuotas: int | None = None
    alicuota_iva: float | None = None
    especificaciones_tecnicas: list[dict] | None = None
    activo: bool | None = None
    stock_delta: int | None = None


class ProductoRevertirOut(BaseModel):
    producto: ProductoOut
    categoria_omitida: bool = False
    detail: str


@app.post(
    "/api/admin/productos/{producto_id}/revertir",
    response_model=ProductoRevertirOut,
)
def revertir_cambio_producto(
    producto_id: int,
    payload: ProductoRevertirIn,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    campos_enviados = payload.model_fields_set

    producto = db.scalars(
        select(Producto)
        .options(selectinload(Producto.categoria_rel), selectinload(Producto.imagenes))
        .where(Producto.id == producto_id)
        .with_for_update()
    ).first()
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    if "nombre" in campos_enviados:
        nombre_limpio = (payload.nombre or "").strip()
        if not nombre_limpio:
            raise HTTPException(status_code=400, detail="El nombre del producto no puede estar vacío")
        producto.nombre = nombre_limpio

    if "precio" in campos_enviados:
        if payload.precio is None:
            raise HTTPException(status_code=400, detail="El precio del producto no puede ser nulo")
        producto.precio = payload.precio

    if "descripcion" in campos_enviados:
        producto.descripcion = payload.descripcion

    if "marca" in campos_enviados:
        producto.marca = _normalizar_marca(payload.marca)

    if "envio_gratis" in campos_enviados:
        if payload.envio_gratis is None:
            raise HTTPException(status_code=400, detail="envio_gratis no puede ser nulo")
        producto.envio_gratis = bool(payload.envio_gratis)

    if "cuotas_sin_interes" in campos_enviados:
        if payload.cuotas_sin_interes is None:
            raise HTTPException(status_code=400, detail="cuotas_sin_interes no puede ser nulo")
        producto.cuotas_sin_interes = _validar_cuotas_sin_interes(payload.cuotas_sin_interes)

    if "max_cuotas" in campos_enviados:
        if payload.max_cuotas is None:
            producto.max_cuotas = None
        else:
            config_pagos = _obtener_config_pagos_mp()
            producto.max_cuotas = _validar_max_cuotas(
                payload.max_cuotas, config_pagos["cuotas_disponibles"]
            )

    if "alicuota_iva" in campos_enviados:
        if payload.alicuota_iva is None:
            raise HTTPException(status_code=400, detail="alicuota_iva no puede ser nulo")
        producto.alicuota_iva = _validar_alicuota_iva(payload.alicuota_iva)

    if "especificaciones_tecnicas" in campos_enviados:
        producto.especificaciones_tecnicas = _validar_especificaciones_tecnicas(
            payload.especificaciones_tecnicas or []
        )

    if "activo" in campos_enviados:
        if payload.activo is None:
            raise HTTPException(status_code=400, detail="El estado activo no puede ser nulo")
        producto.activo = payload.activo

    categoria_omitida = False
    if "categoria_id" in campos_enviados:
        if payload.categoria_id is None:
            producto.categoria_id = None
        else:
            categoria_previa = db.get(Categoria, payload.categoria_id)
            if categoria_previa is not None:
                producto.categoria_id = categoria_previa.id
            else:
                producto.categoria_id = None
                categoria_omitida = True

    if "stock_delta" in campos_enviados and payload.stock_delta is not None and payload.stock_delta != 0:
        stock_resultante = producto.stock + payload.stock_delta
        if stock_resultante < 0:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Conflicto de inventario: no se puede revertir el stock de '{producto.nombre}' "
                    f"(stock actual {producto.stock}, delta {payload.stock_delta:+d}) debido a ventas concurrentes."
                ),
            )
        producto.stock = stock_resultante

    db.commit()
    db.expire(producto, ["categoria_rel"])
    # Recargar relaciones para respuesta limpia
    producto_actualizado = db.scalars(
        select(Producto)
        .options(selectinload(Producto.categoria_rel), selectinload(Producto.imagenes))
        .where(Producto.id == producto_id)
    ).first()

    detalle = f"Cambio revertido en '{producto_actualizado.nombre}'."
    if categoria_omitida:
        detalle += " La categoría anterior ya no existe, por lo que quedó en 'General'."

    return ProductoRevertirOut(
        producto=ProductoOut.model_validate(producto_actualizado),
        categoria_omitida=categoria_omitida,
        detail=detalle,
    )


@dataclass(frozen=True)
class ResultadoConfirmacionOrden:
    orden: Orden | None
    confirmada: bool
    ya_estaba_pagada: bool = False
    motivo: str | None = None


def _parsear_direccion_envio(direccion_envio: str | None) -> dict:
    if not direccion_envio:
        return {}
    try:
        direccion = json.loads(direccion_envio)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El campo direccion_envio debe contener un JSON válido.",
        ) from exc
    if not isinstance(direccion, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El campo direccion_envio debe contener un objeto JSON.",
        )
    return direccion


def _extraer_costo_tarifa(tarifa: dict) -> Decimal:
    if not isinstance(tarifa, dict):
        raise HTTPException(status_code=502, detail="La cotización de envío no es válida")

    for clave in ("tarifaConIva", "tarifaConIVA", "tarifa"):
        valor = tarifa.get(clave)
        if valor is None:
            continue
        try:
            costo = Decimal(str(valor))
        except Exception as exc:
            raise HTTPException(status_code=502, detail="La cotización de envío no es válida") from exc
        if costo < 0:
            raise HTTPException(status_code=502, detail="La cotización de envío no es válida")
        return costo

    raise HTTPException(status_code=502, detail="La cotización de envío no incluyó un costo válido")


def cancelar_orden_y_restaurar_stock(
    db: Session,
    orden_id: int,
    estados_permitidos: tuple[str, ...] = ("pendiente",),
    nuevo_estado: str = "cancelado",
    payment_id: str | None = None,
) -> bool:
    with db.begin():
        orden = db.scalars(
            select(Orden)
            .options(selectinload(Orden.items))
            .where(Orden.id == orden_id)
            .with_for_update()
        ).unique().first()

        if orden is None or orden.estado not in estados_permitidos:
            return False

        if (
            payment_id is not None
            and orden.id_pago is not None
            and str(orden.id_pago) != str(payment_id)
        ):
            logger.info(
                "Evento ignorado: pago %s no aplicado a orden %s",
                payment_id,
                orden_id,
            )
            return False

        _restaurar_stock_items(db, orden.items)

        orden.estado = nuevo_estado
        orden.estado_envio = None

        logger.info("Orden %s compensada: stock restaurado y estado=%s", orden_id, nuevo_estado)
        return True


def _compensar_orden_por_fallo_pago(db: Session, orden_id: int, motivo: str) -> None:
    try:
        if not cancelar_orden_y_restaurar_stock(db, orden_id):
            logger.warning("La orden %s no requirió compensación (%s)", orden_id, motivo)
    except Exception:
        db.rollback()
        logger.exception("No se pudo compensar la orden %s (%s)", orden_id, motivo)


ESTADOS_ORDEN_PAGADA_O_POSTERIOR = frozenset({"pagado", "enviado", "entregado"})
ESTADOS_ORDEN_CONFIRMADA_O_REEMBOLSADA = frozenset({
    "pagado",
    "enviado",
    "entregado",
    "reembolso_en_proceso",
    "reembolsado",
})
ESTADOS_REEMBOLSABLES_ADMIN = frozenset({"pagado", "enviado", "entregado"})


def procesar_reembolso_o_contracargo_orden(
    db: Session,
    orden_id: int,
    payment_id: str | None = None,
) -> tuple[bool, str | None, bool]:
    """Marca una orden pagada/enviada/entregada como reembolsada.

    Solo restaura stock si el estado previo era 'pagado' (aún no despachada).
    Retorna (aplicado, estado_previo, stock_restaurado).
    """
    with db.begin():
        orden = db.scalars(
            select(Orden)
            .options(selectinload(Orden.items))
            .where(Orden.id == orden_id)
            .with_for_update(of=Orden)
        ).unique().first()

        if orden is None:
            return False, None, False

        estado_previo = (orden.estado or "").lower()
        if estado_previo not in ESTADOS_REEMBOLSABLES_ADMIN and estado_previo != "reembolso_en_proceso":
            return False, estado_previo, False

        if (
            payment_id is not None
            and orden.id_pago is not None
            and str(orden.id_pago) != str(payment_id)
        ):
            logger.info(
                "Evento reembolso/contracargo ignorado: pago %s no aplicado a orden %s",
                _sanitize_log_value(payment_id, 64),
                orden_id,
            )
            return False, estado_previo, False

        stock_restaurado = False
        if estado_previo == "pagado":
            _restaurar_stock_items(db, orden.items)
            stock_restaurado = True

        orden.estado = "reembolsado"
        orden.estado_envio = None
        logger.info(
            "Orden %s marcada como reembolsada (estado_previo=%s, stock_restaurado=%s)",
            orden_id,
            estado_previo,
            stock_restaurado,
        )
        return True, estado_previo, stock_restaurado


def confirmar_orden_pagada(
    db: Session,
    orden_id: int,
    monto_pagado: Decimal,
    payment_id: str,
    *,
    shipping_amount: Decimal = Decimal("0"),
    total_paid_amount: Decimal | None = None,
    coupon_amount: Decimal = Decimal("0"),
) -> ResultadoConfirmacionOrden:
    with db.begin():
        orden = db.scalars(
            select(Orden)
            .options(
                selectinload(Orden.cliente),
                selectinload(Orden.items).joinedload(ItemOrden.producto),
            )
            .where(Orden.id == orden_id)
            .with_for_update(of=Orden)
        ).unique().first()

        if orden is None:
            return ResultadoConfirmacionOrden(orden=None, confirmada=False, motivo="no_encontrada")

        estado_actual = (orden.estado or "").lower()
        if orden.id_pago is not None and str(orden.id_pago) == str(payment_id):
            if estado_actual in ESTADOS_ORDEN_CONFIRMADA_O_REEMBOLSADA:
                return ResultadoConfirmacionOrden(
                    orden=orden,
                    confirmada=False,
                    ya_estaba_pagada=True,
                    motivo=f"idempotente_{estado_actual}",
                )

        if estado_actual in ESTADOS_ORDEN_PAGADA_O_POSTERIOR:
            return ResultadoConfirmacionOrden(
                orden=orden,
                confirmada=False,
                ya_estaba_pagada=True,
                motivo=f"pago_duplicado_en_{estado_actual}",
            )

        if estado_actual != "pendiente":
            return ResultadoConfirmacionOrden(
                orden=orden,
                confirmada=False,
                motivo=f"estado_{orden.estado}",
            )

        costo_envio_orden = Decimal(orden.costo_envio or 0)
        subtotal_orden = max(Decimal("0"), Decimal(orden.total) - costo_envio_orden)

        # Caso A: transaction_amount cubre por sí solo el total completo de la orden
        # (sin envío o si MP ya incluyó el envío dentro de transaction_amount).
        monto_suficiente = monto_pagado >= orden.total

        # Caso B: Checkout Pro con preference_data["shipments"] separa shipping_amount
        # de transaction_amount. Validamos cada componente y aplicamos guarda anti-doble-conteo
        # contemplando cupones promocionales de MP (total_paid_amount + coupon_amount >= orden.total).
        if (
            not monto_suficiente
            and costo_envio_orden > 0
            and shipping_amount > 0
            and monto_pagado >= subtotal_orden
            and shipping_amount >= costo_envio_orden
            and (monto_pagado + shipping_amount) >= orden.total
        ):
            if total_paid_amount is None or (total_paid_amount + coupon_amount) >= orden.total:
                monto_suficiente = True

        if not monto_suficiente:
            logger.warning(
                "payment.amount_insufficient orden_id=%s payment_id=%s "
                "transaction_amount=%s shipping_amount=%s total_paid_amount=%s coupon_amount=%s "
                "orden_subtotal=%s orden_costo_envio=%s orden_total=%s",
                orden_id,
                _sanitize_log_value(payment_id, 64),
                monto_pagado,
                shipping_amount,
                total_paid_amount,
                coupon_amount,
                subtotal_orden,
                costo_envio_orden,
                orden.total,
            )
            return ResultadoConfirmacionOrden(
                orden=orden,
                confirmada=False,
                motivo="pago_insuficiente",
            )

        orden.estado = "pagado"
        orden.id_pago = payment_id
        return ResultadoConfirmacionOrden(orden=orden, confirmada=True)


def crear_orden_con_reserva(
    db: Session,
    payload: OrdenCreate,
    idempotency_key: str,
    costo_envio: Decimal | None = None,
) -> Orden:
    cantidades: dict[int, int] = defaultdict(int)
    for item in payload.items:
        cantidades[item.producto_id] += item.cantidad

    direccion = _parsear_direccion_envio(payload.direccion_envio)
    cp_envio = ""
    if payload.tipo_envio == "envio_domicilio":
        cp_envio = str(direccion.get("codigo_postal") or "").strip()
        if not cp_envio:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="El código postal es obligatorio para envíos a domicilio.",
            )

    with db.begin():
        productos = db.scalars(
            select(Producto)
            .options(
                selectinload(Producto.imagenes),
                selectinload(Producto.categoria_rel),
            )
            .where(Producto.id.in_(sorted(cantidades)), Producto.activo == True)
            .order_by(Producto.id)
            .with_for_update()
        ).all()
        productos_por_id = {producto.id: producto for producto in productos}

        no_disponibles = [producto_id for producto_id in sorted(cantidades) if producto_id not in productos_por_id]
        if no_disponibles:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uno o más productos ya no están disponibles.",
            )

        todos_envio_gratis = bool(productos_por_id) and all(
            bool(producto.envio_gratis) for producto in productos_por_id.values()
        )
        if payload.tipo_envio != "envio_domicilio" or todos_envio_gratis:
            costo_envio_efectivo = Decimal("0")
        elif costo_envio is None:
            costo_envio_efectivo = Decimal(str(_calcular_tarifa_envio_por_cp(cp_envio)["costo"]))
        else:
            costo_envio_efectivo = max(Decimal("0"), Decimal(str(costo_envio)))

        total = Decimal("0")
        items_para_guardar: list[ItemOrden] = []

        for producto_id in sorted(cantidades):
            cantidad = cantidades[producto_id]
            producto = productos_por_id[producto_id]
            if producto.stock < cantidad:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Lo sentimos, el producto '{producto.nombre}' no tiene stock suficiente. "
                        f"Disponible: {producto.stock}."
                    ),
                )

            precio = Decimal(producto.precio)
            producto.stock -= cantidad
            total += precio * cantidad
            items_para_guardar.append(
                ItemOrden(
                    producto_id=producto.id,
                    cantidad=cantidad,
                    precio_unitario=precio,
                )
            )

        total += costo_envio_efectivo

        usuario = None
        cliente_email = (payload.cliente_email or "").strip().lower()
        if cliente_email:
            usuario = db.scalars(
                select(Usuario).where(func.lower(Usuario.email) == cliente_email)
            ).first()
            if usuario is None:
                nombre_completo = f"{payload.cliente_nombre or ''} {payload.cliente_apellido or ''}".strip()
                try:
                    with db.begin_nested():
                        usuario = Usuario(
                            nombre=nombre_completo,
                            email=cliente_email,
                            telefono=payload.cliente_telefono,
                        )
                        db.add(usuario)
                        db.flush()
                except IntegrityError:
                    usuario = db.scalars(
                        select(Usuario).where(func.lower(Usuario.email) == cliente_email)
                    ).first()
                    if usuario is None:
                        raise

        nueva_orden = Orden(
            total=total,
            items=items_para_guardar,
            tipo_envio=payload.tipo_envio,
            costo_envio=costo_envio_efectivo,
            direccion_envio=payload.direccion_envio,
            usuario_id=usuario.id if usuario else None,
            idempotency_key=idempotency_key,
        )
        db.add(nueva_orden)
        db.flush()

        for item in items_para_guardar:
            item.producto = productos_por_id[item.producto_id]

        return nueva_orden


def _buscar_orden_idempotente(
    db: Session,
    idempotency_key: str,
) -> Orden | None:
    return db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            selectinload(Orden.items)
            .joinedload(ItemOrden.producto)
            .selectinload(Producto.imagenes),
            selectinload(Orden.items)
            .joinedload(ItemOrden.producto)
            .selectinload(Producto.categoria_rel),
        )
        .where(Orden.idempotency_key == idempotency_key)
    ).unique().first()


def _payload_coincide_con_orden(payload: OrdenCreate, orden: Orden) -> bool:
    esperados = sorted((int(item.producto_id), int(item.cantidad)) for item in (orden.items or []))
    recibidos = sorted((int(item.producto_id), int(item.cantidad)) for item in payload.items)
    if esperados != recibidos or payload.tipo_envio != orden.tipo_envio:
        return False
    email_orden = (_extraer_email_orden(orden) or "").strip().lower()
    email_payload = (payload.cliente_email or "").strip().lower()
    return hmac.compare_digest(email_orden, email_payload)


def _resumen_error_mp(mp_response: object) -> tuple[object, object]:
    """Extrae status, error/message y cause resumido de Mercado Pago sin volcar PII del pagador."""
    if not isinstance(mp_response, dict):
        return type(mp_response).__name__, None
    resp = mp_response.get("response")
    error_detail = None
    if isinstance(resp, dict):
        error_code = resp.get("error") or resp.get("status_detail")
        message = resp.get("message")
        if error_code and message and str(error_code).strip() != str(message).strip():
            error_detail = f"{error_code}: {message}"
        else:
            error_detail = error_code or message

        causes = resp.get("cause")
        if isinstance(causes, list) and causes:
            partes_causa: list[str] = []
            for c in causes[:3]:
                if isinstance(c, dict):
                    c_code = c.get("code")
                    c_desc = c.get("description") or c.get("message")
                    if c_code is not None and c_desc:
                        partes_causa.append(f"{c_code}:{c_desc}")
                    elif c_code is not None:
                        partes_causa.append(str(c_code))
                    elif c_desc:
                        partes_causa.append(str(c_desc))
                elif c is not None:
                    partes_causa.append(str(c))
            if partes_causa:
                causa_txt = "; ".join(partes_causa)
                error_detail = f"{error_detail} [cause={causa_txt}]" if error_detail else f"cause={causa_txt}"
    return mp_response.get("status"), error_detail


_CP_ARGENTINO_RE = re.compile(r"^(\d{4}|[A-Za-z]\d{4}[A-Za-z]{3})$")


def _validar_cp_argentino(cp_raw: str) -> str:
    cp = (cp_raw or "").strip().upper()
    if not _CP_ARGENTINO_RE.match(cp):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Código postal inválido. Debe ser de 4 dígitos (ej. 4000) "
                "o CPA de 8 caracteres (ej. T4000AAA)."
            ),
        )
    return cp


def _calcular_tarifa_envio_por_cp(cp_raw: str) -> dict[str, object]:
    cp = (cp_raw or "").strip().upper()
    digitos = cp[1:5] if len(cp) == 8 and cp[0].isalpha() else cp
    if digitos.startswith(("40", "41")):
        return {"costo": 2500, "zona": "Local / Provincial"}
    if digitos.startswith(("1", "2")) or digitos.startswith(("42", "43", "44", "45", "46")):
        return {"costo": 5500, "zona": "Buenos Aires, Centro y NOA"}
    return {"costo": 8000, "zona": "Resto del país"}


@app.get("/api/config/publica")
def obtener_config_publica():
    """Configuración pública del storefront sincronizada con la cuenta de Mercado Pago."""
    return {
        "mp_cuotas_sin_interes": get_settings().mercadopago_cuotas_sin_interes,
    }


@app.get("/api/config/pagos")
async def obtener_config_pagos():
    """Disponibilidad real de cuotas y cuotas sin interés de la cuenta de Mercado Pago (cacheada 30 min)."""
    config = await asyncio.to_thread(_obtener_config_pagos_mp)
    return {
        "cuotas_disponibles": config["cuotas_disponibles"],
        "max_cuotas_sin_interes_cuenta": config["max_cuotas_sin_interes_cuenta"],
    }


# Tarifas de envío dinámicas por prefijo de Código Postal argentino
@app.get("/api/envios/calcular")
@limiter.limit("30/minute")
def calcular_costo_envio(
    request: Request,
    cp: str = Query(..., min_length=4, max_length=12),
):
    cp_valido = _validar_cp_argentino(cp)
    return _calcular_tarifa_envio_por_cp(cp_valido)


# Cotización de envío real vía API de Andreani
@app.get("/api/envios/cotizar")
@limiter.limit("20/minute")
async def endpoint_cotizar_envio(
    request: Request,
    cp_destino: str = Query(..., min_length=4, max_length=12),
    peso: int = Query(default=1000, ge=1, le=100000),
    valor: float = Query(default=0.0, ge=0.0, le=100_000_000.0, allow_inf_nan=False),
):
    """
    Consulta el costo de envío.
    Ejemplo de uso desde el frontend: /api/envios/cotizar?cp_destino=1000&peso=1500&valor=50000
    """
    cp_valido = _validar_cp_argentino(cp_destino)
    if not math.isfinite(valor):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El valor declarado debe ser un número finito válido.",
        )
    tarifa = await cotizar_envio(cp_valido, peso, valor)
    return {"proveedor": "Andreani", "cotizacion": tarifa}


# El retorno solo redirige; el webhook firmado procesa los pagos.
@app.get("/api/mp/retorno/{estado}")
def retorno_mercadopago(
    estado: str,
    external_reference: str | None = Query(default=None),
    rt: str | None = Query(default=None),
    token: str | None = Query(default=None),
):
    frontend_url = get_settings().frontend_url.rstrip("/")
    orden_valida = (
        external_reference.strip()
        if external_reference and external_reference.strip().isdigit()
        else None
    )
    if estado == "success":
        params: dict[str, str] = {}
        if orden_valida:
            params["orden"] = orden_valida
        if rt:
            params["rt"] = rt
        elif token:
            params["token"] = token
        query = f"?{urlencode(params)}" if params else ""
        destino = f"/pago-exitoso{query}"
    elif estado == "pending":
        if orden_valida:
            params = {"orden": orden_valida}
            if rt:
                params["rt"] = rt
            elif token:
                params["token"] = token
            destino = f"/pago-exitoso?{urlencode(params)}"
        else:
            destino = "/mis-compras"
    elif estado == "failure":
        destino = "/checkout?pago=rechazado"
    else:
        destino = "/mis-compras"
    return RedirectResponse(
        url=f"{frontend_url}{destino}",
        status_code=302,
    )

@app.post("/api/ordenes", status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
async def crear_orden(
    request: Request,
    payload: OrdenCreate,
    db: Session = Depends(get_db),
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=16,
        max_length=100,
    ),
):
    # Verificación estricta del Token (resuelto dinámicamente desde settings)
    if not _obtener_mp_access_token():
        logger.error("Token de MercadoPago vacío. Revisa la variable MERCADOPAGO_ACCESS_TOKEN en el archivo .env")
        raise HTTPException(
            status_code=500, 
            detail="La pasarela de pagos no está configurada correctamente en el servidor (Token faltante)."
        )

    idempotency_key = idempotency_key.strip()
    if len(idempotency_key) < 16:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key debe tener al menos 16 caracteres.",
        )

    with db.begin():
        nueva_orden = _buscar_orden_idempotente(db, idempotency_key)

    if nueva_orden is not None:
        if not _payload_coincide_con_orden(payload, nueva_orden):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La Idempotency-Key ya fue utilizada con un payload diferente.",
            )
        if nueva_orden.init_point:
            return {
                "id": nueva_orden.id,
                "init_point": nueva_orden.init_point,
                "comprobante_token": generar_comprobante_token(nueva_orden.id),
            }
        if nueva_orden.estado != "pendiente":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La operación asociada a esta Idempotency-Key ya no puede reanudarse.",
            )

    settings = get_settings()
    public_api_url = settings.public_api_url.rstrip("/")
    if not es_public_api_url_valida(public_api_url):
        raise HTTPException(
            status_code=500,
            detail=(
                "PUBLIC_API_URL debe ser una URL HTTPS pública accesible por "
                "Mercado Pago; no puede ser localhost."
            ),
        )

    if nueva_orden is None:
        dir_data = _parsear_direccion_envio(payload.direccion_envio)
        costo_envio: Decimal | None = Decimal("0")
        if payload.tipo_envio == "envio_domicilio":
            cp = str(dir_data.get("codigo_postal") or "").strip()
            if not cp:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="El código postal es obligatorio para envíos a domicilio.",
                )
            producto_ids_orden = sorted({item.producto_id for item in payload.items})
            with db.begin():
                filas_envio = db.execute(
                    select(Producto.id, Producto.envio_gratis).where(
                        Producto.id.in_(producto_ids_orden),
                        Producto.activo == True,
                    )
                ).all()
            todos_envio_gratis = (
                len(filas_envio) == len(producto_ids_orden)
                and all(bool(es_gratis) for _, es_gratis in filas_envio)
            )
            if todos_envio_gratis:
                # Si todos los ítems tienen envío gratis, evitar cotización externa;
                # crear_orden_con_reserva revalida bajo FOR UPDATE en PostgreSQL.
                costo_envio = None
            else:
                try:
                    tarifa = await cotizar_envio(cp, 2000, 0.0)
                except HTTPException:
                    raise
                except Exception:
                    logger.exception(
                        "No se pudo cotizar el envío a domicilio para el CP %s",
                        _sanitize_log_value(cp, max_len=20),
                    )
                    raise HTTPException(status_code=502, detail="No se pudo cotizar el envío")
                costo_envio = _extraer_costo_tarifa(tarifa)

        try:
            nueva_orden = crear_orden_con_reserva(
                db,
                payload,
                idempotency_key=idempotency_key,
                costo_envio=costo_envio,
            )
        except IntegrityError:
            db.rollback()
            with db.begin():
                nueva_orden = _buscar_orden_idempotente(db, idempotency_key)

            if nueva_orden is None:
                raise
            if not _payload_coincide_con_orden(payload, nueva_orden):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="La Idempotency-Key ya fue utilizada con un payload diferente.",
                )
            if nueva_orden.init_point:
                return {
                    "id": nueva_orden.id,
                    "init_point": nueva_orden.init_point,
                    "comprobante_token": generar_comprobante_token(nueva_orden.id),
                }
            if nueva_orden.estado != "pendiente":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="La operación asociada a esta Idempotency-Key ya no puede reanudarse.",
                )

    orden_id = nueva_orden.id
    dir_data = _parsear_direccion_envio(nueva_orden.direccion_envio)

    items_mp: list[dict] = []
    for item in nueva_orden.items:
        nombre_prod = str(item.producto.nombre)
        descripcion_prod = ((item.producto.descripcion or "").strip() or nombre_prod)[:256]
        item_mp: dict = {
            "id": str(item.producto_id),
            "title": nombre_prod[:256],
            "description": descripcion_prod,
            "category_id": _mapear_categoria_mp(item.producto.categoria),
            "quantity": int(item.cantidad),
            "unit_price": round(float(item.precio_unitario), 2),
            "currency_id": "ARS",
        }
        picture_url = _resolver_picture_url_mp(item.producto.imagen_url, public_api_url)
        if picture_url:
            item_mp["picture_url"] = picture_url
        items_mp.append(item_mp)

    payer_data: dict = {}
    if payload.cliente_email:
        payer_data["email"] = payload.cliente_email

    if payload.cliente_nombre:
        payer_data["name"] = payload.cliente_nombre
    if payload.cliente_apellido:
        payer_data["surname"] = payload.cliente_apellido

    # Separar area_code y number para teléfonos argentinos (sin inventar si es ambiguo)
    phone_mp = _parsear_telefono_argentino_mp(payload.cliente_telefono)
    if phone_mp:
        payer_data["phone"] = phone_mp

    # Poblar identification (DNI/CUIT) tanto en envío a domicilio como retiro en local
    dni_raw = payload.cliente_dni or dir_data.get("dni_destinatario")
    if dni_raw:
        solo_numeros_dni = "".join(filter(str.isdigit, str(dni_raw)))
        if 7 <= len(solo_numeros_dni) <= 11:
            payer_data["identification"] = {
                "type": "CUIT" if len(solo_numeros_dni) == 11 else "DNI",
                "number": solo_numeros_dni,
            }

    if dir_data.get("calle") or dir_data.get("codigo_postal"):
        address_mp: dict = {}
        cp_val = str(dir_data.get("codigo_postal") or "").strip()
        calle_val = str(dir_data.get("calle") or "").strip()
        if cp_val:
            address_mp["zip_code"] = cp_val
        if calle_val:
            address_mp["street_name"] = calle_val
        num_str = str(dir_data.get("numero") or "").strip()
        if num_str.isdigit() and int(num_str) > 0:
            address_mp["street_number"] = int(num_str)
        if address_mp:
            payer_data["address"] = address_mp

    config_pagos_mp = await asyncio.to_thread(_obtener_config_pagos_mp)
    cuotas_disponibles_mp = config_pagos_mp["cuotas_disponibles"]
    cuotas_por_item = [
        _resolver_cuotas_efectivas_producto(item.producto, cuotas_disponibles_mp)
        for item in nueva_orden.items
        if item.producto is not None
    ]
    max_cuotas_orden = (
        min(cuotas_por_item)
        if cuotas_por_item
        else max(cuotas_disponibles_mp)
    )

    comprobante_token = generar_comprobante_token(orden_id)
    retorno_token = generar_retorno_token(orden_id)
    ahora_utc = datetime.now(timezone.utc)
    fecha_creacion = nueva_orden.fecha_creacion or ahora_utc
    if fecha_creacion.tzinfo is None:
        fecha_creacion = fecha_creacion.replace(tzinfo=timezone.utc)
    base_expiracion = max(fecha_creacion, ahora_utc)
    preference_data: dict = {
        "items": items_mp,
        "statement_descriptor": "ELECTROSTORE",
        "binary_mode": bool(settings.mercadopago_binary_mode),
        "payment_methods": {
            "excluded_payment_types": [
                {"id": "ticket"},
                {"id": "atm"},
            ],
            "installments": int(max_cuotas_orden),
        },
        "back_urls": {
            "success": f"{public_api_url}/api/mp/retorno/success?{urlencode({'rt': retorno_token})}",
            "failure": f"{public_api_url}/api/mp/retorno/failure",
            "pending": f"{public_api_url}/api/mp/retorno/pending?{urlencode({'rt': retorno_token})}",
        },
        "auto_return": "approved",
        "external_reference": str(orden_id),
        "expires": True,
        "expiration_date_to": (
            base_expiracion + timedelta(minutes=ORDEN_PENDIENTE_TTL_MINUTOS)
        ).isoformat(timespec="milliseconds"),
    }
    if settings.mercadopago_send_notification_url:
        preference_data["notification_url"] = (
            f"{public_api_url}/webhook/mercadopago?source_news=webhooks"
        )
    if nueva_orden.costo_envio > 0:
        preference_data["shipments"] = {
            "cost": round(float(nueva_orden.costo_envio), 2),
            "mode": "not_specified",
        }
    if payer_data:
        preference_data["payer"] = payer_data

    # Creación segura de preferencia con timeout acotado fuera del event loop
    pref_request_options = _mp_request_options(
        timeout_s=MP_PREFERENCE_TIMEOUT_SECONDS,
        max_retries=MP_PREFERENCE_MAX_RETRIES,
        idempotency_key=f"pref-orden-{orden_id}",
    )
    try:
        preference_response = await asyncio.to_thread(
            _obtener_mp_sdk().preference().create,
            preference_data,
            request_options=pref_request_options,
        )
    except Exception as e:
        logger.exception("Error creando preferencia de Mercado Pago para la orden %s: %s", orden_id, str(e))
        raise HTTPException(
            status_code=503,
            detail=(
                "Error de comunicación con la pasarela de pagos. "
                "Reintente con la misma Idempotency-Key."
            ),
        )

    if not isinstance(preference_response, dict) or preference_response.get("status") not in [200, 201]:
        mp_status, mp_err = _resumen_error_mp(preference_response)
        logger.error(
            "Mercado Pago rechazó la preferencia de la orden %s (status=%s, error=%s)",
            orden_id,
            mp_status,
            mp_err,
        )
        # Error permanente 4xx de MP (excluyendo 408/429 transitorios): liberar stock de inmediato
        if isinstance(mp_status, int) and 400 <= mp_status < 500 and mp_status not in {408, 429}:
            _compensar_orden_por_fallo_pago(db, orden_id, f"mp_preference_http_{mp_status}")
        raise HTTPException(status_code=502, detail="Mercado Pago no aceptó la creación de la preferencia")

    respuesta_mp = preference_response.get("response") or {}
    if not isinstance(respuesta_mp, dict):
        mp_status, mp_err = _resumen_error_mp(preference_response)
        logger.error(
            "Respuesta inválida de Mercado Pago para la orden %s (status=%s, error=%s)",
            orden_id,
            mp_status,
            mp_err,
        )
        raise HTTPException(status_code=502, detail="Mercado Pago devolvió una respuesta inválida")

    preference_id = respuesta_mp.get("id")
    es_produccion = (settings.environment or "").strip().lower() == "production"
    if es_produccion:
        init_point = respuesta_mp.get("init_point")
    elif settings.mercadopago_use_sandbox:
        init_point = respuesta_mp.get("sandbox_init_point") or respuesta_mp.get("init_point")
    else:
        init_point = respuesta_mp.get("init_point") or respuesta_mp.get("sandbox_init_point")

    if not _es_init_point_mercadopago_valido(init_point):
        mp_status, mp_err = _resumen_error_mp(preference_response)
        logger.error(
            "Mercado Pago devolvió un init_point ausente o no oficial para la orden %s (status=%s, error=%s)",
            orden_id,
            mp_status,
            mp_err,
        )
        raise HTTPException(status_code=502, detail="Mercado Pago no devolvió un enlace de pago válido")

    if preference_id is not None:
        nueva_orden.preferencia_id = str(preference_id)
    nueva_orden.init_point = str(init_point)
    db.commit()

    return {
        "id": orden_id,
        "init_point": nueva_orden.init_point,
        "comprobante_token": comprobante_token,
    }


def _validar_firma_webhook(request: Request) -> str:
    x_signature = (request.headers.get("x-signature") or "").strip()
    x_request_id = (request.headers.get("x-request-id") or "").strip()
    data_id = (request.query_params.get("data.id") or "").strip()

    settings = get_settings()
    secret_obj = settings.mercadopago_webhook_secret
    secret = secret_obj.get_secret_value() if secret_obj else ""
    if not secret:
        logger.error("MERCADOPAGO_WEBHOOK_SECRET no está configurado")
        raise HTTPException(
            status_code=500,
            detail="La validación de firma del webhook no está configurada",
        )

    try:
        validate_webhook_signature(
            x_signature or None,
            x_request_id or None,
            data_id or None,
            secret,
            tolerance_seconds=settings.mercadopago_webhook_tolerance_seconds,
        )
    except WebhookSignatureError as exc:
        if exc.reason == "missing_headers":
            logger.warning("Webhook rechazado: faltan x-signature o x-request-id")
            raise HTTPException(status_code=403, detail="Firma de webhook ausente") from exc
        logger.warning(
            "Webhook rechazado: firma inválida (%s, request-id=%s)",
            _sanitize_log_value(exc.reason, max_len=64),
            _sanitize_log_value(x_request_id),
        )
        raise HTTPException(status_code=403, detail="Firma de webhook inválida") from exc

    return data_id


@dataclass(frozen=True)
class ResultadoPago:
    resultado: str
    orden_id: int | None = None
    payment_status: str | None = None
    payment_id: str | None = None
    error: bool = False
    detalle_error: str | None = None


def _parsear_decimal_mp_opcional(raw_value: object, *, permitir_cero: bool = True) -> Decimal | None:
    """Parsea un monto opcional proveniente de Mercado Pago validando finitud y signo no negativo."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    try:
        valor = Decimal(str(raw_value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not valor.is_finite():
        return None
    if valor < 0 or (not permitir_cero and valor == 0):
        return None
    return valor


def _reembolsar_pago_no_aplicable(
    payment_id: str,
    orden_id: int,
) -> ResultadoPago:
    payment_id_raw = str(payment_id).strip()
    payment_id_mp: int | str = (
        int(payment_id_raw) if payment_id_raw.isdigit() else payment_id_raw
    )
    refund_options = _mp_request_options(
        timeout_s=MP_REFUND_TIMEOUT_SECONDS,
        max_retries=MP_REFUND_MAX_RETRIES,
        idempotency_key=f"auto-refund-{payment_id_raw}",
    )
    detalle_error: str | None = None
    try:
        refund = _obtener_mp_sdk().refund().create(
            payment_id_mp,
            {},
            request_options=refund_options,
        )
        aceptado = (
            isinstance(refund, dict)
            and refund.get("status") in (200, 201)
        )
        if not aceptado:
            mp_status, mp_err = _resumen_error_mp(refund)
            mp_err_safe = _sanitize_log_value(mp_err, 256)
            detalle_error = f"status={mp_status}, error={mp_err_safe}"
            logger.error(
                "Mercado Pago rechazó el reembolso automático orden_id=%s payment_id=%s (status=%s, error=%s)",
                orden_id,
                _sanitize_log_value(payment_id_raw, 64),
                mp_status,
                mp_err_safe,
            )
    except Exception as exc:
        logger.exception("No se pudo reembolsar pago no aplicable %s", payment_id_raw)
        aceptado = False
        detalle_error = f"exception={type(exc).__name__}"

    return ResultadoPago(
        resultado="refunded" if aceptado else "error",
        orden_id=orden_id,
        payment_status="approved",
        payment_id=payment_id_raw,
        error=not aceptado,
        detalle_error=detalle_error,
    )


async def _ejecutar_reembolso_no_aplicable_background(
    payment_id: str,
    orden_id: int,
    motivo: str,
) -> None:
    """Ejecuta el reembolso automático fuera del request del webhook para garantizar SLA < 22s."""
    res = await asyncio.to_thread(_reembolsar_pago_no_aplicable, payment_id, orden_id)
    if res.error:
        detalle_safe = _sanitize_log_value(res.detalle_error or "sin_detalle", 256)
        logger.error(
            "payment.auto_refund_failed orden_id=%s payment_id=%s motivo=%s detalle=%s",
            orden_id,
            _sanitize_log_value(payment_id, 64),
            _sanitize_log_value(motivo, 64),
            detalle_safe,
        )
        await enviar_alerta_evento_pago_admin(
            orden_id,
            payment_id,
            "auto_refund_failed",
            (
                f"No se pudo completar el reembolso automático del pago no aplicable "
                f"(motivo: {motivo}; respuesta MP: {detalle_safe}). "
                f"Requiere reembolso manual desde el panel de Mercado Pago."
            ),
        )


_PAYMENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _procesar_pago_mercadopago(
    db: Session,
    payment_id: str,
    background_tasks: BackgroundTasks,
) -> ResultadoPago:
    payment_id_str = str(payment_id or "")
    if not _PAYMENT_ID_RE.match(payment_id_str):
        logger.warning(
            "security.invalid_payment_id payment_id=%s",
            _sanitize_log_value(payment_id_str, max_len=80),
        )
        return ResultadoPago(
            resultado="invalid",
            payment_id=payment_id_str,
            error=True,
        )
    payment_request_options = _mp_request_options(
        timeout_s=MP_PAYMENT_TIMEOUT_SECONDS,
        max_retries=MP_PAYMENT_MAX_RETRIES,
    )
    try:
        payment_response = _obtener_mp_sdk().payment().get(
            payment_id_str,
            request_options=payment_request_options,
        )
    except Exception:
        logger.exception("Error consultando el pago %s en Mercado Pago", payment_id_str)
        return ResultadoPago(
            resultado="error",
            payment_id=payment_id_str,
            error=True,
        )

    if not isinstance(payment_response, dict) or payment_response.get("status") != 200:
        mp_status, mp_err = _resumen_error_mp(payment_response)
        logger.error(
            "Mercado Pago no devolvió el pago %s (status=%s, error=%s)",
            payment_id_str,
            mp_status,
            mp_err,
        )
        return ResultadoPago(
            resultado="error",
            payment_id=payment_id_str,
            error=True,
        )

    payment = payment_response.get("response") or {}
    if not isinstance(payment, dict):
        logger.error("Respuesta de pago inválida para %s", payment_id_str)
        return ResultadoPago(
            resultado="error",
            payment_id=payment_id_str,
            error=True,
        )

    external_reference = payment.get("external_reference")
    payment_status = payment.get("status")

    if not external_reference or not str(external_reference).isdigit():
        logger.warning("Pago %s sin external_reference válido: %s", payment_id_str, external_reference)
        return ResultadoPago(
            resultado="ignored",
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    orden_id = int(external_reference)

    es_produccion = (get_settings().environment or "").strip().lower() == "production"
    live_mode = payment.get("live_mode")
    if es_produccion and live_mode is not True:
        logger.error(
            "security.mp_non_live_payment_in_production payment_id=%s orden_id=%s live_mode=%s",
            _sanitize_log_value(payment_id_str, 64),
            orden_id,
            _sanitize_log_value(live_mode, 16),
        )
        return ResultadoPago(
            resultado="ignored_non_live",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
            error=False,
        )

    if payment_status == "approved":
        currency_id = (payment.get("currency_id") or "").strip().upper()
        if currency_id != "ARS":
            logger.error(
                "security.mp_currency_mismatch payment_id=%s orden_id=%s currency_id=%s expected=ARS",
                _sanitize_log_value(payment_id_str, 64),
                orden_id,
                _sanitize_log_value(currency_id, 16),
            )
            return ResultadoPago(
                resultado="invalid_currency",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
                error=False,
            )

        raw_amount = payment.get("transaction_amount")
        monto_pagado = _parsear_decimal_mp_opcional(raw_amount, permitir_cero=False)
        if monto_pagado is None:
            logger.error(
                "security.mp_invalid_transaction_amount payment_id=%s orden_id=%s raw_amount=%s",
                _sanitize_log_value(payment_id_str, 64),
                orden_id,
                _sanitize_log_value(raw_amount, 32),
            )
            return ResultadoPago(
                resultado="invalid_amount",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
                error=False,
            )

        shipping_amount_mp = (
            _parsear_decimal_mp_opcional(payment.get("shipping_amount"), permitir_cero=True)
            or Decimal("0")
        )
        coupon_amount_mp = (
            _parsear_decimal_mp_opcional(payment.get("coupon_amount"), permitir_cero=True)
            or Decimal("0")
        )
        tx_details = payment.get("transaction_details")
        total_paid_amount_mp = (
            _parsear_decimal_mp_opcional(tx_details.get("total_paid_amount"), permitir_cero=True)
            if isinstance(tx_details, dict)
            else None
        )

        resultado = confirmar_orden_pagada(
            db,
            orden_id,
            monto_pagado,
            payment_id_str,
            shipping_amount=shipping_amount_mp,
            total_paid_amount=total_paid_amount_mp,
            coupon_amount=coupon_amount_mp,
        )

        if resultado.orden is None:
            logger.error("Orden %s no encontrada para el pago aprobado %s", orden_id, payment_id_str)
            background_tasks.add_task(
                _ejecutar_reembolso_no_aplicable_background,
                payment_id_str,
                orden_id,
                "orden_no_encontrada",
            )
            return ResultadoPago(
                resultado="refund_scheduled",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
            )

        if resultado.ya_estaba_pagada:
            if str(resultado.orden.id_pago) == str(payment_id_str):
                logger.info(
                    "El pago %s ya estaba aplicado a la orden %s (estado=%s)",
                    payment_id_str,
                    orden_id,
                    resultado.orden.estado,
                )
                return ResultadoPago(
                    resultado="already_paid",
                    orden_id=orden_id,
                    payment_status=payment_status,
                    payment_id=payment_id_str,
                )
            background_tasks.add_task(
                _ejecutar_reembolso_no_aplicable_background,
                payment_id_str,
                orden_id,
                "pago_duplicado_otro_id",
            )
            return ResultadoPago(
                resultado="refund_scheduled",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
            )

        if not resultado.confirmada:
            logger.error(
                "Pago aprobado %s para orden %s no confirmable (%s). Se programa reembolso automático.",
                payment_id_str,
                orden_id,
                resultado.motivo,
            )
            background_tasks.add_task(
                _ejecutar_reembolso_no_aplicable_background,
                payment_id_str,
                orden_id,
                resultado.motivo or "no_confirmable",
            )
            return ResultadoPago(
                resultado="refund_scheduled",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
            )

        orden = resultado.orden

        for item in orden.items:
            producto = item.producto
            if producto is None:
                continue

            if producto.stock == 0:
                background_tasks.add_task(
                    enviar_alerta_stock_agotado,
                    producto.id,
                    producto.nombre,
                )
                logger.warning("PRODUCTO AGOTADO: %s (ID: %s)", producto.nombre, producto.id)
            elif producto.stock < LOW_STOCK_THRESHOLD:
                background_tasks.add_task(
                    enviar_alerta_stock_bajo,
                    producto.id,
                    producto.nombre,
                    producto.stock,
                )
                logger.warning(
                    "Alerta stock bajo: %s (ID: %s) - Stock: %s",
                    producto.nombre,
                    producto.id,
                    producto.stock,
                )

        items_para_email = [
            {
                "cantidad": item.cantidad,
                "producto_nombre": item.producto.nombre if item.producto else "Producto eliminado",
                "precio_unitario": float(item.precio_unitario),
            }
            for item in orden.items
        ]

        cliente = orden.cliente
        cliente_data = {
            "nombre": cliente.nombre if cliente else "",
            "apellido": "",
            "email": cliente.email if cliente else "",
            "telefono": (cliente.telefono or "") if cliente else "",
        }

        detalles_venta = {
            "orden_id": orden.id,
            "total": float(orden.total),
            "tipo_envio": orden.tipo_envio,
            "items": items_para_email,
            "cliente": cliente_data,
            "direccion_envio": orden.direccion_envio,
        }

        background_tasks.add_task(enviar_alerta_venta, detalles_venta)
        if cliente and (cliente.email or "").strip():
            orden_snapshot = _snapshot_orden_para_pdf(orden)
            background_tasks.add_task(
                generar_y_enviar_comprobante_background,
                orden_snapshot,
                cliente.email,
                cliente.nombre or "",
                orden.estado,
                float(orden.total),
                es_reembolso=False,
            )
        logger.info("Orden %s marcada como pagada sin volver a descontar stock", orden_id)
        return ResultadoPago(
            resultado="ok",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    if payment_status == "rejected":
        status_detail = _sanitize_log_value(payment.get("status_detail"), 64)
        logger.info(
            "Pago %s rechazado (status_detail=%s) para orden %s; se mantiene la reserva dentro del TTL para permitir reintento en Checkout Pro",
            payment_id_str,
            status_detail,
            orden_id,
        )
        return ResultadoPago(
            resultado="rejected_retryable",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    if payment_status in {"cancelled", "expired"}:
        cancelada = cancelar_orden_y_restaurar_stock(
            db,
            orden_id,
            payment_id=payment_id_str,
        )
        logger.info(
            "Pago %s con estado %s. Orden %s compensada=%s",
            payment_id_str,
            payment_status,
            orden_id,
            cancelada,
        )
        return ResultadoPago(
            resultado="cancelled" if cancelada else "noop",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    if payment_status in {"refunded", "charged_back"}:
        raw_total = payment.get("transaction_amount")
        raw_refunded = payment.get("transaction_amount_refunded")
        es_reembolso_parcial = False
        if raw_total is not None and raw_refunded is not None:
            try:
                total_dec = Decimal(str(raw_total))
                refunded_dec = Decimal(str(raw_refunded))
                if Decimal("0") < refunded_dec < total_dec:
                    es_reembolso_parcial = True
            except (InvalidOperation, ValueError, TypeError):
                pass

        if es_reembolso_parcial:
            logger.warning(
                "payment.partial_refund orden_id=%s payment_id=%s refunded=%s total=%s",
                orden_id,
                _sanitize_log_value(payment_id_str, 64),
                _sanitize_log_value(raw_refunded, 32),
                _sanitize_log_value(raw_total, 32),
            )
            background_tasks.add_task(
                enviar_alerta_evento_pago_admin,
                orden_id,
                payment_id_str,
                "partial_refund",
                f"Se recibió un reembolso parcial ({raw_refunded} de {raw_total} ARS). Requiere revisión manual; no se restauró el stock automáticamente.",
            )
            return ResultadoPago(
                resultado="partial_refund_alert",
                orden_id=orden_id,
                payment_status=payment_status,
                payment_id=payment_id_str,
            )

        reembolsada, estado_previo, stock_restaurado = procesar_reembolso_o_contracargo_orden(
            db,
            orden_id,
            payment_id=payment_id_str,
        )
        if reembolsada:
            if estado_previo == "reembolso_en_proceso":
                background_tasks.add_task(
                    enviar_alerta_evento_pago_admin,
                    orden_id,
                    payment_id_str,
                    f"{payment_status}_recovered",
                    (
                        "Se recuperó una orden que quedó interrumpida en estado 'reembolso_en_proceso' "
                        "al recibir la confirmación desde Mercado Pago. No se restauró stock automáticamente; "
                        "revisar inventario manualmente."
                    ),
                )
            elif payment_status == "charged_back" or estado_previo in {"enviado", "entregado"}:
                background_tasks.add_task(
                    enviar_alerta_evento_pago_admin,
                    orden_id,
                    payment_id_str,
                    payment_status,
                    (
                        f"Orden marcada como reembolsada desde estado previo '{estado_previo}'. "
                        f"Stock restaurado automáticamente: {'Sí' if stock_restaurado else 'No (orden ya despachada/entregada)'}."
                    ),
                )
            try:
                orden_reemb = _cargar_orden_para_comprobante(db, orden_id)
                if (
                    orden_reemb
                    and orden_reemb.cliente
                    and (orden_reemb.cliente.email or "").strip()
                ):
                    orden_reemb_snapshot = _snapshot_orden_para_pdf(orden_reemb)
                    background_tasks.add_task(
                        generar_y_enviar_comprobante_background,
                        orden_reemb_snapshot,
                        orden_reemb.cliente.email,
                        orden_reemb.cliente.nombre or "",
                        orden_reemb.estado,
                        float(orden_reemb.total),
                        es_reembolso=True,
                    )
            except Exception:
                logger.exception(
                    "Error preparando comprobante ANULADO - REEMBOLSADO post-commit para orden %s",
                    orden_id,
                )
        logger.info(
            "Pago %s con estado %s. Orden %s reembolsada=%s (estado_previo=%s, stock_restaurado=%s)",
            payment_id_str,
            payment_status,
            orden_id,
            reembolsada,
            estado_previo,
            stock_restaurado,
        )
        return ResultadoPago(
            resultado="refunded" if reembolsada else "noop",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    if payment_status == "in_mediation":
        logger.warning(
            "payment.in_mediation orden_id=%s payment_id=%s",
            orden_id,
            _sanitize_log_value(payment_id_str, 64),
        )
        background_tasks.add_task(
            enviar_alerta_evento_pago_admin,
            orden_id,
            payment_id_str,
            "in_mediation",
            "El comprador inició una disputa / mediación en Mercado Pago. Revisar documentación de entrega en el panel de MP.",
        )
        return ResultadoPago(
            resultado="in_mediation",
            orden_id=orden_id,
            payment_status=payment_status,
            payment_id=payment_id_str,
        )

    logger.info(
        "Pago %s en estado %s; la orden %s conserva la reserva de stock",
        payment_id_str,
        payment_status,
        orden_id,
    )
    return ResultadoPago(
        resultado="pending",
        orden_id=orden_id,
        payment_status=payment_status,
        payment_id=payment_id_str,
    )


@app.post("/webhook/mercadopago")
@app.post("/api/webhooks/mercadopago")
@limiter.limit("600/minute")
async def mercadopago_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    data_id_firmado = _validar_firma_webhook(request)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="El cuerpo del webhook no es JSON válido")

    if not isinstance(body, dict):
        return Response(status_code=200)

    topic_or_type = body.get("type") or body.get("topic") or ""
    data_raw = body.get("data")
    data_obj = data_raw if isinstance(data_raw, dict) else {}
    action_raw = body.get("action")
    action_str = str(action_raw)[:64] if isinstance(action_raw, str) and action_raw else None

    payment_id = None
    if topic_or_type == "payment":
        payment_id = data_obj.get("id") or body.get("id")
    elif action_raw in {"payment.created", "payment.updated"}:
        payment_id = data_obj.get("id")
    if not payment_id:
        return Response(status_code=200)

    payment_id_str = str(payment_id)
    if data_id_firmado.lower() != payment_id_str.lower():
        raise HTTPException(status_code=403, detail="ID de firma no coincide con el cuerpo")

    if not _PAYMENT_ID_RE.match(payment_id_str):
        logger.warning(
            "security.webhook_invalid_payment_id payment_id=%s method=%s path=%s ip=%s",
            _sanitize_log_value(payment_id_str, max_len=80),
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
        raise HTTPException(status_code=400, detail="Identificador de pago inválido")

    x_request_id = (request.headers.get("x-request-id") or "").strip()[:128]
    if x_request_id:
        evento_previo = db.scalars(
            select(WebhookEvento).where(WebhookEvento.request_id == x_request_id)
        ).first()
        db.rollback()
        if evento_previo is not None:
            logger.info(
                "webhook.duplicate_request_id_ignored request_id=%s payment_id=%s resultado_previo=%s",
                _sanitize_log_value(x_request_id, 64),
                _sanitize_log_value(payment_id_str, 64),
                _sanitize_log_value(evento_previo.resultado, 32),
            )
            return Response(status_code=200)

    try:
        resultado = await asyncio.to_thread(
            _procesar_pago_mercadopago,
            db,
            payment_id_str,
            background_tasks,
        )
    except Exception as exc:
        logger.exception("Error temporal procesando el pago %s desde el webhook", payment_id)
        raise HTTPException(
            status_code=503,
            detail="Error temporal procesando el pago",
        ) from exc

    if resultado.error or resultado.resultado == "error":
        raise HTTPException(status_code=503, detail="Error temporal procesando el pago")

    if x_request_id:
        try:
            with db.begin():
                db.add(
                    WebhookEvento(
                        request_id=x_request_id,
                        payment_id=payment_id_str,
                        action=action_str,
                        payment_status=(resultado.payment_status or "")[:64] or None,
                        resultado=(resultado.resultado or "ok")[:64],
                    )
                )
        except IntegrityError:
            db.rollback()
            logger.info(
                "webhook.duplicate_request_id_race request_id=%s payment_id=%s",
                _sanitize_log_value(x_request_id, 64),
                _sanitize_log_value(payment_id_str, 64),
            )

    return Response(status_code=200)


def _revertir_reembolso_en_proceso(
    db: Session,
    orden_id: int,
    estado_previo_original: str,
    estado_envio_original: str | None,
) -> None:
    try:
        with db.begin():
            orden = db.scalars(
                select(Orden)
                .where(Orden.id == orden_id)
                .with_for_update(of=Orden)
            ).first()
            if orden is not None and (orden.estado or "").lower() == "reembolso_en_proceso":
                orden.estado = estado_previo_original
                orden.estado_envio = estado_envio_original
    except Exception:
        db.rollback()
        logger.exception(
            "No se pudo revertir estado reembolso_en_proceso para orden %s",
            orden_id,
        )


@app.post("/api/ordenes/{orden_id}/reembolso")
async def reembolsar_orden(
    request: Request,
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estado_previo_original = ""
    estado_envio_original: str | None = None
    en_proceso_marcado = False
    try:
        # Paso 1: Transacción corta solo sobre Orden (sin LEFT OUTER JOIN en FOR UPDATE)
        # Marca 'reembolso_en_proceso' para evitar llamadas concurrentes duplicadas a MP
        with db.begin():
            orden = db.scalars(
                select(Orden)
                .options(selectinload(Orden.items))
                .where(Orden.id == orden_id)
                .with_for_update(of=Orden)
            ).unique().first()

            if orden is None or not orden.id_pago:
                raise HTTPException(
                    status_code=404,
                    detail="Orden no encontrada o sin pago registrado",
                )

            estado_actual = (orden.estado or "").lower()
            if estado_actual in {"reembolsado", "refunded"}:
                return {
                    "mensaje": "La orden ya estaba reembolsada",
                    "status": "success",
                    "comprobante_enviado": False,
                }
            if estado_actual == "reembolso_en_proceso":
                raise HTTPException(
                    status_code=409,
                    detail="Ya existe un reembolso en proceso para esta orden",
                )
            if estado_actual not in ESTADOS_REEMBOLSABLES_ADMIN:
                raise HTTPException(
                    status_code=409,
                    detail=f"No se puede reembolsar una orden en estado {orden.estado}",
                )

            estado_previo_original = estado_actual
            estado_envio_original = orden.estado_envio
            payment_id_raw = str(orden.id_pago).strip()
            orden.estado = "reembolso_en_proceso"
            en_proceso_marcado = True

        # Paso 2: Llamada HTTP externa fuera de la transacción de BD y fuera del event loop
        payment_id_mp: int | str = int(payment_id_raw) if payment_id_raw.isdigit() else payment_id_raw
        refund_options = _mp_request_options(
            timeout_s=MP_REFUND_TIMEOUT_SECONDS,
            max_retries=MP_REFUND_MAX_RETRIES,
            idempotency_key=f"refund-orden-{orden_id}-{payment_id_raw}",
        )
        try:
            refund_info = await asyncio.to_thread(
                _obtener_mp_sdk().refund().create,
                payment_id_mp,
                {},
                request_options=refund_options,
            )
        except Exception:
            _revertir_reembolso_en_proceso(
                db, orden_id, estado_previo_original, estado_envio_original
            )
            en_proceso_marcado = False
            logger.exception("Error creando reembolso en Mercado Pago para payment_id %s", payment_id_raw)
            raise HTTPException(
                status_code=503,
                detail="Error de comunicación con la pasarela de pagos",
            )

        if (
            not isinstance(refund_info, dict)
            or refund_info.get("status") not in (200, 201)
        ):
            _revertir_reembolso_en_proceso(
                db, orden_id, estado_previo_original, estado_envio_original
            )
            en_proceso_marcado = False
            mp_status, mp_err = _resumen_error_mp(refund_info)
            logger.error(
                "Mercado Pago rechazó el reembolso para orden %s payment_id=%s (status=%s, error=%s)",
                orden_id,
                _sanitize_log_value(payment_id_raw, 64),
                mp_status,
                mp_err,
            )
            raise HTTPException(status_code=502, detail="Mercado Pago rechazó el reembolso")

        # Paso 3: Transacción corta para consolidar estado y restaurar stock solo si estaba 'pagado'
        stock_restaurado = False
        with db.begin():
            orden = db.scalars(
                select(Orden)
                .options(selectinload(Orden.items))
                .where(Orden.id == orden_id)
                .with_for_update(of=Orden)
            ).unique().first()

            if orden is None:
                raise HTTPException(status_code=404, detail="Orden no encontrada")

            estado_en_cierre = (orden.estado or "").lower()
            if estado_en_cierre in {"reembolsado", "refunded"}:
                return {
                    "mensaje": "La orden ya estaba reembolsada",
                    "status": "success",
                    "comprobante_enviado": False,
                }

            if estado_previo_original == "pagado":
                _restaurar_stock_items(db, orden.items)
                stock_restaurado = True

            orden.estado = "reembolsado"
            orden.estado_envio = None
            en_proceso_marcado = False

        logger.info(
            "audit.admin_order_refunded orden_id=%s previous_status=%s stock_restored=%s result=reembolsado method=%s path=%s ip=%s",
            orden_id,
            _sanitize_log_value(estado_previo_original, 32),
            stock_restaurado,
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        if en_proceso_marcado and estado_previo_original:
            _revertir_reembolso_en_proceso(
                db, orden_id, estado_previo_original, estado_envio_original
            )
        logger.exception("Error en proceso de reembolso para orden %s", orden_id)
        raise HTTPException(status_code=500, detail="Error al procesar el reembolso")

    # Post-commit y fuera de bloqueos de BD: envío no bloqueante del comprobante ANULADO - REEMBOLSADO
    comprobante_enviado = False
    try:
        orden_reemb = _cargar_orden_para_comprobante(db, orden_id)
        if (
            orden_reemb
            and orden_reemb.cliente
            and (orden_reemb.cliente.email or "").strip()
        ):
            pdf_bytes = generar_comprobante_pdf_bytes(orden_reemb)
            comprobante_enviado = await enviar_comprobante_email_seguro(
                orden_id=orden_reemb.id,
                destinatario=orden_reemb.cliente.email,
                nombre_cliente=orden_reemb.cliente.nombre or "",
                estado_orden=orden_reemb.estado,
                total=float(orden_reemb.total),
                pdf_bytes=pdf_bytes,
                es_reembolso=True,
            )
    except Exception:
        logger.exception(
            "Error post-commit enviando comprobante ANULADO - REEMBOLSADO de orden %s",
            orden_id,
        )
        comprobante_enviado = False

    return {
        "mensaje": "Reembolso procesado",
        "status": "success",
        "comprobante_enviado": comprobante_enviado,
    }


def _cargar_orden_para_comprobante(db: Session, orden_id: int) -> Orden | None:
    return db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == orden_id)
    ).unique().first()


def _emitir_comprobante_pdf_response(orden_id: int, db: Session) -> StreamingResponse:
    orden = _cargar_orden_para_comprobante(db, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    if (orden.estado or "").lower() not in ESTADOS_COMPROBANTE_HABILITADOS:
        raise HTTPException(
            status_code=409,
            detail=f"El comprobante no está disponible para órdenes en estado '{orden.estado}'",
        )

    pdf_bytes = generar_comprobante_pdf_bytes(orden)
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="comprobante_orden_{orden_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/admin/ordenes/{orden_id}/comprobante.pdf")
def descargar_comprobante_admin(
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    return _emitir_comprobante_pdf_response(orden_id, db)


@app.post("/api/admin/ordenes/{orden_id}/reenviar-comprobante")
async def reenviar_comprobante_admin(
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    orden = _cargar_orden_para_comprobante(db, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    estado_norm = (orden.estado or "").lower()
    if estado_norm not in ESTADOS_COMPROBANTE_HABILITADOS:
        raise HTTPException(
            status_code=409,
            detail=f"El comprobante no está disponible para órdenes en estado '{orden.estado}'",
        )

    destinatario = (orden.cliente.email or "").strip() if orden.cliente else ""
    if not destinatario:
        raise HTTPException(
            status_code=400,
            detail="La orden no tiene un correo electrónico de cliente registrado",
        )

    es_reembolso = estado_norm == "reembolsado"
    pdf_bytes = generar_comprobante_pdf_bytes(orden)

    try:
        await enviar_comprobante_email(
            orden_id=orden.id,
            destinatario=destinatario,
            nombre_cliente=(orden.cliente.nombre or "") if orden.cliente else "",
            estado_orden=orden.estado,
            total=float(orden.total),
            pdf_bytes=pdf_bytes,
            es_reembolso=es_reembolso,
        )
    except Exception:
        logger.exception("Error SMTP al reenviar comprobante de orden %s", orden_id)
        raise HTTPException(
            status_code=502,
            detail="No se pudo enviar el comprobante por correo electrónico",
        )

    return {
        "mensaje": "Comprobante enviado por correo electrónico",
        "comprobante_enviado": True,
        "orden_id": orden.id,
        "destinatario": destinatario,
        "anulado": es_reembolso,
    }


@app.get("/api/ordenes/{orden_id}/comprobante.pdf")
@limiter.limit("20/minute")
def descargar_comprobante_cliente(
    request: Request,
    orden_id: int,
    x_comprobante_token: str | None = Header(default=None, alias="X-Comprobante-Token"),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    # Priorizar cabecera X-Comprobante-Token; mantener fallback por query string para enlaces directos en correos
    token_efectivo = (x_comprobante_token or "").strip() or (token or "").strip() or None
    # Validación criptográfica HMAC en tiempo constante ANTES de consultar la BD (RN-18)
    if not validar_comprobante_token(orden_id, token_efectivo):
        logger.warning(
            "security.comprobante_token_rejected event=comprobante_pdf orden_id=%s method=%s path=%s ip=%s",
            orden_id,
            _sanitize_log_value(request.method, 16),
            _sanitize_log_value(request.url.path),
            _client_ip_segura(request),
        )
        raise HTTPException(
            status_code=403,
            detail="Token de comprobante inválido o ausente",
        )
    return _emitir_comprobante_pdf_response(orden_id, db)


@app.get("/api/ordenes/{orden_id}/factura")
def descargar_factura(
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    return _emitir_comprobante_pdf_response(orden_id, db)


@app.get("/api/ordenes/{orden_id}/etiqueta-envio")
def descargar_etiqueta_envio(
    orden_id: int,
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    orden = db.scalars(
        select(Orden)
        .options(joinedload(Orden.cliente))
        .where(Orden.id == orden_id)
    ).unique().first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    dir_data: dict = {}
    dir_raw: str | None = None
    if orden.direccion_envio:
        try:
            parsed = json.loads(orden.direccion_envio) if isinstance(orden.direccion_envio, str) else orden.direccion_envio
            if isinstance(parsed, dict):
                dir_data = parsed
            else:
                dir_raw = str(parsed)
        except (json.JSONDecodeError, TypeError):
            dir_raw = str(orden.direccion_envio)

    cliente = orden.cliente
    nombre_destinatario = (cliente.nombre if cliente else None) or str(dir_data.get("nombre_destinatario") or "") or "Sin destinatario"

    telefono_dest = dir_data.get("telefono_destinatario") or (cliente.telefono if cliente else None)
    telefono_destinatario = str(telefono_dest) if telefono_dest else "Sin telefono"

    calle = str(dir_data.get("calle") or "").strip()
    numero = str(dir_data.get("numero") or "").strip()
    piso = str(dir_data.get("piso") or "").strip()
    depto = str(dir_data.get("departamento") or "").strip()
    localidad = str(dir_data.get("localidad") or "").strip()
    provincia = str(dir_data.get("provincia") or "").strip()
    cp = str(dir_data.get("codigo_postal") or "").strip()

    if dir_raw:
        direccion_linea = dir_raw
    elif calle:
        partes_dir = [f"{calle} {numero}".strip()]
        if piso:
            partes_dir.append(f"Piso {piso}")
        if depto:
            partes_dir.append(f"Depto {depto}")
        direccion_linea = ", ".join(partes_dir)
    elif orden.tipo_envio == "retiro_local":
        direccion_linea = "Retiro en local"
    else:
        direccion_linea = "Sin direccion registrada"

    partes_ciudad = [p for p in (localidad, provincia) if p]
    ciudad_linea = ", ".join(partes_ciudad)
    if cp:
        ciudad_linea = f"{ciudad_linea} CP {cp}" if ciudad_linea else f"CP {cp}"

    observaciones = str(dir_data.get("indicaciones") or "").strip() or "Sin observaciones."

    pdf = FPDF(format=(100, 150))  # Etiqueta formato térmico
    pdf.add_page()

    # Borde global
    pdf.set_draw_color(15, 23, 42)
    pdf.set_line_width(0.8)
    pdf.rect(2, 2, pdf.w - 4, pdf.h - 4)

    # Cabecera
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("helvetica", size=9, style="B")
    pdf.cell(0, 7, text="ELECTROSTORE - ETIQUETA DE ENVÍO", align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.set_draw_color(148, 163, 184)
    pdf.line(5, pdf.y, pdf.w - 5, pdf.y)
    pdf.ln(2)

    # Datos orden
    fecha_txt = orden.fecha_creacion.strftime("%d/%m/%Y") if orden.fecha_creacion else "-"
    hora_txt = orden.fecha_creacion.strftime("%H:%M") if orden.fecha_creacion else ""
    tipo_envio_txt = orden.tipo_envio.replace("_", " ").title()
    pdf.set_text_color(30, 41, 59)
    pdf.set_font("helvetica", size=7)
    pdf.cell(
        0,
        4,
        text=_pdf_text(f"ORDEN {orden.id} | {fecha_txt} {hora_txt} | {tipo_envio_txt}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.line(5, pdf.y, pdf.w - 5, pdf.y)
    pdf.ln(3)

    # Destinatario
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("helvetica", size=8, style="B")
    pdf.cell(0, 4, text="DESTINATARIO", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    pdf.set_font("helvetica", size=15, style="B")
    pdf.multi_cell(0, 8, text=_pdf_text(nombre_destinatario), align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("helvetica", size=13, style="B")
    pdf.multi_cell(0, 7, text=_pdf_text(direccion_linea), align="L", new_x="LMARGIN", new_y="NEXT")

    if ciudad_linea:
        pdf.set_font("helvetica", size=12, style="B")
        pdf.multi_cell(0, 7, text=_pdf_text(ciudad_linea), align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(1)
    pdf.set_font("helvetica", size=10, style="B")
    pdf.cell(0, 5, text=_pdf_text(f"TEL: {telefono_destinatario}"), new_x="LMARGIN", new_y="NEXT")
    if cp:
        pdf.cell(0, 5, text=_pdf_text(f"CP: {cp}"), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(2)
    pdf.line(5, pdf.y, pdf.w - 5, pdf.y)
    pdf.ln(2)

    # Observaciones
    if observaciones and observaciones.strip() and observaciones.lower() != "sin observaciones.":
        pdf.set_draw_color(245, 158, 11)
        pdf.set_fill_color(254, 251, 233)
        pdf.set_line_width(0.4)
        pdf.set_font("helvetica", size=7, style="B")
        pdf.multi_cell(0, 4, text="INDICACIONES", border="LTR", fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", size=8)
        pdf.multi_cell(0, 5, text=_pdf_text(observaciones), border="LBR", fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        pdf.line(5, pdf.y, pdf.w - 5, pdf.y)
        pdf.ln(1)

    # Código barras simulado
    pdf.set_font("courier", size=13, style="B")
    pdf.cell(0, 6, text=f"*ORDEN-{orden.id}*", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", size=6)
    pdf.cell(0, 3, text="CONTROL DE ENVÍO", align="C", new_x="LMARGIN", new_y="NEXT")

    pdf_bytes = bytes(pdf.output())
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="etiqueta_envio_orden_{orden_id}.pdf"'},
    )


# ============================================
# PROGRAMACIÓN DE TAREAS (CRON)
# ============================================
async def revision_diaria_stock():
    """
    Escanea la base de datos en busca de productos con stock crítico y envía un reporte unificado.
    """
    if not ALERT_EMAIL_RECEIVER:
        return

    # Abrimos una sesión de base de datos manualmente para esta tarea en segundo plano
    db_gen = get_db()
    db = next(db_gen)

    try:
        productos_criticos = db.scalars(
            select(Producto)
            .where(Producto.stock < LOW_STOCK_THRESHOLD, Producto.activo == True)
            .order_by(Producto.stock.asc())
        ).all()

        if not productos_criticos:
            return

        items_html = ""
        for p in productos_criticos:
            color = "#991b1b" if p.stock == 0 else "#92400e"
            fondo = "#fef2f2" if p.stock == 0 else "#fffbeb"
            items_html += f'''
            <tr style="border-bottom: 1px solid #e5e7eb; background: {fondo};">
                <td style="padding: 12px; font-weight: 600; color: {color};">{_esc(p.nombre)}</td>
                <td style="padding: 12px; text-align: center; color: {color};">#{p.id}</td>
                <td style="padding: 12px; text-align: right; font-weight: 700; color: {color};">{p.stock} u.</td>
            </tr>
            '''

        contenido_html = f'''
            <p style="color: #374151; font-size: 15px;">
                Este es el reporte automático diario. Los siguientes artículos requieren reposición:
            </p>
            <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 12px; text-align: left; color: #6b7280; font-size: 12px; text-transform: uppercase;">Producto</th>
                        <th style="padding: 12px; text-align: center; color: #6b7280; font-size: 12px; text-transform: uppercase;">ID</th>
                        <th style="padding: 12px; text-align: right; color: #6b7280; font-size: 12px; text-transform: uppercase;">Stock</th>
                    </tr>
                </thead>
                <tbody>
                    {items_html}
                </tbody>
            </table>
        '''

        mensaje_html = _render_email_html(
            "📊 Reporte Diario de Stock Crítico",
            "#4f46e5 0%, #7c3aed 100%",
            contenido_html,
            "ElectroStore - Sistema de Gestión Automática",
        )

        message = MessageSchema(
            subject=f"📊 Reporte Diario de Stock - {len(productos_criticos)} artículos críticos",
            recipients=[ALERT_EMAIL_RECEIVER], #type: ignore
            body=mensaje_html,
            subtype=MessageType.html
        )
        await fm.send_message(message)
        logger.info(
            "Reporte diario de stock enviado por correo (%d artículos críticos).",
            len(productos_criticos),
        )

    except Exception:
        logger.exception("Error al enviar reporte de stock diario")
    finally:
        db.close()


def _liberar_ordenes_pendientes_expiradas() -> int:
    db = SessionLocal()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(
            minutes=ORDEN_PENDIENTE_TTL_MINUTOS + ORDEN_PENDIENTE_GRACE_MINUTOS
        )
        ordenes_ids = db.scalars(
            select(Orden.id)
            .where(Orden.estado == "pendiente", Orden.fecha_creacion < cutoff)
            .order_by(Orden.id)
        ).all()
        db.rollback()

        canceladas = 0
        for orden_id in ordenes_ids:
            try:
                if cancelar_orden_y_restaurar_stock(db, orden_id):
                    canceladas += 1
            except Exception:
                db.rollback()
                logger.exception("No se pudo liberar la orden pendiente %s", orden_id)

        return canceladas
    except Exception:
        db.rollback()
        logger.exception("Error liberando órdenes pendientes expiradas")
        return 0
    finally:
        db.close()


async def liberar_ordenes_pendientes_expiradas():
    canceladas = await asyncio.to_thread(_liberar_ordenes_pendientes_expiradas)
    if canceladas:
        logger.info("Órdenes pendientes expiradas compensadas: %s", canceladas)


def _depurar_webhook_eventos_antiguos(dias: int | None = None) -> int:
    retencion = max(1, int(WEBHOOK_EVENTOS_RETENCION_DIAS if dias is None else dias))
    cutoff = datetime.now(timezone.utc) - timedelta(days=retencion)
    db = SessionLocal()
    try:
        with db.begin():
            res = db.execute(
                delete(WebhookEvento).where(WebhookEvento.recibido_en < cutoff)
            )
            eliminados = int(res.rowcount or 0)
        return eliminados
    except Exception:
        db.rollback()
        logger.exception("Error depurando registros antiguos de webhook_eventos")
        return 0
    finally:
        db.close()


async def depurar_webhook_eventos_antiguos():
    eliminados = await asyncio.to_thread(_depurar_webhook_eventos_antiguos)
    if eliminados:
        logger.info(
            "Depuración de webhook_eventos completada: %s registros antiguos eliminados (> %s días)",
            eliminados,
            WEBHOOK_EVENTOS_RETENCION_DIAS,
        )


# --- INICIALIZADOR DEL SCHEDULER ---
scheduler = AsyncIOScheduler()

@app.on_event("startup")
def iniciar_tareas_programadas():
    validar_secretos_produccion(get_settings())
    try:
        with SessionLocal() as db:
            _normalizar_orden_categorias(db)
    except Exception:
        logger.exception("Error normalizando orden de categorías en el arranque")
    # Programar la revisión para todos los días a las 08:00 AM
    scheduler.add_job(revision_diaria_stock, 'cron', hour=8, minute=0)
    scheduler.add_job(
        depurar_webhook_eventos_antiguos,
        "cron",
        hour=3,
        minute=30,
        id="depurar_webhook_eventos_antiguos",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        liberar_ordenes_pendientes_expiradas,
        "interval",
        minutes=5,
        id="liberar_ordenes_pendientes_expiradas",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler interno iniciado: revisión de stock diaria, depuración de webhook_eventos y liberación de órdenes pendientes cada 5 minutos."
    )


# ============================================
# DASHBOARD - MÉTRICAS
# ============================================
@app.get("/api/metricas")
def obtener_metricas(
    db: Session = Depends(get_db),
    _admin: None = Depends(verificar_admin),
):
    estados_incluidos = ("pagado", "enviado", "entregado")
    
    fecha_limite = datetime.utcnow() - timedelta(days=30)
    
    query_ingresos = (
        select(
            func.date(Orden.fecha_creacion).label("fecha"),
            func.coalesce(func.sum(Orden.total), 0).label("total")
        )
        .where(Orden.estado.in_(estados_incluidos))
        .where(Orden.fecha_creacion >= fecha_limite)
        .group_by(func.date(Orden.fecha_creacion))
        .order_by(func.date(Orden.fecha_creacion).asc())
    )
    
    resultados_ingresos = db.execute(query_ingresos).all()
    
    ingresos_por_dia = []
    for row in resultados_ingresos:
        fecha_obj = row.fecha
        if fecha_obj:
            if isinstance(fecha_obj, str):
                fecha_str = datetime.strptime(fecha_obj, "%Y-%m-%d").strftime("%d/%m")
            else:
                fecha_str = fecha_obj.strftime("%d/%m")
        else:
            fecha_str = ""
        ingresos_por_dia.append({
            "fecha": fecha_str,
            "total": float(row.total) if row.total is not None else 0
        })
    
    query_top = (
        select(
            Producto.nombre.label("nombre"),
            func.coalesce(func.sum(ItemOrden.cantidad), 0).label("vendidos")
        )
        .join(ItemOrden, ItemOrden.producto_id == Producto.id)
        .join(Orden, Orden.id == ItemOrden.orden_id)
        .where(Orden.estado.in_(estados_incluidos))
        .group_by(Producto.id, Producto.nombre)
        .order_by(desc(func.sum(ItemOrden.cantidad)), Producto.nombre.asc())
        .limit(3)
    )
    
    resultados_top = db.execute(query_top).all()
    
    top_productos = []
    for row in resultados_top:
        top_productos.append({
            "nombre": row.nombre,
            "vendidos": int(row.vendidos) if row.vendidos is not None else 0
        })
    
    return {
        "ingresos_por_dia": ingresos_por_dia,
        "top_productos": top_productos
    }