import os
import httpx
import base64
from fastapi import HTTPException

ANDREANI_USER = os.getenv("ANDREANI_USER")
ANDREANI_PASS = os.getenv("ANDREANI_PASS")
ANDREANI_CONTRATO = os.getenv("ANDREANI_CONTRATO")
BASE_URL = "https://api.qa.andreani.com" # Cambiar a producción al lanzar

async def obtener_token():
    auth_string = f"{ANDREANI_USER}:{ANDREANI_PASS}"
    auth_base64 = base64.b64encode(auth_string.encode("utf-8")).decode("utf-8")

    async with httpx.AsyncClient() as client:
        respuesta = await client.get(
            f"{BASE_URL}/login",
            headers={"Authorization": f"Basic {auth_base64}"}
        )
        if respuesta.status_code not in (200, 202):
            raise HTTPException(status_code=500, detail="Error de autenticación con Andreani")
        
        # Andreani suele enviar el token en la cabecera 'X-Authorization-token'
        return respuesta.headers.get("x-authorization-token")

async def cotizar_envio(cp_destino: str, peso_gramos: int, valor_declarado: float):
    # Leemos la variable en tiempo real y la limpiamos de espacios y comillas
    contrato_crudo = os.getenv("ANDREANI_CONTRATO", "")
    contrato_limpio = str(contrato_crudo).strip().replace('"', '').replace("'", "").strip().upper()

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
            "estado": "Cotización Simulada"
        }

    # ---------------------------------------------------------
    # MODO PRODUCCIÓN: Código real de Andreani
    # ---------------------------------------------------------
    token = await obtener_token()
    
    async with httpx.AsyncClient() as client:
        respuesta = await client.get(
            f"{BASE_URL}/v1/tarifas",
            params={
                "cpDestino": cp_destino,
                "cpOrigen": "4000",
                "contrato": ANDREANI_CONTRATO,
                "bultos[0][valorDeclarado]": valor_declarado,
                "bultos[0][volumen]": 1000, # Volumen estándar en cm3
                "bultos[0][kilos]": peso_gramos / 1000
            },
            headers={"Authorization": f"Bearer {token}"}
        )
        
        if respuesta.status_code != 200:
            raise HTTPException(status_code=400, detail="No se pudo cotizar el envío")
            
        return respuesta.json()