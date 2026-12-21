import base64
import os

from fastapi import HTTPException
import httpx

from app.core.config import get_settings

ANDREANI_HTTP_TIMEOUT_SECONDS = 10.0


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
    auth_string = f"{user}:{password}"
    auth_base64 = base64.b64encode(auth_string.encode("utf-8")).decode("utf-8")

    async with httpx.AsyncClient(timeout=ANDREANI_HTTP_TIMEOUT_SECONDS) as client:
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
        print(f"📦 MODO MOCK: Simulando envío a CP {cp_destino}")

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
    token = await obtener_token()

    async with httpx.AsyncClient(timeout=ANDREANI_HTTP_TIMEOUT_SECONDS) as client:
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
