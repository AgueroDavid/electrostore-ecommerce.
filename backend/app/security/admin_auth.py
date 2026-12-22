"""Autenticación de administrador con sesión firmada en cookie HttpOnly y defensa CSRF."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from typing import Iterable, Literal
from urllib.parse import urlparse

from fastapi import Request

logger = logging.getLogger(__name__)

ADMIN_SESSION_COOKIE_NAME = os.getenv(
    "ADMIN_SESSION_COOKIE_NAME", "electrostore_admin_session"
).strip() or "electrostore_admin_session"

DEFAULT_ADMIN_SESSION_TTL_SECONDS = 43200  # 12 horas
MIN_ADMIN_SESSION_TTL_SECONDS = 300        # 5 minutos
MAX_ADMIN_SESSION_TTL_SECONDS = 86400      # 24 horas

MUTATING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Registro en memoria de nonces revocados al cerrar sesión (nonce -> timestamp exp).
# Válido para despliegue de 1 worker Uvicorn; requiere Redis/almacén compartido al escalar a múltiples workers.
_REVOKED_NONCES_LOCK = threading.Lock()
_REVOKED_NONCES: dict[str, int] = {}


def get_admin_session_ttl_seconds() -> int:
    """Parsea ADMIN_SESSION_TTL_SECONDS de forma segura y lo acota entre 300 y 86400 segundos."""
    raw = os.getenv("ADMIN_SESSION_TTL_SECONDS")
    if raw is None or not raw.strip():
        return DEFAULT_ADMIN_SESSION_TTL_SECONDS
    try:
        valor = int(raw.strip())
    except ValueError:
        logger.warning(
            "ADMIN_SESSION_TTL_SECONDS inválido (%r); usando default de %d segundos",
            raw,
            DEFAULT_ADMIN_SESSION_TTL_SECONDS,
        )
        return DEFAULT_ADMIN_SESSION_TTL_SECONDS
    return max(MIN_ADMIN_SESSION_TTL_SECONDS, min(MAX_ADMIN_SESSION_TTL_SECONDS, valor))


ADMIN_SESSION_TTL_SECONDS = get_admin_session_ttl_seconds()


def _limpiar_nonces_expirados_unlocked(ahora: int) -> None:
    expirados = [nonce for nonce, exp in _REVOKED_NONCES.items() if exp <= ahora]
    for nonce in expirados:
        _REVOKED_NONCES.pop(nonce, None)


def limpiar_nonces_revocados() -> None:
    """Limpia el registro en memoria de nonces revocados (uso en tests)."""
    with _REVOKED_NONCES_LOCK:
        _REVOKED_NONCES.clear()


def _derivar_clave_sesion(admin_token: str) -> bytes:
    """Deriva la clave de firma de sesión ligada al ADMIN_TOKEN activo.

    Si ADMIN_TOKEN se rota, todas las sesiones existentes quedan invalidadas.
    """
    secreto_extra = (os.getenv("ADMIN_SESSION_SECRET") or "").strip()
    material = f"electrostore:admin-session:v1:{secreto_extra}:{admin_token}".encode("utf-8")
    return hashlib.sha256(material).digest()


def _firmar_payload(clave: bytes, exp: int, nonce: str) -> str:
    mensaje = f"admin:v1:{exp}:{nonce}".encode("utf-8")
    return hmac.new(clave, mensaje, hashlib.sha256).hexdigest()


def _verificar_estructura_y_firma(
    cookie_value: str | None,
    admin_token: str,
    ahora: int,
) -> tuple[int, str] | None:
    if not cookie_value or not admin_token:
        return None

    partes = cookie_value.strip().split(".")
    if len(partes) != 3:
        return None

    exp_str, nonce, firma_recibida = partes
    if not exp_str.isdigit() or not nonce or len(nonce) > 64 or len(firma_recibida) != 64:
        return None

    exp = int(exp_str)
    if exp <= ahora:
        return None

    clave = _derivar_clave_sesion(admin_token)
    firma_esperada = _firmar_payload(clave, exp, nonce)
    if not hmac.compare_digest(firma_esperada, firma_recibida):
        return None

    return exp, nonce


def crear_admin_session_cookie(
    admin_token: str,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    """Genera un valor de cookie firmado `<exp>.<nonce>.<firma>` y su TTL en segundos."""
    ttl = (
        ttl_seconds
        if ttl_seconds is not None and ttl_seconds > 0
        else get_admin_session_ttl_seconds()
    )
    exp = int(time.time()) + ttl
    nonce = secrets.token_hex(16)
    clave = _derivar_clave_sesion(admin_token)
    firma = _firmar_payload(clave, exp, nonce)
    return f"{exp}.{nonce}.{firma}", ttl


def revocar_admin_session_cookie(cookie_value: str | None, admin_token: str) -> bool:
    """Revoca el nonce de una cookie admin válida y no expirada. Nunca inserta cookies inválidas."""
    ahora = int(time.time())
    verificada = _verificar_estructura_y_firma(cookie_value, admin_token, ahora)
    if verificada is None:
        return False

    exp, nonce = verificada
    with _REVOKED_NONCES_LOCK:
        _limpiar_nonces_expirados_unlocked(ahora)
        _REVOKED_NONCES[nonce] = exp
    return True


def validar_admin_session_cookie(cookie_value: str | None, admin_token: str) -> bool:
    """Valida firma HMAC en tiempo constante, expiración y estado de revocación de la cookie admin."""
    ahora = int(time.time())
    verificada = _verificar_estructura_y_firma(cookie_value, admin_token, ahora)
    if verificada is None:
        return False

    _, nonce = verificada
    with _REVOKED_NONCES_LOCK:
        _limpiar_nonces_expirados_unlocked(ahora)
        if nonce in _REVOKED_NONCES:
            return False
    return True


def resolver_atributos_cookie(
    environment: str,
    request_scheme: str,
) -> tuple[bool, Literal["lax", "strict", "none"]]:
    """Determina flags `secure` y `samesite` apropiados para el entorno actual."""
    es_produccion = (environment or "").strip().lower() == "production"
    samesite_env = (os.getenv("ADMIN_COOKIE_SAMESITE") or "lax").strip().lower()
    if samesite_env not in ("lax", "strict", "none"):
        samesite_env = "lax"
    secure = es_produccion or request_scheme.lower() == "https" or samesite_env == "none"
    return secure, samesite_env  # type: ignore[return-value]


def _normalizar_origen(raw: str) -> str:
    parsed = urlparse(raw.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}".rstrip("/")


def validar_origen_csrf(request: Request, allowed_origins: Iterable[str]) -> bool:
    """Valida Origin (o Referer como fallback) contra la lista blanca de orígenes permitidos."""
    permitidos = {
        normalizado
        for orig in allowed_origins
        if (normalizado := _normalizar_origen(orig))
    }
    if not permitidos:
        return False

    origin_hdr = (request.headers.get("origin") or "").strip()
    if origin_hdr:
        return _normalizar_origen(origin_hdr) in permitidos

    referer_hdr = (request.headers.get("referer") or "").strip()
    if referer_hdr:
        return _normalizar_origen(referer_hdr) in permitidos

    return False
