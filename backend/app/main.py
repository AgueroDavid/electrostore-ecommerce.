import os
import json
import shutil
import uuid
import logging
import unicodedata
import pandas as pd
import mercadopago
from io import BytesIO
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List

from dotenv import load_dotenv
from fpdf import FPDF

from fastapi import FastAPI, Depends, HTTPException, status, Request, BackgroundTasks, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse, RedirectResponse

from pydantic import BaseModel, Field, SecretStr
from fastapi_mail import FastMail, MessageSchema, MessageType, ConnectionConfig

from sqlalchemy import Column, Integer, String, Numeric, Boolean, DateTime, ForeignKey, func, select, desc, Text
from sqlalchemy.orm import Session, relationship, Mapped, mapped_column, joinedload, selectinload

from app.db.session import Base, engine, get_db

from app.andreani import cotizar_envio

from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Carga variables
load_dotenv()

mp_access_token = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "").strip()
mp_sdk = mercadopago.SDK(mp_access_token)

NGROK_PUBLIC_URL = "https://yelp-onset-endurance.ngrok-free.dev"

# Configuración de email desde variables de entorno
EMAIL_SENDER = os.getenv("SMTP_USERNAME", "")
EMAIL_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("SMTP_PORT", "587"))
EMAIL_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
ALERT_EMAIL_RECEIVER = os.getenv("ALERT_EMAIL_RECEIVER", "")
LOW_STOCK_THRESHOLD = int(os.getenv("LOW_STOCK_THRESHOLD", "5"))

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
            <td style="padding: 12px; text-align: center;">{item.get('cantidad', 0)}</td>
            <td style="padding: 12px;">{item.get('producto_nombre', 'Producto')}</td>
            <td style="padding: 12px; text-align: right;">${float(item.get('precio_unitario', 0)):,.2f}</td>
            <td style="padding: 12px; text-align: right;">${float(item.get('cantidad', 0)) * float(item.get('precio_unitario', 0)):,.2f}</td>
        </tr>
        """

    cliente_html = ""
    if cliente.get('nombre'):
        cliente_html = f"""
        <div style="margin-top: 24px; padding: 16px; background-color: #f3f4f6; border-radius: 8px;">
            <h3 style="margin: 0 0 12px 0; color: #374151; font-size: 16px;">Datos del Cliente</h3>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Nombre:</strong> {cliente.get('nombre', '')} {cliente.get('apellido', '')}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Email:</strong> {cliente.get('email', 'No proporcionado')}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Teléfono:</strong> {cliente.get('telefono', 'No proporcionado')}</p>
            <p style="margin: 4px 0; color: #4b5563;"><strong>Dirección:</strong> {cliente.get('direccion', 'No proporcionada')}</p>
        </div>
        """

    # Bloque de dirección de entrega para envíos a domicilio
    direccion_entrega_html = ""
    if tipo_envio == 'envio_domicilio' and direccion_envio:
        try:
            dir_data = json.loads(direccion_envio) if isinstance(direccion_envio, str) else direccion_envio
            direccion_entrega_html = f"""
            <div style="margin-top: 24px; padding: 16px; background-color: #ecfdf5; border-radius: 8px; border: 1px solid #a7f3d0;">
                <h3 style="margin: 0 0 12px 0; color: #065f46; font-size: 16px;">📦 Dirección de Entrega</h3>
                <p style="margin: 4px 0; color: #047857;"><strong>Destinatario:</strong> {dir_data.get('nombre_destinatario', '')}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>DNI:</strong> {dir_data.get('dni_destinatario', '')}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Teléfono:</strong> {dir_data.get('telefono_destinatario', '')}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Calle:</strong> {dir_data.get('calle', '')} {dir_data.get('numero', '')}{(' ' + dir_data.get('piso')) if dir_data.get('piso') else ''}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Localidad:</strong> {dir_data.get('localidad', '')}, {dir_data.get('provincia', '')}</p>
                <p style="margin: 4px 0; color: #047857;"><strong>Código Postal:</strong> {dir_data.get('codigo_postal', '')}</p>
                {f"<p style=\"margin: 4px 0; color: #047857;\"><strong>Indicaciones:</strong> {dir_data.get('indicaciones')}</p>" if dir_data.get('indicaciones') else ''}
            </div>
            """
        except Exception:
            direccion_entrega_html = ""

    contenido_html = f"""
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px;">
                <div style="background: #f9fafb; padding: 16px; border-radius: 8px;">
                    <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Orden ID</p>
                    <p style="margin: 4px 0 0 0; color: #111827; font-size: 20px; font-weight: 700;">#{orden_id}</p>
                </div>
                <div style="background: #f9fafb; padding: 16px; border-radius: 8px;">
                    <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Total</p>
                    <p style="margin: 4px 0 0 0; color: #059669; font-size: 24px; font-weight: 700;">${total:,.2f}</p>
                </div>
            </div>

            <div style="background: #f9fafb; padding: 16px; border-radius: 8px; margin-bottom: 24px;">
                <p style="margin: 0; color: #6b7280; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px;">Tipo de Envío</p>
                <p style="margin: 4px 0 0 0; color: #111827; font-weight: 600;">{tipo_envio.replace('_', ' ').title()}</p>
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
    await fm.send_message(message)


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
                        <td style="padding: 12px; font-weight: 600; color: #92400e;">{producto_nombre}</td>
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

    message = MessageSchema(
        subject=f"⚠️ Alerta Stock Bajo: {producto_nombre} (ID: {producto_id}) - ElectroStore",
        recipients=[ALERT_EMAIL_RECEIVER],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html
    )
    await fm.send_message(message)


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
                    El stock ha llegado a cero. El sistema ha desactivado el producto automáticamente para prevenir sobreventas.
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
                        <td style="padding: 12px; font-weight: 600; color: #991b1b;">{producto_nombre}</td>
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

    message = MessageSchema(
        subject=f"🛑 AGOTADO: {producto_nombre} (ID: {producto_id}) - ElectroStore",
        recipients=[ALERT_EMAIL_RECEIVER],  # type: ignore
        body=mensaje_html,
        subtype=MessageType.html
    )
    await fm.send_message(message)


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
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nombre: Mapped[str] = mapped_column(String, index=True)
    precio: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    stock: Mapped[int] = mapped_column(Integer, default=10)
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias.id"), index=True, nullable=True)
    categoria_rel: Mapped["Categoria"] = relationship(back_populates="productos")
    items_orden: Mapped[list["ItemOrden"]] = relationship(back_populates="producto")
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    imagenes: Mapped[list["ProductoImagen"]] = relationship(
        back_populates="producto",
        cascade="all, delete-orphan",
        order_by="ProductoImagen.orden",
    )

    @property
    def categoria(self) -> str:
        return self.categoria_rel.nombre if self.categoria_rel else "General"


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
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tipo_envio: Mapped[str] = mapped_column(String, default="retiro_local")
    costo_envio: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.0"))
    direccion_envio: Mapped[str | None] = mapped_column(String, nullable=True)
    estado: Mapped[str] = mapped_column(String, default="pendiente")
    estado_envio: Mapped[str | None] = mapped_column(String, nullable=True)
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


Base.metadata.create_all(bind=engine)


# ---------------------------------------------------------------------------
# Esquemas
# ---------------------------------------------------------------------------
class ItemOrdenCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)
    precio_unitario: float | None = None


class OrdenCreate(BaseModel):
    total: float | None = None
    items: list[ItemOrdenCreate] = Field(min_length=1)
    tipo_envio: str = "retiro_local"
    costo_envio: float = 0.0
    direccion_envio: str | None = None
    estado_envio: str = "Preparando"
    # Datos del cliente
    cliente_nombre: str | None = None
    cliente_apellido: str | None = None
    cliente_email: str | None = None
    cliente_telefono: str | None = None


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


class ProductoOut(BaseModel):
    id: int
    nombre: str
    precio: float
    activo: bool
    stock: int
    categoria: str
    categoria_id: int | None = None
    descripcion: str | None = None
    imagenes: list[ImagenOut] = []
    model_config = {"from_attributes": True}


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


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")
IMAGES_DIR = os.path.join(STATIC_DIR, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

app = FastAPI(title="ElectroStore API", description="API para e-commerce de tecnología", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1.nip.io:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

logger = logging.getLogger("uvicorn.error")
logger.info("STATIC_DIR=%s (existe=%s)", STATIC_DIR, os.path.isdir(STATIC_DIR))
logger.info("IMAGES_DIR=%s (existe=%s)", IMAGES_DIR, os.path.isdir(IMAGES_DIR))
logger.info("Estáticos montados en /static -> %s", STATIC_DIR)


@app.get("/")
def root():
    return {"estado": "Servidor backend de e-commerce funcionando correctamente"}


@app.get("/api/ordenes", response_model=list[OrdenOut])
def listar_ordenes(db: Session = Depends(get_db)):
    return db.scalars(select(Orden).options(
        joinedload(Orden.cliente),
        joinedload(Orden.items).joinedload(ItemOrden.producto)
    ).order_by(Orden.fecha_creacion.desc())).unique().all()


class EstadoOrdenUpdate(BaseModel):
    estado: str


class EstadoEnvioUpdate(BaseModel):
    estado_envio: str


@app.put("/api/admin/ordenes/{orden_id}/estado", response_model=OrdenOut)
def actualizar_estado_orden(orden_id: int, payload: EstadoOrdenUpdate, db: Session = Depends(get_db)):
    estados_validos = ['pendiente', 'pagado', 'enviado', 'entregado', 'cancelado']
    if payload.estado not in estados_validos:
        raise HTTPException(status_code=400, detail=f"Estado inválido. Valores permitidos: {', '.join(estados_validos)}")

    orden = db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == orden_id)
    ).unique().first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    orden.estado = payload.estado
    db.commit()

    orden = db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == orden_id)
    ).unique().first()
    return orden


@app.put("/api/admin/ordenes/{orden_id}/estado_envio")
def actualizar_estado_envio(orden_id: int, payload: EstadoEnvioUpdate, db: Session = Depends(get_db)):
    orden = db.get(Orden, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if orden.estado in ["pendiente", "cancelado"]:
        raise HTTPException(status_code=400, detail="No se puede gestionar el envío de una orden no pagada")
    
    estados_envio_validos = ['Preparando', 'Listo para Retiro', 'Enviado', 'Entregado']
    if payload.estado_envio not in estados_envio_validos:
        raise HTTPException(status_code=400, detail=f"Estado de envío inválido. Valores permitidos: {', '.join(estados_envio_validos)}")
    
    orden.estado_envio = payload.estado_envio
    db.commit()
    db.refresh(orden)
    return {"mensaje": "Estado de envío actualizado", "estado_envio": orden.estado_envio}


@app.delete("/api/admin/ordenes/{orden_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_orden(orden_id: int, db: Session = Depends(get_db)):
    orden = db.get(Orden, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if orden.estado not in ["pendiente", "cancelado"]:
        raise HTTPException(status_code=400, detail="Solo se pueden eliminar órdenes pendientes o canceladas")
    db.delete(orden)
    db.commit()


@app.get("/api/categorias", response_model=list[CategoriaOut])
def listar_categorias(db: Session = Depends(get_db)):
    return db.scalars(select(Categoria).order_by(Categoria.orden.asc(), Categoria.nombre)).all()


class CategoriaCreate(BaseModel):
    nombre: str = Field(min_length=1)


@app.post("/api/categorias", response_model=CategoriaOut, status_code=status.HTTP_201_CREATED)
def crear_categoria(payload: CategoriaCreate, db: Session = Depends(get_db)):
    nombre = payload.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre de la categoría no puede estar vacío")

    categoria_existente = db.scalar(select(Categoria).where(Categoria.nombre == nombre))
    if categoria_existente:
        raise HTTPException(status_code=400, detail="La categoría ya existe")
    
    max_orden = db.scalar(select(func.max(Categoria.orden))) or 0
    nueva = Categoria(nombre=nombre, orden=max_orden + 1)
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return nueva


@app.delete("/api/categorias/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_categoria(categoria_id: int, db: Session = Depends(get_db)):
    categoria = db.get(Categoria, categoria_id)
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    productos = db.scalars(select(Producto).where(Producto.categoria_id == categoria_id)).all()
    if productos:
        raise HTTPException(status_code=400, detail="No se puede eliminar: hay productos en esta categoría")
    db.delete(categoria)
    db.commit()


class CategoriaReordenarItem(BaseModel):
    id: int
    orden: int


@app.put("/api/categorias/reordenar", response_model=list[CategoriaOut])
def reordenar_categorias(items: list[CategoriaReordenarItem], db: Session = Depends(get_db)):
    for item in items:
        categoria = db.get(Categoria, item.id)
        if categoria:
            categoria.orden = item.orden
    db.commit()
    return db.scalars(select(Categoria).order_by(Categoria.orden.asc(), Categoria.nombre)).all()


@app.get("/api/productos", response_model=list[ProductoOut])
def obtener_productos(
    nombre: str | None = None,
    categoria_id: int | None = None,
    sort: str | None = None,
    ver_todos: bool = False,
    db: Session = Depends(get_db),
):
    query = (
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.activo == True)
    )
    if nombre:
        query = query.where(Producto.nombre.ilike(f"%{nombre}%"))
    if categoria_id:
        query = query.where(Producto.categoria_id == categoria_id)

    if not ver_todos:
        query = query.where(Producto.stock > 0)

    if sort == "price_asc":
        query = query.order_by(Producto.precio.asc())
    elif sort == "price_desc":
        query = query.order_by(Producto.precio.desc())
    elif sort == "newest":
        query = query.order_by(Producto.id.desc())

    return db.scalars(query).all()


@app.get("/api/productos/categoria/{categoria_id}", response_model=list[ProductoOut])
def obtener_productos_por_categoria(categoria_id: int, db: Session = Depends(get_db)):
    return db.scalars(
        select(Producto)
        .options(selectinload(Producto.imagenes), joinedload(Producto.categoria_rel))
        .where(Producto.activo == True, Producto.categoria_id == categoria_id)
    ).all()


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


def _guardar_imagenes_producto(producto: Producto, images: List[UploadFile], db: Session) -> None:
    for idx, imagen in enumerate(images):
        if not imagen.filename:
            continue
        ext = os.path.splitext(imagen.filename)[1].lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            logger.warning(
                "Imagen ignorada para producto %s: extensión '%s' no permitida (archivo: %s)",
                producto.id, ext, imagen.filename,
            )
            continue
        nombre_archivo = f"{uuid.uuid4().hex}{ext}"
        destino = os.path.join(IMAGES_DIR, nombre_archivo)
        with open(destino, "wb") as buffer:
            shutil.copyfileobj(imagen.file, buffer)
        logger.info(
            "Imagen guardada para producto %s: %s -> %s (bytes=%s, existe=%s)",
            producto.id, imagen.filename, destino,
            os.path.getsize(destino) if os.path.exists(destino) else 0,
            os.path.exists(destino),
        )
        db.add(
            ProductoImagen(
                producto_id=producto.id,
                url=f"/static/images/{nombre_archivo}",
                orden=idx,
            )
        )


def _eliminar_imagenes_producto(producto: Producto, db: Session) -> None:
    for imagen in list(producto.imagenes):
        ruta = os.path.join(STATIC_DIR, imagen.url.replace("/static/", ""))
        existia = os.path.exists(ruta)
        if existia:
            os.remove(ruta)
        logger.info(
            "Imagen eliminada de producto %s: %s (archivo existía=%s)",
            producto.id, ruta, existia,
        )
        db.delete(imagen)


@app.post("/api/productos", response_model=ProductoOut, status_code=status.HTTP_201_CREATED)
def crear_producto(
    nombre: str = Form(...),
    precio: float = Form(...),
    stock: int = Form(10),
    categoria_id: int | None = Form(None),
    descripcion: str | None = Form(None),
    images: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    nuevo_producto = Producto(
        nombre=nombre,
        precio=Decimal(str(precio)),
        stock=stock,
        categoria_id=categoria_id,
        descripcion=descripcion,
        activo=True,
    )
    db.add(nuevo_producto)
    db.flush()

    _guardar_imagenes_producto(nuevo_producto, images, db)

    db.commit()
    db.refresh(nuevo_producto)
    return nuevo_producto


def _normalizar_columna_excel(valor) -> str:
    """Normaliza cabeceras: minúsculas, sin espacios ni acentos."""
    texto = unicodedata.normalize("NFKD", str(valor).strip().lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


# Importación masiva de productos desde un archivo Excel (.xlsx)
@app.post("/api/productos/importar")
async def importar_productos_excel(
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if not archivo.filename or not archivo.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un Excel con extensión .xlsx")

    try:
        contenido = await archivo.read()
        if not contenido:
            raise ValueError("el archivo está vacío")
        df = pd.read_excel(BytesIO(contenido))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"No se pudo leer el archivo Excel: {exc}")

    df.columns = [_normalizar_columna_excel(col) for col in df.columns]

    faltantes = [col for col in ("nombre", "precio") if col not in df.columns]
    if faltantes:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Faltan columnas obligatorias: {', '.join(faltantes)}. "
                "Cabeceras esperadas: nombre, descripcion, precio, stock, categoria"
            ),
        )

    creados = 0
    errores: list[dict] = []
    cache_categorias: dict[str, int] = {}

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

                categoria_val = fila.get("categoria", "")
                categoria_nombre = str(categoria_val).strip() if pd.notna(categoria_val) else ""
                if categoria_nombre:
                    clave_categoria = categoria_nombre.lower()

                    if clave_categoria in cache_categorias:
                        categoria_id = cache_categorias[clave_categoria]
                    else:
                        categoria = db.scalars(
                            select(Categoria).where(func.lower(Categoria.nombre) == clave_categoria)
                        ).first()
                        if not categoria:
                            categoria = Categoria(nombre=categoria_nombre)
                            db.add(categoria)
                            db.flush()
                        categoria_id = categoria.id

                producto = Producto(
                    nombre=nombre_producto,
                    precio=precio,
                    stock=stock,
                    categoria_id=categoria_id,
                    descripcion=descripcion,
                    activo=True,
                )
                db.add(producto)
                db.flush()

            if clave_categoria and categoria_id is not None:
                cache_categorias.setdefault(clave_categoria, categoria_id)
            creados += 1

        except Exception as exc:
            errores.append({
                "fila": numero_fila,
                "nombre": nombre_producto or None,
                "error": str(exc),
            })

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al guardar los productos importados: {exc}")

    return {
        "total_filas": int(len(df)),
        "creados": creados,
        "errores": len(errores),
        "detalle_errores": errores,
    }


@app.put("/api/admin/productos/{producto_id}", response_model=ProductoOut)
@app.put("/api/productos/{producto_id}", response_model=ProductoOut)
def actualizar_producto(
    producto_id: int,
    nombre: str | None = Form(None),
    precio: float | None = Form(None),
    stock: int | None = Form(None),
    categoria_id: int | None = Form(None),
    descripcion: str | None = Form(None),
    imagenes_existentes: str = Form("[]"), # JSON array con IDs de imágenes a conservar, en orden
    images: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    if nombre is not None: producto.nombre = nombre
    if precio is not None: producto.precio = Decimal(str(precio))
    if stock is not None: producto.stock = stock
    if categoria_id is not None: producto.categoria_id = categoria_id
    if descripcion is not None: producto.descripcion = descripcion

    # Procesar imágenes existentes
    try:
        ids_mantener = json.loads(imagenes_existentes)
    except Exception:
        # Fallback de seguridad: si no se envía el JSON correctamente, conservamos todo
        ids_mantener = [img.id for img in producto.imagenes]

    # Eliminar las imágenes que el usuario quitó y reordenar las que dejó
    imagenes_actuales = list(producto.imagenes)
    for img in imagenes_actuales:
        if img.id not in ids_mantener:
            ruta = os.path.join(STATIC_DIR, img.url.replace("/static/", ""))
            existia = os.path.exists(ruta)
            if existia:
                os.remove(ruta)
            logger.info("Imagen eliminada individualmente de producto %s: %s", producto.id, ruta)
            db.delete(img)
        else:
            # Actualiza el orden basándose en la posición del ID en el array JSON
            img.orden = ids_mantener.index(img.id)

    db.flush()

    # Guardar las NUEVAS imágenes a continuación de las existentes
    orden_base = len(ids_mantener)
    if any(imagen.filename for imagen in images):
        for idx, imagen in enumerate(images):
            if not imagen.filename:
                continue
            ext = os.path.splitext(imagen.filename)[1].lower()
            if ext not in ALLOWED_IMAGE_EXTS:
                continue
            nombre_archivo = f"{uuid.uuid4().hex}{ext}"
            destino = os.path.join(IMAGES_DIR, nombre_archivo)
            with open(destino, "wb") as buffer:
                shutil.copyfileobj(imagen.file, buffer)
            db.add(
                ProductoImagen(
                    producto_id=producto.id,
                    url=f"/static/images/{nombre_archivo}",
                    orden=orden_base + idx,
                )
            )

    db.commit()
    db.refresh(producto)
    return producto


@app.patch("/api/productos/{producto_id}/stock", response_model=ProductoOut)
def actualizar_stock(producto_id: int, stock: int = Form(ge=0), db: Session = Depends(get_db)):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    producto.stock = stock
    db.commit()
    db.refresh(producto)
    return producto


def _eliminar_orden_huerfana(db: Session, orden_id: int) -> None:
    try:
        db.rollback()
        orden = db.get(Orden, orden_id)
        if orden is not None:
            db.delete(orden)
            db.commit()
    except Exception as exc:
        db.rollback()
        print(f"⚠️ No se pudo eliminar la orden huérfana {orden_id}:", exc)


# Tarifas de envío dinámicas por prefijo de Código Postal argentino
@app.get("/api/envios/calcular")
def calcular_costo_envio(cp: str):
    cp = cp.strip()
    if cp.startswith(("40", "41")):
        return {"costo": 2500, "zona": "Local / Provincial"}
    if cp.startswith(("1", "2")) or cp.startswith(("42", "43", "44", "45", "46")):
        return {"costo": 5500, "zona": "Buenos Aires, Centro y NOA"}
    return {"costo": 8000, "zona": "Resto del país"}


# Cotización de envío real vía API de Andreani
@app.get("/api/envios/cotizar")
async def endpoint_cotizar_envio(cp_destino: str, peso: int = 1000, valor: float = 0.0):
    """
    Consulta el costo de envío.
    Ejemplo de uso desde el frontend: /api/envios/cotizar?cp_destino=1000&peso=1500&valor=50000
    """
    tarifa = await cotizar_envio(cp_destino, peso, valor)
    return {"proveedor": "Andreani", "cotizacion": tarifa}


# Puente de redirección desde Mercado Pago (vía Ngrok HTTPS) hacia el frontend local
@app.get("/api/mp/retorno/{estado}")
def retorno_mercadopago(estado: str, request: Request):
    # Capturamos el ID de la orden que envía Mercado Pago
    orden_id = request.query_params.get("external_reference")
    
    if estado == "success":
        # Inyectamos el ID en la URL para que el frontend despliegue el botón
        url = f"http://localhost:3000/pago-exitoso?orden={orden_id}" if orden_id else "http://localhost:3000/pago-exitoso"
        return RedirectResponse(url=url, status_code=302)
    elif estado == "failure":
        return RedirectResponse(url="http://localhost:3000/checkout", status_code=302)
    
    return RedirectResponse(url="http://localhost:3000/mis-pedidos", status_code=302)

@app.post("/api/ordenes", status_code=status.HTTP_201_CREATED)
def crear_orden(payload: OrdenCreate, db: Session = Depends(get_db)):
    ids = {item.producto_id for item in payload.items}
    productos = db.scalars(select(Producto).where(Producto.id.in_(ids), Producto.activo == True)).all()
    productos_por_id = {p.id: p for p in productos}

    total = Decimal("0")
    items_para_guardar = []
    for item in payload.items:
        producto = productos_por_id[item.producto_id]
        if producto.stock < item.cantidad:
            raise HTTPException(
                status_code=400,
                detail=f"Lo sentimos, el producto '{producto.nombre}' se acaba de agotar o no tiene stock suficiente."
            )
        precio = Decimal(producto.precio)
        total += precio * item.cantidad
        items_para_guardar.append(ItemOrden(producto_id=producto.id, cantidad=item.cantidad, precio_unitario=precio))

    total += Decimal(str(payload.costo_envio))

    # ---- Find or Create Usuario ----
    usuario = None
    if payload.cliente_email:
        usuario = db.scalars(select(Usuario).where(Usuario.email == payload.cliente_email)).first()
        if not usuario:
            nombre_completo = f"{payload.cliente_nombre or ''} {payload.cliente_apellido or ''}".strip()
            usuario = Usuario(
                nombre=nombre_completo,
                email=payload.cliente_email,
                telefono=payload.cliente_telefono
            )
            db.add(usuario)
            db.commit()
            db.refresh(usuario)

    nueva_orden = Orden(
        total=total,
        items=items_para_guardar,
        tipo_envio=payload.tipo_envio,
        costo_envio=Decimal(str(payload.costo_envio)),
        direccion_envio=payload.direccion_envio,
        usuario_id=usuario.id if usuario else None,
    )
    db.add(nueva_orden)
    db.commit()

    nueva_orden = db.scalars(
        select(Orden)
        .options(
            joinedload(Orden.cliente),
            joinedload(Orden.items).joinedload(ItemOrden.producto),
        )
        .where(Orden.id == nueva_orden.id)
    ).unique().first()

    if not nueva_orden:
        raise HTTPException(status_code=500, detail="Error interno: No se pudo recargar la orden")

    orden_id = nueva_orden.id

    # ---- Preparar Mercado Pago ----
    items_mp = []
    for item in nueva_orden.items:
        items_mp.append({
            "title": str(item.producto.nombre),
            "quantity": int(item.cantidad),
            "unit_price": float(item.precio_unitario),
            "currency_id": "ARS",
        })

    if nueva_orden.costo_envio > 0:
        items_mp.append({
            "title": "Costo de Envío Logístico",
            "quantity": 1,
            "unit_price": float(nueva_orden.costo_envio),
            "currency_id": "ARS",
        })

    # Preparar datos de dirección y comprador solo con campos válidos
    dir_data = {}
    if payload.direccion_envio:
        try:
            dir_data = json.loads(payload.direccion_envio) if isinstance(payload.direccion_envio, str) else payload.direccion_envio
        except Exception:
            pass

    payer_data: dict = {
        "email": payload.cliente_email if payload.cliente_email else "clientedeprueba@gmail.com",
    }
    if payload.cliente_nombre:
        payer_data["name"] = payload.cliente_nombre
    if payload.cliente_apellido:
        payer_data["surname"] = payload.cliente_apellido
    if payload.cliente_telefono:
        payer_data["phone"] = {"number": str(payload.cliente_telefono)}
    if dir_data.get("dni_destinatario"):
        payer_data["identification"] = {
            "type": "DNI",
            "number": str(dir_data.get("dni_destinatario"))
        }
    if dir_data.get("calle") or dir_data.get("codigo_postal"):
        payer_data["address"] = {
            "zip_code": str(dir_data.get("codigo_postal", "")),
            "street_name": str(dir_data.get("calle", "")),
            "street_number": int(dir_data.get("numero", 0)) if str(dir_data.get("numero", "0")).isdigit() else 0
        }

    preference_data = {
        "items": items_mp,
        "payer": payer_data,
        "back_urls": {
            "success": f"{NGROK_PUBLIC_URL}/api/mp/retorno/success",
            "failure": f"{NGROK_PUBLIC_URL}/api/mp/retorno/failure",
            "pending": f"{NGROK_PUBLIC_URL}/api/mp/retorno/pending"
        },
        "notification_url": f"{NGROK_PUBLIC_URL}/webhook/mercadopago",
        "auto_return": "approved",
        "external_reference": str(nueva_orden.id)
    }

    try:
        preference_response = mp_sdk.preference().create(preference_data)
    except Exception as exc:
        _eliminar_orden_huerfana(db, orden_id)
        print("❌ ERROR MP (excepción):", exc)
        raise HTTPException(status_code=502, detail="No se pudo comunicar con Mercado Pago")

    if not isinstance(preference_response, dict) or preference_response.get("status") not in [200, 201]:
        _eliminar_orden_huerfana(db, orden_id)
        print("❌ ERROR MP:", preference_response)
        raise HTTPException(status_code=502, detail="Mercado Pago no aceptó la creación de la preferencia")

    respuesta_mp = preference_response.get("response") or {}
    init_point = respuesta_mp.get("sandbox_init_point") or respuesta_mp.get("init_point")
    if not init_point:
        _eliminar_orden_huerfana(db, orden_id)
        print("❌ ERROR MP (sin init_point):", preference_response)
        raise HTTPException(status_code=502, detail="Mercado Pago no devolvió un enlace de pago válido")

    return {
        "id": orden_id,
        "init_point": init_point,
    }


@app.post("/webhook/mercadopago")
async def mercadopago_webhook(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    try:
        body = await request.json()
        print("🔔 Webhook MP recibido:", body)
        
        if body.get("type") == "payment":
            payment_id = body.get("data", {}).get("id")
            if not payment_id:
                return {"status": "ignored"}
            
            payment_response = mp_sdk.payment().get(payment_id)
            if payment_response.get("status") != 200:
                print("❌ Error obteniendo pago:", payment_response)
                return {"status": "error"}
            
            payment = payment_response["response"]
            external_reference = payment.get("external_reference")
            payment_status = payment.get("status")
            
            if not external_reference:
                return {"status": "ignored"}
            
            orden_id = int(external_reference)

            orden = db.scalars(
                select(Orden)
                .options(
                    joinedload(Orden.cliente),
                    joinedload(Orden.items).joinedload(ItemOrden.producto),
                )
                .where(Orden.id == orden_id)
            ).unique().first()

            if not orden:
                print(f"❌ Orden {orden_id} no encontrada")
                return {"status": "not_found"}

            if payment_status == "approved" and orden.estado != "pagado":
                orden.estado = "pagado"

                for item in orden.items:
                    producto = item.producto
                    if producto:
                        producto.stock = max(0, producto.stock - item.cantidad)

                        if producto.stock == 0:

                            background_tasks.add_task(
                                enviar_alerta_stock_agotado,
                                producto.id,
                                producto.nombre
                            )
                            print(f"🚨 PRODUCTO AGOTADO Y DESACTIVADO: {producto.nombre} (ID: {producto.id})")

                        elif producto.stock <= LOW_STOCK_THRESHOLD:
                            background_tasks.add_task(
                                enviar_alerta_stock_bajo,
                                producto.id,
                                producto.nombre,
                                producto.stock
                            )
                            print(f"⚠️ Alerta stock bajo: {producto.nombre} (ID: {producto.id}) - Stock: {producto.stock}")

                items_para_email = [
                    {
                        "cantidad": item.cantidad,
                        "producto_nombre": item.producto.nombre,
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

                db.commit()
                print(f"✅ Orden {orden_id} marcada como pagada y stock descontado")

                background_tasks.add_task(enviar_alerta_venta, detalles_venta)
        
        return {"status": "ok"}
    except Exception as e:
        print("❌ Error en webhook:", str(e))
        return {"status": "error", "detail": str(e)}


@app.get("/api/ordenes/{orden_id}/factura")
def descargar_factura(orden_id: int, db: Session = Depends(get_db)):
    orden = db.scalars(
        select(Orden)
        .options(joinedload(Orden.items).joinedload(ItemOrden.producto))
        .where(Orden.id == orden_id)
    ).unique().first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=18, style="B")
    pdf.cell(0, 15, text="ElectroStore - Comprobante de Compra", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.cell(0, 5, text="", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_font("helvetica", size=12)
    pdf.cell(0, 8, text=f"Orden N°: {orden.id}", new_x="LMARGIN", new_y="NEXT")
    if orden.fecha_creacion:
        pdf.cell(0, 8, text=f"Fecha: {orden.fecha_creacion.strftime('%d/%m/%Y %H:%M')}", new_x="LMARGIN", new_y="NEXT")
    if orden.direccion_envio:
        try:
            dir_data = json.loads(orden.direccion_envio) if isinstance(orden.direccion_envio, str) else orden.direccion_envio
            partes = []
            if dir_data.get('calle'):
                direccion = dir_data['calle']
                if dir_data.get('numero'):
                    direccion += f" {dir_data['numero']}"
                partes.append(direccion)
            if dir_data.get('piso') and dir_data['piso']:
                partes.append(f"Piso {dir_data['piso']}")
            if dir_data.get('departamento') and dir_data['departamento']:
                partes.append(f"Depto {dir_data['departamento']}")
            if dir_data.get('localidad'):
                partes.append(dir_data['localidad'])
            if dir_data.get('provincia'):
                partes.append(dir_data['provincia'])
            if dir_data.get('codigo_postal'):
                partes.append(f"CP {dir_data['codigo_postal']}")
            direccion_formateada = ", ".join(partes)
            pdf.cell(0, 8, text=f"Entrega: {direccion_formateada}", new_x="LMARGIN", new_y="NEXT")
        except Exception:
            pdf.cell(0, 8, text=f"Entrega: {orden.direccion_envio}", new_x="LMARGIN", new_y="NEXT")
        
    pdf.cell(0, 8, text="", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_font("helvetica", size=11, style="B")
    pdf.cell(90, 10, text="Producto", border=1, align="C")
    pdf.cell(30, 10, text="Cant.", border=1, align="C")
    pdf.cell(35, 10, text="Precio", border=1, align="C")
    pdf.cell(35, 10, text="Subtotal", border=1, align="C", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_font("helvetica", size=11)
    for item in orden.items:
        nombre_prod = str(item.producto.nombre)
        subtotal = float(item.cantidad) * float(item.precio_unitario)
        pdf.cell(90, 10, text=nombre_prod, border=1)
        pdf.cell(30, 10, text=str(item.cantidad), border=1, align="C")
        pdf.cell(35, 10, text=f"${float(item.precio_unitario):,.2f}", border=1, align="R")
        pdf.cell(35, 10, text=f"${subtotal:,.2f}", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    
    if orden.costo_envio > 0:
        pdf.cell(90, 10, text="Costo de Envío Logístico", border=1)
        pdf.cell(30, 10, text="1", border=1, align="C")
        pdf.cell(35, 10, text=f"${float(orden.costo_envio):,.2f}", border=1, align="R")
        pdf.cell(35, 10, text=f"${float(orden.costo_envio):,.2f}", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    
    pdf.set_font("helvetica", size=12, style="B")
    pdf.cell(155, 10, text="Total: ", align="R")
    pdf.cell(35, 10, text=f"${float(orden.total):,.2f}", border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf_bytes = bytes(pdf.output())
    return StreamingResponse(BytesIO(pdf_bytes), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="factura_orden_{orden_id}.pdf"'})


@app.get("/api/ordenes/{orden_id}/etiqueta-envio")
def descargar_etiqueta_envio(orden_id: int, db: Session = Depends(get_db)):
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
    pdf.cell(0, 4, text=f"ORDEN {orden.id} | {fecha_txt} {hora_txt} | {tipo_envio_txt}", new_x="LMARGIN", new_y="NEXT")
    pdf.line(5, pdf.y, pdf.w - 5, pdf.y)
    pdf.ln(3)

    # Destinatario
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("helvetica", size=8, style="B")
    pdf.cell(0, 4, text="DESTINATARIO", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    pdf.set_font("helvetica", size=15, style="B")
    pdf.multi_cell(0, 8, text=nombre_destinatario, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("helvetica", size=13, style="B")
    pdf.multi_cell(0, 7, text=direccion_linea, align="L", new_x="LMARGIN", new_y="NEXT")

    if ciudad_linea:
        pdf.set_font("helvetica", size=12, style="B")
        pdf.multi_cell(0, 7, text=ciudad_linea, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(1)
    pdf.set_font("helvetica", size=10, style="B")
    pdf.cell(0, 5, text=f"TEL: {telefono_destinatario}", new_x="LMARGIN", new_y="NEXT")
    if cp:
        pdf.cell(0, 5, text=f"CP: {cp}", new_x="LMARGIN", new_y="NEXT")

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
        pdf.multi_cell(0, 5, text=observaciones, border="LBR", fill=True, align="L", new_x="LMARGIN", new_y="NEXT")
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
            .where(Producto.stock <= LOW_STOCK_THRESHOLD, Producto.activo == True)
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
                <td style="padding: 12px; font-weight: 600; color: {color};">{p.nombre}</td>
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
        print("✅ Reporte diario de stock enviado por correo.")

    except Exception as e:
        print(f"❌ Error al enviar reporte de stock diario: {e}")
    finally:
        db.close()


# --- INICIALIZADOR DEL SCHEDULER ---
scheduler = AsyncIOScheduler()

@app.on_event("startup")
def iniciar_tareas_programadas():
    # Programar la revisión para todos los días a las 08:00 AM
    scheduler.add_job(revision_diaria_stock, 'cron', hour=8, minute=0)
    scheduler.start()
    print("⏰ Reloj interno iniciado. Revisión de stock programada para las 08:00 AM todos los días.")


# ============================================
# DASHBOARD - MÉTRICAS
# ============================================
@app.get("/api/metricas")
def obtener_metricas(db: Session = Depends(get_db)):
    estados_incluidos = ("pagado", "en camino", "entregado")
    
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
            if isinstance(fecha_obj, datetime):
                fecha_str = fecha_obj.strftime("%d/%m")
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