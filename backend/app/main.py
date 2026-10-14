import os
import json
from datetime import datetime
from decimal import Decimal
from io import BytesIO

import mercadopago
from fastapi import FastAPI, Depends, HTTPException, status, Form, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fpdf import FPDF
from pydantic import BaseModel, Field, SecretStr, EmailStr
from typing import Optional
from dotenv import load_dotenv
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig, MessageType

from sqlalchemy import Column, Integer, String, Numeric, Boolean, DateTime, ForeignKey, func, select, Text
from sqlalchemy.orm import Session, relationship, Mapped, mapped_column, joinedload

from app.db.session import Base, engine, get_db

# Carga variables
load_dotenv() 

mp_access_token = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "").strip()
mp_sdk = mercadopago.SDK(mp_access_token)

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
            import json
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
    
    mensaje_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #1f2937; max-width: 600px; margin: 0 auto; padding: 24px;">
        <div style="background: linear-gradient(135deg, #1e40af 0%, #3b82f6 100%); border-radius: 12px 12px 0 0; padding: 24px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-weight: 700;">¡Nueva Venta Registrada! 🎉</h1>
        </div>
        
        <div style="background: white; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 12px 12px; padding: 24px;">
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
            
            <div style="text-align: center; margin-top: 32px; padding-top: 24px; border-top: 1px solid #e5e7eb;">
                <p style="margin: 0; color: #9ca3af; font-size: 14px;">ElectroStore - Sistema de E-commerce</p>
                <p style="margin: 8px 0 0 0; color: #9ca3af; font-size: 12px;">Este es un correo automático, no responda a este mensaje.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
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
    
    mensaje_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; color: #1f2937; max-width: 600px; margin: 0 auto; padding: 24px;">
        <div style="background: linear-gradient(135deg, #dc2626 0%, #ef4444 100%); border-radius: 12px 12px 0 0; padding: 24px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-weight: 700;">⚠️ Alerta de Stock Bajo</h1>
        </div>
        
        <div style="background: white; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 12px 12px; padding: 24px;">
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
            
            <div style="text-align: center; margin-top: 32px; padding-top: 24px; border-top: 1px solid #e5e7eb;">
                <p style="margin: 0; color: #9ca3af; font-size: 14px;">ElectroStore - Sistema de Alertas Automáticas</p>
                <p style="margin: 8px 0 0 0; color: #9ca3af; font-size: 12px;">Este es un correo automático, no responda a este mensaje.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    message = MessageSchema(
        subject=f"⚠️ Alerta Stock Bajo: {producto_nombre} (ID: {producto_id}) - ElectroStore",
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

    @property
    def categoria(self) -> str:
        return self.categoria_rel.nombre if self.categoria_rel else "General"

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


class ProductoOut(BaseModel):
    id: int
    nombre: str
    precio: float
    activo: bool
    stock: int
    categoria: str
    categoria_id: int | None = None
    descripcion: str | None = None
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

class ProductoCreate(BaseModel):
    nombre: str
    precio: float
    stock: int = 10
    categoria_id: int | None = None
    descripcion: Optional[str] = None

class ProductoUpdate(BaseModel):
    nombre: Optional[str] = None
    precio: Optional[float] = None
    activo: Optional[bool] = None
    stock: Optional[int] = None
    descripcion: Optional[str] = None
    categoria_id: Optional[int] = None

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="ElectroStore API", description="API para e-commerce de tecnología", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1.nip.io:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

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
    orden = db.get(Orden, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    
    # Recargar con cliente
    orden = db.scalars(select(Orden).options(joinedload(Orden.cliente)).where(Orden.id == orden_id)).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    
    estados_validos = ['pendiente', 'pagado', 'enviado', 'entregado', 'cancelado']
    if payload.estado not in estados_validos:
        raise HTTPException(status_code=400, detail=f"Estado inválido. Valores permitidos: {', '.join(estados_validos)}")
    
    orden.estado = payload.estado
    db.commit()
    db.refresh(orden)
    return orden


@app.put("/api/admin/ordenes/{orden_id}/estado_envio")
def actualizar_estado_envio(orden_id: int, payload: EstadoEnvioUpdate, db: Session = Depends(get_db)):
    orden = db.get(Orden, orden_id)
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    
    estados_envio_validos = ['Preparando', 'Listo para Retiro', 'Enviado', 'Entregado']
    if payload.estado_envio not in estados_envio_validos:
        raise HTTPException(status_code=400, detail=f"Estado de envío inválido. Valores permitidos: {', '.join(estados_envio_validos)}")
    
    orden.estado_envio = payload.estado_envio
    db.commit()
    db.refresh(orden)
    return {"mensaje": "Estado de envío actualizado", "estado_envio": orden.estado_envio}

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
    
    # Asignar orden = máximo actual + 1 (aparece al final)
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
    # Verificar si hay productos usando esta categoría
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
    # Devolver lista actualizada ordenada
    return db.scalars(select(Categoria).order_by(Categoria.orden.asc(), Categoria.nombre)).all()

@app.get("/api/productos", response_model=list[ProductoOut])
def obtener_productos(nombre: str | None = None, categoria_id: int | None = None, db: Session = Depends(get_db)):
    query = select(Producto).where(Producto.activo == True)
    if nombre:
        query = query.where(Producto.nombre.ilike(f"%{nombre}%"))
    if categoria_id:
        query = query.where(Producto.categoria_id == categoria_id)
    return db.scalars(query).all()

@app.get("/api/productos/categoria/{categoria_id}", response_model=list[ProductoOut])
def obtener_productos_por_categoria(categoria_id: int, db: Session = Depends(get_db)):
    return db.scalars(
        select(Producto).where(Producto.activo == True, Producto.categoria_id == categoria_id)
    ).all()


@app.get("/api/productos/{producto_id}", response_model=ProductoOut)
def obtener_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = db.scalars(select(Producto).where(Producto.id == producto_id, Producto.activo == True)).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto

@app.post("/api/productos", status_code=status.HTTP_201_CREATED)
def crear_producto(
    nombre: str = Form(...),
    precio: float = Form(...),
    stock: int = Form(10),
    categoria_id: int | None = Form(None),
    db: Session = Depends(get_db)
):
    nuevo_producto = Producto(
        nombre=nombre,
        precio=Decimal(str(precio)),
        stock=stock,
        categoria_id=categoria_id,
        activo=True
    )
    db.add(nuevo_producto)
    db.commit()
    db.refresh(nuevo_producto)
    return nuevo_producto

@app.delete("/api/productos/{producto_id}", response_model=ProductoOut)
@app.delete("/api/admin/productos/{producto_id}", response_model=ProductoOut)
def desactivar_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    producto.activo = False
    db.commit()
    db.refresh(producto)
    return producto

def _aplicar_cambios_producto(producto: Producto, payload: ProductoUpdate) -> None:
    if payload.nombre is not None:
        producto.nombre = payload.nombre
    if payload.precio is not None:
        producto.precio = Decimal(str(payload.precio))
    if payload.activo is not None:
        producto.activo = payload.activo
    if payload.stock is not None:
        producto.stock = payload.stock
    if payload.categoria_id is not None:
        producto.categoria_id = payload.categoria_id
    if payload.descripcion is not None:
        producto.descripcion = payload.descripcion

@app.put("/api/admin/productos/{producto_id}", response_model=ProductoOut)
def actualizar_producto(producto_id: int, payload: ProductoUpdate, db: Session = Depends(get_db)):
    producto = db.get(Producto, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    _aplicar_cambios_producto(producto, payload)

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

@app.post("/api/ordenes", status_code=status.HTTP_201_CREATED)
def crear_orden(background_tasks: BackgroundTasks, payload: OrdenCreate, db: Session = Depends(get_db)):
    ids = {item.producto_id for item in payload.items}
    productos = db.scalars(select(Producto).where(Producto.id.in_(ids), Producto.activo == True)).all()
    productos_por_id = {p.id: p for p in productos}

    total = Decimal("0")
    items_para_guardar = []
    for item in payload.items:
        producto = productos_por_id[item.producto_id]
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
    db.refresh(nueva_orden)
    # Recargar con cliente para la respuesta
    nueva_orden = db.scalars(select(Orden).options(
        joinedload(Orden.cliente)
    ).where(Orden.id == nueva_orden.id)).first()

    if not nueva_orden:
        raise HTTPException(status_code=500, detail="Error interno: No se pudo recargar la orden")

    # ---- Preparar Mercado Pago ----
    items_mp = []
    for item in nueva_orden.items:
        items_mp.append({
            "title": str(item.producto.nombre),
            "quantity": int(item.cantidad),
            "unit_price": float(item.precio_unitario),
            "currency_id": "ARS",
        })

    # CORRECCIÓN: Agregar costo si existe, sin importar si es correo o domicilio
    if nueva_orden.costo_envio > 0:
        items_mp.append({
            "title": "Costo de Envío Logístico",
            "quantity": 1,
            "unit_price": float(nueva_orden.costo_envio),
            "currency_id": "ARS",
        })

    preference_data = {
        "items": items_mp,
        "back_urls": {
            "success": "http://localhost:3000/pago-exitoso",
            "failure": "http://localhost:3000/carrito",
            "pending": "http://localhost:3000/carrito"
        },
        "notification_url": "https://yelp-onset-endurance.ngrok-free.dev/webhook/mercadopago",
        #"auto_return": "approved", "auto_return": "approved",auto_return eliminado temporalmente para permitir pruebas locales sin HTTPS
        "external_reference": str(nueva_orden.id)
    }
    
    preference_response = mp_sdk.preference().create(preference_data)
    
    if preference_response.get("status") not in [200, 201]:
        print("❌ ERROR MP:", preference_response)
        raise HTTPException(status_code=400, detail="Error en Mercado Pago")

    return {
        "id": nueva_orden.id, 
        "init_point": preference_response["response"]["sandbox_init_point"]
    }


@app.post("/webhook/mercadopago")
async def mercadopago_webhook(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    try:
        body = await request.json()
        print("🔔 Webhook MP recibido:", body)
        
        # Mercado Pago envía notificaciones de tipo "payment"
        if body.get("type") == "payment":
            payment_id = body.get("data", {}).get("id")
            if not payment_id:
                return {"status": "ignored"}
            
            # Obtener detalles del pago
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
            orden = db.get(Orden, orden_id)
            
            if not orden:
                print(f"❌ Orden {orden_id} no encontrada")
                return {"status": "not_found"}
            
            # Solo procesar si el pago fue aprobado y la orden no está ya pagada
            if payment_status == "approved" and orden.estado != "pagado":
                orden.estado = "pagado"
                
                # ---- Descuento de stock automático + Alerta stock bajo ----
                for item in orden.items:
                    producto = db.get(Producto, item.producto_id)
                    if producto:
                        producto.stock = max(0, producto.stock - item.cantidad)
                        db.add(producto)
                        
                        # Verificar si stock cayó por debajo del umbral
                        if producto.stock <= LOW_STOCK_THRESHOLD:
                            background_tasks.add_task(
                                enviar_alerta_stock_bajo,
                                producto.id,
                                producto.nombre,
                                producto.stock
                            )
                            print(f"⚠️ Alerta stock bajo: {producto.nombre} (ID: {producto.id}) - Stock: {producto.stock}")
                
                db.commit()
                # Recargar con cliente para que esté disponible en el email
                orden = db.scalars(select(Orden).options(joinedload(Orden.cliente)).where(Orden.id == orden_id)).first()

                if not orden:
                    print(f"Error: Orden {orden_id} no encontrada en el webhook")
                    return {"status": "error", "detail": "Orden no encontrada"}

                print(f"✅ Orden {orden_id} marcada como pagada y stock descontado")
                
                # Preparar datos para el email
                items_para_email = [
                    {
                        "cantidad": item.cantidad,
                        "producto_nombre": item.producto.nombre,
                        "precio_unitario": float(item.precio_unitario),
                    }
                    for item in orden.items
                ]
                
                cliente_data = {}
                direccion_envio_data = orden.direccion_envio
                
                # Enviar email en background
                background_tasks.add_task(
                    enviar_alerta_venta,
                    {
                        "orden_id": orden.id,
                        "total": float(orden.total),
                        "tipo_envio": orden.tipo_envio,
                        "items": items_para_email,
                        "cliente": cliente_data,
                        "direccion_envio": direccion_envio_data,
                    }
                )
        
        return {"status": "ok"}
    except Exception as e:
        print("❌ Error en webhook:", str(e))
        return {"status": "error", "detail": str(e)}


@app.get("/api/ordenes/{orden_id}/factura")
def descargar_factura(orden_id: int, db: Session = Depends(get_db)):
    orden = db.get(Orden, orden_id)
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