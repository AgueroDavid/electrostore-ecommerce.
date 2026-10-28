import os
import sys
import smtplib
from datetime import datetime
from email.message import EmailMessage

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import joinedload

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from app.db.session import SessionLocal
from app.main import Producto

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
SMTP_USERNAME = os.getenv("SMTP_USERNAME", os.getenv("TU_CORREO", "TU_CORREO"))
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", os.getenv("TU_PASSWORD", "TU_PASSWORD"))
ALERT_EMAIL_RECEIVER = os.getenv("ALERT_EMAIL_RECEIVER", SMTP_USERNAME)
LOW_STOCK_THRESHOLD = int(os.getenv("LOW_STOCK_THRESHOLD", "5"))


def obtener_productos_bajo_stock():
    with SessionLocal() as db:
        stmt = (
            select(Producto)
            .options(joinedload(Producto.categoria_rel))
            .where(Producto.activo == True)
            .where(Producto.stock < LOW_STOCK_THRESHOLD)
            .order_by(Producto.stock.asc())
        )
        return list(db.scalars(stmt).unique().all())


def construir_html(productos):
    filas = ""
    for p in productos:
        color = "#dc2626" if p.stock == 0 else "#d97706"
        filas += f"""
        <tr>
            <td style="padding: 10px; border-bottom: 1px solid #e5e7eb;">#{p.id}</td>
            <td style="padding: 10px; border-bottom: 1px solid #e5e7eb; font-weight: 600;">{p.nombre}</td>
            <td style="padding: 10px; border-bottom: 1px solid #e5e7eb;">{p.categoria}</td>
            <td style="padding: 10px; border-bottom: 1px solid #e5e7eb; text-align: right; font-weight: 700; color: {color};">{p.stock}</td>
        </tr>"""

    return f"""
    <!DOCTYPE html>
    <html>
    <body style="font-family: Arial, Helvetica, sans-serif; color: #1f2937; max-width: 640px; margin: 0 auto; padding: 24px;">
        <div style="background: #dc2626; border-radius: 12px 12px 0 0; padding: 20px; text-align: center;">
            <h1 style="margin: 0; color: #ffffff; font-size: 22px;">⚠️ Alerta de Stock Bajo - ElectroStore</h1>
        </div>
        <div style="border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 12px 12px; padding: 20px;">
            <p style="font-size: 14px;">
                Hay <strong>{len(productos)}</strong> producto(s) con stock por debajo del umbral
                (<strong>{LOW_STOCK_THRESHOLD}</strong> unidades) al {datetime.now().strftime('%d/%m/%Y %H:%M')}.
            </p>
            <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 10px; text-align: left; font-size: 12px; text-transform: uppercase; color: #6b7280;">ID</th>
                        <th style="padding: 10px; text-align: left; font-size: 12px; text-transform: uppercase; color: #6b7280;">Producto</th>
                        <th style="padding: 10px; text-align: left; font-size: 12px; text-transform: uppercase; color: #6b7280;">Categoría</th>
                        <th style="padding: 10px; text-align: right; font-size: 12px; text-transform: uppercase; color: #6b7280;">Stock</th>
                    </tr>
                </thead>
                <tbody>{filas}</tbody>
            </table>
            <p style="margin-top: 24px; font-size: 12px; color: #9ca3af;">
                ElectroStore - Sistema de alertas automáticas. Correo generado automáticamente, no responder.
            </p>
        </div>
    </body>
    </html>
    """


def enviar_alerta(productos):
    if SMTP_USERNAME in ("", "TU_CORREO") or SMTP_PASSWORD in ("", "TU_PASSWORD"):
        raise RuntimeError(
            "Falta configurar SMTP_USERNAME/TU_CORREO y SMTP_PASSWORD/TU_PASSWORD en el archivo .env"
        )

    msg = EmailMessage()
    msg["Subject"] = (
        f"⚠️ Alerta Stock Bajo: {len(productos)} producto(s) bajo el umbral de {LOW_STOCK_THRESHOLD}"
    )
    msg["From"] = SMTP_USERNAME
    msg["To"] = ALERT_EMAIL_RECEIVER
    msg.set_content(
        f"{len(productos)} producto(s) con stock por debajo de {LOW_STOCK_THRESHOLD} unidades."
    )
    msg.add_alternative(construir_html(productos), subtype="html")

    if SMTP_USE_TLS:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(msg)
    else:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, timeout=20) as server:
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(msg)


def main():
    productos = obtener_productos_bajo_stock()
    if not productos:
        print(f"Sin productos con stock menor a {LOW_STOCK_THRESHOLD}. No se envía alerta.")
        return 0

    enviar_alerta(productos)
    print(f"Alerta enviada a {ALERT_EMAIL_RECEIVER} por {len(productos)} producto(s).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"Error en la verificación de stock: {e}", file=sys.stderr)
        sys.exit(1)
