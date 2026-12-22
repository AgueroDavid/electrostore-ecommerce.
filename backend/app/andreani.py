import base64
import ipaddress
import logging
import os
import re
from urllib.parse import urlparse

from fastapi import HTTPException
import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)
_LOG_CTRL_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")
ANDREANI_HTTP_TIMEOUT_SECONDS = 10.0


def _validar_andreani_base_url(base_url: str) -> str:
    parsed = urlparse((base_url or "").strip())
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if parsed.scheme.lower() != "https" or not host:
        raise HTTPException(
            status_code=500,
            detail="ANDREANI_BASE_URL debe usar HTTPS con un host válido",
        )
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise HTTPException(
            status_code=500,
            detail="ANDREANI_BASE_URL no puede apuntar a hosts locales o internos",
        )
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None and (
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        raise HTTPException(
            status_code=500,
            detail="ANDREANI_BASE_URL no puede apuntar a direcciones IP no globales",
        )
    return base_url.strip().rstrip("/")


def _get_andreani_config() -> tuple[str, str, str, str]:
    settings = get_settings()
    user = (os.getenv("ANDREANI_USER") or settings.andreani_user or "").strip()
    password_env = os.getenv("ANDREANI_PASS")
    if password_env is not None:
        password = password_env.strip()
    elif settings.andreani_pass is not None:
        password = settings.andreani_pass.get_secret_value().strip()
    else:
        password = ""
    contrato = (os.getenv("ANDREANI_CONTRATO") or settings.andreani_contrato or "").strip()
    base_url = settings.andreani_base_url.strip().rstrip("/")
    return user, password, contrato, base_url


async def obtener_token():
    user, password, _, base_url = _get_andreani_config()
    base_url = _validar_andreani_base_url(base_url)
    auth_string = f"{user}:{password}"
    auth_base64 = base64.b64encode(auth_string.encode("utf-8")).decode("utf-8")

    async with httpx.AsyncClient(
        timeout=ANDREANI_HTTP_TIMEOUT_SECONDS,
        follow_redirects=False,
    ) as client:
        respuesta = await client.get(
            f"{base_url}/login",
            headers={"Authorization": f"Basic {auth_base64}"},
        )
        if respuesta.status_code not in (200, 202):
            raise HTTPException(status_code=500, detail="Error de autenticación con Andreani")

        # Andreani suele enviar el token en la cabecera 'X-Authorization-token'
        return respuesta.headers.get("x-authorization-token")


async def cotizar_envio(cp_destino: str, peso_gramos: int, valor_declarado: float):
    # Leemos la variable en tiempo real y la limpiamos de espacios y comillas
    _, _, contrato_crudo, base_url = _get_andreani_config()
    contrato_limpio = str(contrato_crudo).strip().replace('"', "").replace("'", "").strip().upper()

    # MODO DESARROLLO (MOCK) BLINDADO
    if not contrato_limpio or contrato_limpio == "TEST" or contrato_limpio == "NONE":
        cp_log = _LOG_CTRL_RE.sub(" ", str(cp_destino or "")).strip()[:20]
        logger.info("Modo mock Andreani: simulando envío a CP %s", cp_log)

        kilos = peso_gramos / 1000
        costo_simulado = 4000 + (kilos * 800)

        if not cp_destino.startswith("40"):
            costo_simulado *= 1.20

        return {
            "tarifaConIva": round(costo_simulado, 2),
            "diasEntrega": 3 if cp_destino.startswith("40") else 5,
            "estado": "Cotización Simulada",
        }

    # ---------------------------------------------------------
    # MODO PRODUCCIÓN: Código real de Andreani
    # ---------------------------------------------------------
    base_url = _validar_andreani_base_url(base_url)
    token = await obtener_token()

    async with httpx.AsyncClient(
        timeout=ANDREANI_HTTP_TIMEOUT_SECONDS,
        follow_redirects=False,
    ) as client:
        respuesta = await client.get(
            f"{base_url}/v1/tarifas",
            params={
                "cpDestino": cp_destino,
                "cpOrigen": "4000",
                "contrato": contrato_crudo,
                "bultos[0][valorDeclarado]": valor_declarado,
                "bultos[0][volumen]": 1000,  # Volumen estándar en cm3
                "bultos[0][kilos]": peso_gramos / 1000,
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        if respuesta.status_code != 200:
            raise HTTPException(status_code=400, detail="No se pudo cotizar el envío")

        return respuesta.json()
