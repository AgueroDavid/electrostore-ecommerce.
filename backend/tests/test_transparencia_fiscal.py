from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import re
import zlib

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.comprobante_pdf import calcular_precio_sin_impuestos, generar_comprobante_pdf_bytes
from app.db.session import Base, get_db
from app.main import ItemOrden, Orden, Producto, Usuario, app

ADMIN_TOKEN = "secret-admin-test-token"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_session_factory):
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session_factory, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)

    def _override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extrae texto legible de streams FlateDecode respetando `/Length N`."""
    chunks: list[str] = []
    for match in re.finditer(rb"/Length\s+(\d+)\s*>>\s*stream(?:\r\n|\n)", pdf_bytes):
        length = int(match.group(1))
        raw_stream = pdf_bytes[match.end() : match.end() + length]
        try:
            decoded = zlib.decompress(raw_stream).decode("latin-1", errors="ignore")
        except zlib.error:
            decoded = raw_stream.decode("latin-1", errors="ignore")
        chunks.append(decoded)
    if chunks:
        return "\n".join(chunks)

    for match in re.finditer(rb"stream(?:\r\n|\n)(.*?)\nendstream", pdf_bytes, re.DOTALL):
        raw_stream = match.group(1)
        for candidato in (raw_stream, raw_stream[:-1] if raw_stream.endswith(b"\r") else raw_stream):
            try:
                decoded = zlib.decompress(candidato).decode("latin-1", errors="ignore")
                break
            except zlib.error:
                decoded = raw_stream.decode("latin-1", errors="ignore")
        chunks.append(decoded)
    return "\n".join(chunks)


def _excel_bytes(df: pd.DataFrame) -> BytesIO:
    buf = BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)
    return buf


def test_default_21_y_calculo_exacto_precio_sin_impuestos(client):
    # Producto sin enviar alicuota_iva -> default 21.0
    r_default = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={"nombre": "Smart TV 55", "precio": "450000", "stock": "5"},
    )
    assert r_default.status_code == 201, r_default.text
    p_21 = r_default.json()
    assert p_21["alicuota_iva"] == 21.0
    assert p_21["precio_sin_impuestos"] == 371900.83

    # Producto con alicuota 10.5% (Informática / Reducida)
    r_105 = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={"nombre": "Notebook Pro", "precio": "450000", "stock": "4", "alicuota_iva": "10.5"},
    )
    assert r_105.status_code == 201, r_105.text
    p_105 = r_105.json()
    assert p_105["alicuota_iva"] == 10.5
    assert p_105["precio_sin_impuestos"] == 407239.82

    # Producto exento (0%)
    r_0 = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={"nombre": "Libro Técnico", "precio": "450000", "stock": "10", "alicuota_iva": "0"},
    )
    assert r_0.status_code == 201, r_0.text
    p_0 = r_0.json()
    assert p_0["alicuota_iva"] == 0.0
    assert p_0["precio_sin_impuestos"] == 450000.0

    # Verificar que GET /api/productos y GET /api/productos/{id} exponen ambos campos
    detalle = client.get(f"/api/productos/{p_105['id']}").json()
    assert detalle["alicuota_iva"] == 10.5
    assert detalle["precio_sin_impuestos"] == 407239.82

    listado = client.get("/api/productos").json()
    por_id = {p["id"]: p for p in listado}
    assert por_id[p_21["id"]]["precio_sin_impuestos"] == 371900.83
    assert por_id[p_105["id"]]["precio_sin_impuestos"] == 407239.82
    assert por_id[p_0["id"]]["precio_sin_impuestos"] == 450000.0


@pytest.mark.parametrize("alicuota_invalida", ["15", "-5", "27", "10.25", "abc"])
def test_rechaza_alicuotas_invalidas_en_post_put_y_co11(client, alicuota_invalida):
    # POST rechazado
    res_post = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "Prod Inválido",
            "precio": "10000",
            "stock": "3",
            "alicuota_iva": alicuota_invalida,
        },
    )
    assert res_post.status_code == 422

    # Crear uno válido para probar PUT y CO-11
    creado = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={"nombre": "Prod Base", "precio": "10000", "stock": "3"},
    ).json()

    res_put = client.put(
        f"/api/admin/productos/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"alicuota_iva": alicuota_invalida},
    )
    assert res_put.status_code == 422

    # En CO-11 con valor numérico inválido (si es numérico)
    try:
        num = float(alicuota_invalida)
    except ValueError:
        return
    res_co11 = client.post(
        f"/api/admin/productos/{creado['id']}/revertir",
        headers=ADMIN_HEADERS,
        json={"alicuota_iva": num},
    )
    assert res_co11.status_code == 422


def test_editar_y_revertir_alicuota_iva_via_co11(client):
    creado = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={"nombre": "Placa Video", "precio": "450000", "stock": "5", "alicuota_iva": "21"},
    ).json()
    assert creado["alicuota_iva"] == 21.0
    assert creado["precio_sin_impuestos"] == 371900.83

    # Editar a 10,5 (con coma decimal)
    editado = client.put(
        f"/api/admin/productos/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"alicuota_iva": "10,5"},
    )
    assert editado.status_code == 200, editado.text
    assert editado.json()["alicuota_iva"] == 10.5
    assert editado.json()["precio_sin_impuestos"] == 407239.82

    # Revertir vía CO-11 a 21.0
    revertido = client.post(
        f"/api/admin/productos/{creado['id']}/revertir",
        headers=ADMIN_HEADERS,
        json={"alicuota_iva": 21.0},
    )
    assert revertido.status_code == 200, revertido.text
    prod_rev = revertido.json()["producto"]
    assert prod_rev["alicuota_iva"] == 21.0
    assert prod_rev["precio_sin_impuestos"] == 371900.83


def test_importar_excel_con_y_sin_columna_alicuota_iva(client):
    # 1) Planilla sin columna alicuota_iva -> default 21.0
    df_sin = pd.DataFrame([{"nombre": "Mouse Clásico", "precio": 12100, "stock": 5}])
    r_sin = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "sin_iva.xlsx",
                _excel_bytes(df_sin),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r_sin.status_code == 200, r_sin.text
    assert r_sin.json()["creados"] == 1
    assert r_sin.json()["errores"] == 0

    # 2) Planilla con columna Alícuota IVA variada + fila inválida
    df_con = pd.DataFrame(
        [
            {"nombre": "Monitor 27", "precio": 450000, "stock": 4, "Alícuota IVA": "10,5"},
            {"nombre": "Teclado Mech", "precio": 121000, "stock": 6, "Alícuota IVA": "21"},
            {"nombre": "Manual Digital", "precio": 5000, "stock": 10, "Alícuota IVA": "0"},
            {"nombre": "Cable Vacío", "precio": 1210, "stock": 10, "Alícuota IVA": ""},
            {"nombre": "Fila Inválida", "precio": 10000, "stock": 2, "Alícuota IVA": "15"},
        ]
    )
    r_con = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "con_iva.xlsx",
                _excel_bytes(df_con),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r_con.status_code == 200, r_con.text
    body = r_con.json()
    assert body["creados"] == 4
    assert body["errores"] == 1
    assert body["detalle_errores"][0]["nombre"] == "Fila Inválida"

    prods = {p["nombre"]: p for p in client.get("/api/productos").json()}
    assert prods["Mouse Clásico"]["alicuota_iva"] == 21.0
    assert prods["Mouse Clásico"]["precio_sin_impuestos"] == 10000.0
    assert prods["Monitor 27"]["alicuota_iva"] == 10.5
    assert prods["Monitor 27"]["precio_sin_impuestos"] == 407239.82
    assert prods["Teclado Mech"]["alicuota_iva"] == 21.0
    assert prods["Teclado Mech"]["precio_sin_impuestos"] == 100000.0
    assert prods["Manual Digital"]["alicuota_iva"] == 0.0
    assert prods["Manual Digital"]["precio_sin_impuestos"] == 5000.0
    assert prods["Cable Vacío"]["alicuota_iva"] == 21.0
    assert prods["Cable Vacío"]["precio_sin_impuestos"] == 1000.0
    assert "Fila Inválida" not in prods


def test_comprobante_pdf_incluye_leyenda_transparencia_fiscal_sin_alterar_total(db_session):
    usuario = Usuario(nombre="Cliente Fiscal", email="fiscal@test.com", telefono="1122334455")
    prod_21 = Producto(
        nombre="Auriculares BT",
        precio=Decimal("121000.00"),
        stock=10,
        activo=True,
        alicuota_iva=Decimal("21.00"),
    )
    prod_105 = Producto(
        nombre="SSD NVMe 1TB",
        precio=Decimal("110500.00"),
        stock=10,
        activo=True,
        alicuota_iva=Decimal("10.50"),
    )
    db_session.add_all([usuario, prod_21, prod_105])
    db_session.flush()

    orden = Orden(
        total=Decimal("235000.00"),  # 121000 + 110500 + 3500 envío
        fecha_creacion=datetime(2026, 6, 15, 14, 30, tzinfo=timezone.utc),
        tipo_envio="envio_domicilio",
        costo_envio=Decimal("3500.00"),
        direccion_envio='{"calle": "Av. Corrientes", "numero": "1234", "localidad": "CABA"}',
        estado="pagado",
        id_pago="MP-FISCAL-1",
        usuario_id=usuario.id,
    )
    db_session.add(orden)
    db_session.flush()

    db_session.add_all(
        [
            ItemOrden(
                orden_id=orden.id,
                producto_id=prod_21.id,
                cantidad=1,
                precio_unitario=Decimal("121000.00"),
            ),
            ItemOrden(
                orden_id=orden.id,
                producto_id=prod_105.id,
                cantidad=1,
                precio_unitario=Decimal("110500.00"),
            ),
        ]
    )
    db_session.commit()
    db_session.refresh(orden)

    pdf_bytes = generar_comprobante_pdf_bytes(orden)
    assert pdf_bytes.startswith(b"%PDF")

    texto = _extract_pdf_text(pdf_bytes)
    # 121000 / 1.21 = 100000.00; 110500 / 1.105 = 100000.00 -> Subtotal neto = 200000.00, IVA = 31500.00
    assert "Ley 27.743" in texto
    assert "Subtotal sin Impuestos Nacionales:" in texto
    assert "$ 200.000,00" in texto
    assert "IVA contenido estimado:" in texto
    assert "$ 31.500,00" in texto
    # El total abonado permanece intacto
    assert "$ 235.000,00" in texto
    assert "Costo de Env" not in texto
    assert calcular_precio_sin_impuestos(450000, 21.0) == 371900.83
    assert calcular_precio_sin_impuestos(450000, 10.5) == 407239.82
    assert calcular_precio_sin_impuestos(450000, 0.0) == 450000.0
