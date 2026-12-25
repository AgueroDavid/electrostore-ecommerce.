"""
Generación y validación de tokens HMAC-SHA256 de comprobante y emisión
de comprobantes de compra internos no fiscales en formato PDF A4 (CO-13 / RN-18).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fpdf import FPDF

from app.core.config import get_settings

ESTADOS_COMPROBANTE_HABILITADOS = frozenset({"pagado", "enviado", "entregado", "reembolsado"})

LEYENDA_NO_FISCAL = "Documento interno no válido como factura fiscal"
SELLO_ANULADO_REEMBOLSADO = "ANULADO - REEMBOLSADO"
DEFAULT_ALICUOTA_IVA = 21.0
ALICUOTAS_IVA_PERMITIDAS = frozenset({0.0, 10.5, 21.0})


def calcular_precio_sin_impuestos(precio: Any, alicuota_iva: Any = DEFAULT_ALICUOTA_IVA) -> float:
    """Calcula el precio neto sin Impuestos Nacionales (Ley 27.743) redondeado a 2 decimales."""
    try:
        precio_dec = Decimal(str(precio if precio is not None else 0))
    except Exception:
        return 0.0
    if precio_dec <= 0:
        return 0.0
    try:
        alicuota_dec = Decimal(
            str(alicuota_iva if alicuota_iva is not None else DEFAULT_ALICUOTA_IVA)
        )
    except Exception:
        alicuota_dec = Decimal("21.0")
    if alicuota_dec <= 0:
        return float(precio_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    divisor = Decimal("1") + (alicuota_dec / Decimal("100"))
    neto = (precio_dec / divisor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(neto)

_REEMPLAZOS_LATIN1 = {
    "\u2014": "-",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "*",
    "\u2026": "...",
    "\u00a0": " ",
}


def _pdf_text(valor: Any) -> str:
    """Normaliza cadenas para renderizado seguro en fuentes core Latin-1 de FPDF."""
    texto = "" if valor is None else str(valor)
    for origen, destino in _REEMPLAZOS_LATIN1.items():
        texto = texto.replace(origen, destino)
    return texto.encode("latin-1", errors="replace").decode("latin-1")


def _formato_ars(monto: Any) -> str:
    try:
        valor = float(monto)
    except (TypeError, ValueError):
        valor = 0.0
    en_us = f"{valor:,.2f}"
    es_ar = en_us.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"$ {es_ar}"


def _obtener_secreto_comprobante() -> str:
    """Obtiene el secreto HMAC dedicado o lo deriva con separación de dominio desde la configuración."""
    secreto_dedicado = (os.getenv("COMPROBANTE_TOKEN_SECRET") or "").strip()
    if secreto_dedicado:
        return f"electrostore:comprobante:v1:{secreto_dedicado}"

    try:
        settings = get_settings()
        if settings.comprobante_token_secret:
            secreto_cfg = settings.comprobante_token_secret.get_secret_value().strip()
            if secreto_cfg:
                return f"electrostore:comprobante:v1:{secreto_cfg}"
    except Exception:
        settings = None

    candidatos = [
        (os.getenv("MERCADOPAGO_WEBHOOK_SECRET") or "").strip(),
        (os.getenv("ADMIN_TOKEN") or "").strip(),
    ]
    if settings is not None:
        if settings.mercadopago_webhook_secret:
            candidatos.append(settings.mercadopago_webhook_secret.get_secret_value().strip())
        if settings.mercadopago_access_token:
            candidatos.append(settings.mercadopago_access_token.get_secret_value().strip())

    for candidato in candidatos:
        if candidato:
            return f"electrostore:comprobante:v1:{candidato}"

    raise RuntimeError("No existe un secreto configurado para firmar comprobanteToken")


def generar_comprobante_token(orden_id: int) -> str:
    """Genera un token HMAC-SHA256 determinista ligado al identificador de la orden."""
    secreto = _obtener_secreto_comprobante()
    mensaje = f"orden:{int(orden_id)}".encode("utf-8")
    return hmac.new(secreto.encode("utf-8"), mensaje, hashlib.sha256).hexdigest()


def validar_comprobante_token(orden_id: int, token: str | None) -> bool:
    """Valida en tiempo constante (hmac.compare_digest) el token HMAC-SHA256 de una orden."""
    if not token or not isinstance(token, str):
        return False
    token_limpio = token.strip()
    if not token_limpio:
        return False
    try:
        esperado = generar_comprobante_token(orden_id)
    except RuntimeError:
        return False
    return hmac.compare_digest(esperado, token_limpio)


DEFAULT_RETORNO_TOKEN_TTL_SECONDS = 1800


def generar_retorno_token(
    orden_id: int,
    *,
    ttl_seconds: int = DEFAULT_RETORNO_TOKEN_TTL_SECONDS,
    now_ts: int | None = None,
) -> str:
    """Genera un token HMAC-SHA256 de vida corta (30 min) exclusivo para consultar estado-pago tras retorno de MP."""
    secreto = f"retorno:v1:{_obtener_secreto_comprobante()}"
    ahora = int(time.time()) if now_ts is None else int(now_ts)
    expira = ahora + max(1, int(ttl_seconds))
    mensaje = f"retorno:{int(orden_id)}:{expira}".encode("utf-8")
    firma = hmac.new(secreto.encode("utf-8"), mensaje, hashlib.sha256).hexdigest()
    return f"ret.{expira}.{firma}"


def validar_retorno_token(
    orden_id: int,
    token: str | None,
    *,
    now_ts: int | None = None,
) -> bool:
    """Valida en tiempo constante un token de retorno efímero (no sirve para descargar comprobante.pdf)."""
    if not token or not isinstance(token, str):
        return False
    partes = token.strip().split(".")
    if len(partes) != 3 or partes[0] != "ret" or not partes[1].isdigit():
        return False
    expira = int(partes[1])
    ahora = int(time.time()) if now_ts is None else int(now_ts)
    if ahora > expira:
        return False
    try:
        secreto = f"retorno:v1:{_obtener_secreto_comprobante()}"
    except RuntimeError:
        return False
    mensaje = f"retorno:{int(orden_id)}:{expira}".encode("utf-8")
    esperado = hmac.new(secreto.encode("utf-8"), mensaje, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, partes[2])


def construir_url_comprobante_cliente(orden_id: int, public_api_url: str | None = None) -> str:
    """Construye la URL firmada de descarga del comprobante PDF para el canal cliente."""
    token = generar_comprobante_token(orden_id)
    base = (
        public_api_url
        or os.getenv("PUBLIC_API_URL")
        or "http://localhost:8000"
    ).strip().rstrip("/")
    return f"{base}/api/ordenes/{int(orden_id)}/comprobante.pdf?token={token}"


def _formatear_direccion(direccion_raw: Any) -> tuple[str, dict[str, Any]]:
    if not direccion_raw:
        return "Retiro en local", {}
    if isinstance(direccion_raw, str) and direccion_raw.strip().lower() in {"retiro en local", "null"}:
        return "Retiro en local", {}

    dir_data: dict[str, Any] = {}
    if isinstance(direccion_raw, dict):
        dir_data = direccion_raw
    elif isinstance(direccion_raw, str):
        try:
            parsed = json.loads(direccion_raw)
            if isinstance(parsed, dict):
                dir_data = parsed
            else:
                return direccion_raw.strip(), {}
        except Exception:
            return direccion_raw.strip(), {}

    partes: list[str] = []
    calle = str(dir_data.get("calle") or "").strip()
    numero = str(dir_data.get("numero") or "").strip()
    if calle:
        partes.append(f"{calle} {numero}".strip())
    piso = str(dir_data.get("piso") or "").strip()
    if piso:
        partes.append(f"Piso/Depto {piso}")
    depto = str(dir_data.get("departamento") or "").strip()
    if depto:
        partes.append(f"Depto {depto}")
    localidad = str(dir_data.get("localidad") or dir_data.get("ciudad") or "").strip()
    if localidad:
        partes.append(localidad)
    provincia = str(dir_data.get("provincia") or dir_data.get("region") or "").strip()
    if provincia:
        partes.append(provincia)
    cp = str(dir_data.get("codigo_postal") or "").strip()
    if cp:
        partes.append(f"CP {cp}")

    return (", ".join(partes) if partes else "Envío a domicilio"), dir_data


def _etiqueta_estado(estado: str) -> str:
    mapa = {
        "pagado": "PAGADO",
        "enviado": "ENVIADO",
        "entregado": "ENTREGADO",
        "reembolsado": "REEMBOLSADO",
        "pendiente": "PENDIENTE",
        "cancelado": "CANCELADO",
    }
    return mapa.get((estado or "").lower(), (estado or "").upper())


def generar_comprobante_pdf_bytes(orden: Any) -> bytes:
    """Genera en memoria un comprobante interno de compra A4 no fiscal conforme a RN-18."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    numero_comprobante = f"CMP-{int(orden.id):06d}"
    estado_norm = (orden.estado or "").lower()
    fecha_str = (
        orden.fecha_creacion.strftime("%d/%m/%Y %H:%M")
        if getattr(orden, "fecha_creacion", None)
        else "-"
    )
    modalidad_str = (
        "Envío a domicilio"
        if getattr(orden, "tipo_envio", "retiro_local") == "envio_domicilio"
        else "Retiro en local"
    )
    direccion_str, dir_data = _formatear_direccion(getattr(orden, "direccion_envio", None))
    if modalidad_str == "Retiro en local":
        direccion_str = "Retiro en sucursal ElectroStore"

    # Encabezado principal
    pdf.set_fill_color(15, 23, 42)  # Slate 900
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("helvetica", style="B", size=17)
    pdf.cell(115, 12, text=_pdf_text("ElectroStore"), fill=True, border=0)
    pdf.set_font("helvetica", style="B", size=13)
    pdf.cell(75, 12, text=_pdf_text(numero_comprobante), fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_fill_color(241, 245, 249)  # Slate 100
    pdf.set_text_color(51, 65, 85)
    pdf.set_font("helvetica", style="B", size=10)
    pdf.cell(
        115,
        8,
        text=_pdf_text("Comprobante Interno de Compra"),
        fill=True,
    )
    pdf.set_font("helvetica", size=9.5)
    pdf.cell(
        75,
        8,
        text=_pdf_text(f"Orden #{orden.id}  |  Fecha: {fecha_str}"),
        fill=True,
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Leyenda obligatoria no fiscal (RN-18)
    pdf.ln(3)
    pdf.set_fill_color(254, 249, 195)  # Amber 100
    pdf.set_draw_color(202, 138, 4)
    pdf.set_text_color(113, 63, 18)
    pdf.set_font("helvetica", style="B", size=9.5)
    pdf.cell(
        190,
        8,
        text=_pdf_text(LEYENDA_NO_FISCAL),
        border=1,
        fill=True,
        align="C",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Sello destacado si la orden fue reembolsada (RN-18)
    if estado_norm == "reembolsado":
        pdf.ln(3)
        pdf.set_fill_color(254, 226, 226)  # Red 100
        pdf.set_draw_color(220, 38, 38)
        pdf.set_text_color(185, 28, 28)
        pdf.set_font("helvetica", style="B", size=12)
        pdf.cell(
            190,
            10,
            text=_pdf_text(f"{SELLO_ANULADO_REEMBOLSADO} - Comprobante sin validez operativa"),
            border=1,
            fill=True,
            align="C",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    # Metadatos comerciales y de pago
    pdf.ln(4)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("helvetica", style="B", size=9.5)
    pdf.cell(95, 7, text=_pdf_text(f"Estado de la orden: {_etiqueta_estado(estado_norm)}"), border="B")
    ref_pago = getattr(orden, "id_pago", None) or "No informada"
    pdf.cell(
        95,
        7,
        text=_pdf_text(f"Referencia de pago: {ref_pago}"),
        border="B",
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Bloque de datos del comprador y entrega
    pdf.ln(3)
    cliente = getattr(orden, "cliente", None)
    nombre_cli = (
        (getattr(cliente, "nombre", None) if cliente else None)
        or dir_data.get("nombre_destinatario")
        or "Consumidor final"
    )
    email_cli = (
        (getattr(cliente, "email", None) if cliente else None)
        or dir_data.get("email_destinatario")
        or "-"
    )
    tel_cli = (
        (getattr(cliente, "telefono", None) if cliente else None)
        or dir_data.get("telefono_destinatario")
        or "-"
    )

    pdf.set_fill_color(248, 250, 252)
    pdf.set_font("helvetica", style="B", size=9.5)
    pdf.cell(93, 7, text=_pdf_text("Datos del Comprador"), border=1, fill=True)
    pdf.cell(4, 7, text="")
    pdf.cell(93, 7, text=_pdf_text("Datos de Entrega"), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

    y_bloques = pdf.get_y()
    pdf.set_font("helvetica", size=9)
    pdf.set_text_color(51, 65, 85)
    bloque_cli = f"Nombre: {nombre_cli}\nEmail: {email_cli}\nTeléfono: {tel_cli}"
    pdf.set_xy(10 + 1.5, y_bloques + 1.5)
    pdf.multi_cell(90, 5.5, text=_pdf_text(bloque_cli), border=0)
    y_fin_izq = pdf.get_y()

    bloque_env = f"Modalidad: {modalidad_str}\nDirección: {direccion_str}"
    indicaciones = str(dir_data.get("indicaciones") or "").strip()
    if indicaciones and modalidad_str == "Envío a domicilio":
        bloque_env += f"\nRef.: {indicaciones}"
    pdf.set_xy(10 + 97 + 1.5, y_bloques + 1.5)
    pdf.multi_cell(90, 5.5, text=_pdf_text(bloque_env), border=0)
    y_fin_der = pdf.get_y()

    alto_bloques = max(y_fin_izq, y_fin_der) - y_bloques + 1.5
    pdf.rect(10, y_bloques, 93, alto_bloques)
    pdf.rect(10 + 97, y_bloques, 93, alto_bloques)

    pdf.set_y(y_bloques + alto_bloques + 5)

    # Tabla de ítems con precios históricos congelados (RN-18)
    pdf.set_fill_color(30, 41, 59)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("helvetica", style="B", size=9.5)
    pdf.cell(95, 8, text=_pdf_text("Producto"), border=1, fill=True)
    pdf.cell(20, 8, text=_pdf_text("Cant."), border=1, fill=True, align="C")
    pdf.cell(37, 8, text=_pdf_text("Precio Unit."), border=1, fill=True, align="R")
    pdf.cell(38, 8, text=_pdf_text("Subtotal"), border=1, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_text_color(15, 23, 42)
    pdf.set_font("helvetica", size=9.5)
    subtotal_items = 0.0
    subtotal_sin_impuestos = 0.0
    for idx, item in enumerate(getattr(orden, "items", []) or []):
        producto = getattr(item, "producto", None)
        nombre_prod = (
            getattr(producto, "nombre", None)
            if producto is not None
            else f"Producto #{getattr(item, 'producto_id', '?')}"
        )
        cantidad = int(getattr(item, "cantidad", 0))
        precio_hist = float(getattr(item, "precio_unitario", 0.0))
        subtotal = cantidad * precio_hist
        subtotal_items += subtotal
        alicuota_item = (
            getattr(producto, "alicuota_iva", None)
            if producto is not None
            else None
        )
        subtotal_sin_impuestos += calcular_precio_sin_impuestos(subtotal, alicuota_item)

        fill_row = idx % 2 == 1
        pdf.set_fill_color(248, 250, 252)
        nombre_trunc = nombre_prod if len(nombre_prod) <= 48 else f"{nombre_prod[:45]}..."
        pdf.cell(95, 8, text=_pdf_text(nombre_trunc), border=1, fill=fill_row)
        pdf.cell(20, 8, text=str(cantidad), border=1, fill=fill_row, align="C")
        pdf.cell(37, 8, text=_pdf_text(_formato_ars(precio_hist)), border=1, fill=fill_row, align="R")
        pdf.cell(
            38,
            8,
            text=_pdf_text(_formato_ars(subtotal)),
            border=1,
            fill=fill_row,
            align="R",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    costo_envio = float(getattr(orden, "costo_envio", 0.0) or 0.0)

    # Totales
    pdf.ln(3)
    pdf.set_font("helvetica", size=9.5)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(152, 7, text=_pdf_text("Subtotal productos:"), align="R")
    pdf.cell(38, 7, text=_pdf_text(_formato_ars(subtotal_items)), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.cell(152, 7, text=_pdf_text("Costo de envío:"), align="R")
    pdf.cell(38, 7, text=_pdf_text(_formato_ars(costo_envio)), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_fill_color(239, 246, 255)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("helvetica", style="B", size=11.5)
    pdf.cell(152, 10, text=_pdf_text("TOTAL ABONADO (ARS): "), align="R")
    pdf.cell(
        38,
        10,
        text=_pdf_text(_formato_ars(getattr(orden, "total", 0.0))),
        border=1,
        fill=True,
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Desglose informativo de Transparencia Fiscal (Ley 27.743)
    subtotal_sin_impuestos_redondeado = round(subtotal_sin_impuestos, 2)
    iva_contenido_estimado = round(max(0.0, subtotal_items - subtotal_sin_impuestos_redondeado), 2)

    pdf.ln(3)
    pdf.set_draw_color(226, 232, 240)
    pdf.set_fill_color(248, 250, 252)
    pdf.set_text_color(71, 85, 105)
    pdf.set_font("helvetica", style="B", size=8.5)
    pdf.cell(
        190,
        6,
        text=_pdf_text("Régimen de Transparencia Fiscal al Consumidor (Ley 27.743) - Informativo"),
        border="TLR",
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_font("helvetica", size=8.5)
    pdf.cell(
        152,
        5.5,
        text=_pdf_text("Subtotal sin Impuestos Nacionales:"),
        border="L",
        fill=True,
        align="R",
    )
    pdf.cell(
        38,
        5.5,
        text=_pdf_text(_formato_ars(subtotal_sin_impuestos_redondeado)),
        border="R",
        fill=True,
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        152,
        5.5,
        text=_pdf_text("IVA contenido estimado:"),
        border="LB",
        fill=True,
        align="R",
    )
    pdf.cell(
        38,
        5.5,
        text=_pdf_text(_formato_ars(iva_contenido_estimado)),
        border="RB",
        fill=True,
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Pie informativo
    pdf.ln(8)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("helvetica", style="I", size=8.5)
    pdf.cell(
        190,
        6,
        text=_pdf_text(f"ElectroStore | {numero_comprobante} | {LEYENDA_NO_FISCAL}"),
        align="C",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    return bytes(pdf.output())
