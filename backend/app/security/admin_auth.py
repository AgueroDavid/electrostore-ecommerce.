"""Autenticación de administrador con sesión firmada en cookie HttpOnly y defensa CSRF."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Iterable, Literal
from urllib.parse import urlparse

from fastapi import Request

ADMIN_SESSION_COOKIE_NAME = os.getenv(
    "ADMIN_SESSION_COOKIE_NAME", "electrostore_admin_session"
).strip() or "electrostore_admin_session"

ADMIN_SESSION_TTL_SECONDS = int(os.getenv("ADMIN_SESSION_TTL_SECONDS", "43200"))  # 12 horas

MUTATING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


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


def crear_admin_session_cookie(
    admin_token: str,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    """Genera un valor de cookie firmado `<exp>.<nonce>.<firma>` y su TTL en segundos."""
    ttl = ttl_seconds if ttl_seconds is not None and ttl_seconds > 0 else ADMIN_SESSION_TTL_SECONDS
    exp = int(time.time()) + ttl
    nonce = secrets.token_hex(16)
    clave = _derivar_clave_sesion(admin_token)
    firma = _firmar_payload(clave, exp, nonce)
    return f"{exp}.{nonce}.{firma}", ttl


def validar_admin_session_cookie(cookie_value: str | None, admin_token: str) -> bool:
    """Valida firma HMAC en tiempo constante y expiración de la cookie de sesión admin."""
    if not cookie_value or not admin_token:
        return False

    partes = cookie_value.strip().split(".")
    if len(partes) != 3:
        return False

    exp_str, nonce, firma_recibida = partes
    if not exp_str.isdigit() or not nonce or len(nonce) > 64 or len(firma_recibida) != 64:
        return False

    exp = int(exp_str)
    if exp <= int(time.time()):
        return False

    clave = _derivar_clave_sesion(admin_token)
    firma_esperada = _firmar_payload(clave, exp, nonce)
    return hmac.compare_digest(firma_esperada, firma_recibida)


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
