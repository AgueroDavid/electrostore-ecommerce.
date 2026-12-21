from decimal import Decimal
from io import BytesIO

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base, get_db
from app.main import Categoria, Producto, app

ADMIN_TOKEN = "secret-admin-test-token"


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


@pytest.mark.parametrize("cuotas", [0, 3, 6, 9, 12, 18])
def test_crear_producto_con_cuotas_validas_marca_y_envio_gratis(client, cuotas):
    headers = {"X-Admin-Token": ADMIN_TOKEN}
    res = client.post(
        "/api/productos",
        data={
            "nombre": f"Producto {cuotas}c",
            "precio": "120000",
            "stock": "5",
            "marca": "  Logitech  ",
            "envio_gratis": "true",
            "cuotas_sin_interes": str(cuotas),
        },
        headers=headers,
    )
    assert res.status_code == 201
    body = res.json()
    assert body["marca"] == "Logitech"
    assert body["envio_gratis"] is True
    assert body["cuotas_sin_interes"] == cuotas

    # También visible en GET /api/productos/{id}
    r_det = client.get(f"/api/productos/{body['id']}")
    assert r_det.status_code == 200
    assert r_det.json()["marca"] == "Logitech"
    assert r_det.json()["envio_gratis"] is True
    assert r_det.json()["cuotas_sin_interes"] == cuotas


@pytest.mark.parametrize("cuotas_invalidas", [5, 24, -3, 1, 7])
def test_rechaza_cuotas_sin_interes_invalidas_en_post_put_y_co11(
    client, db_session, cuotas_invalidas
):
    headers = {"X-Admin-Token": ADMIN_TOKEN}

    # POST
    r_post = client.post(
        "/api/productos",
        data={
            "nombre": "Mouse Invalido",
            "precio": "25000",
            "stock": "5",
            "cuotas_sin_interes": str(cuotas_invalidas),
        },
        headers=headers,
    )
    assert r_post.status_code == 422

    # Crear producto válido para probar PUT y CO-11
    prod = Producto(
        nombre="Mouse Base",
        precio=Decimal("25000.00"),
        stock=5,
        activo=True,
        marca="MSI",
        envio_gratis=False,
        cuotas_sin_interes=3,
    )
    db_session.add(prod)
    db_session.commit()
    prod_id = prod.id

    r_put = client.put(
        f"/api/admin/productos/{prod_id}",
        data={"cuotas_sin_interes": str(cuotas_invalidas)},
        headers=headers,
    )
    assert r_put.status_code == 422

    r_undo = client.post(
        f"/api/admin/productos/{prod_id}/revertir",
        json={"cuotas_sin_interes": cuotas_invalidas},
        headers=headers,
    )
    assert r_undo.status_code == 422


def test_editar_limpiar_marca_cuotas_y_revertir_con_co11(client, db_session):
    headers = {"X-Admin-Token": ADMIN_TOKEN}
    prod = Producto(
        nombre="Monitor 27",
        precio=Decimal("450000.00"),
        stock=4,
        activo=True,
        marca="MSI",
        envio_gratis=True,
        cuotas_sin_interes=6,
    )
    db_session.add(prod)
    db_session.commit()
    prod_id = prod.id

    # Editar: limpiar marca a "" (-> None), envio_gratis=false, cuotas=0
    r_edit = client.put(
        f"/api/admin/productos/{prod_id}",
        data={
            "nombre": "Monitor 27 Genérico",
            "marca": "",
            "envio_gratis": "false",
            "cuotas_sin_interes": "0",
        },
        headers=headers,
    )
    assert r_edit.status_code == 200
    body_edit = r_edit.json()
    assert body_edit["marca"] is None
    assert body_edit["envio_gratis"] is False
    assert body_edit["cuotas_sin_interes"] == 0

    db_session.expire_all()
    p_bd = db_session.get(Producto, prod_id)
    assert p_bd.marca is None
    assert p_bd.envio_gratis is False
    assert p_bd.cuotas_sin_interes == 0

    # CO-11: Ctrl+Z restaura marca="MSI", envio_gratis=True, cuotas_sin_interes=6
    r_undo = client.post(
        f"/api/admin/productos/{prod_id}/revertir",
        json={
            "nombre": "Monitor 27",
            "marca": "MSI",
            "envio_gratis": True,
            "cuotas_sin_interes": 6,
        },
        headers=headers,
    )
    assert r_undo.status_code == 200
    p_rev = r_undo.json()["producto"]
    assert p_rev["nombre"] == "Monitor 27"
    assert p_rev["marca"] == "MSI"
    assert p_rev["envio_gratis"] is True
    assert p_rev["cuotas_sin_interes"] == 6

    # CO-11 parcial: si no se envían marca/envio_gratis/cuotas, NO los sobrescribe
    r_undo_parcial = client.post(
        f"/api/admin/productos/{prod_id}/revertir",
        json={"nombre": "Monitor 27 Pro"},
        headers=headers,
    )
    assert r_undo_parcial.status_code == 200
    p_parcial = r_undo_parcial.json()["producto"]
    assert p_parcial["marca"] == "MSI"
    assert p_parcial["envio_gratis"] is True
    assert p_parcial["cuotas_sin_interes"] == 6


def test_filtros_server_side_en_get_productos_compatibles_con_general(client, db_session):
    cat_perif = Categoria(nombre="Periféricos", orden=0)
    db_session.add(cat_perif)
    db_session.flush()

    productos = [
        Producto(
            nombre="Mouse G Pro",
            precio=Decimal("90000.00"),
            stock=5,
            activo=True,
            categoria_id=cat_perif.id,
            marca="Logitech",
            envio_gratis=True,
            cuotas_sin_interes=6,
        ),
        Producto(
            nombre="Monitor Optix",
            precio=Decimal("350000.00"),
            stock=3,
            activo=True,
            categoria_id=cat_perif.id,
            marca="MSI",
            envio_gratis=True,
            cuotas_sin_interes=12,
        ),
        Producto(
            nombre="Cable HDMI",
            precio=Decimal("12000.00"),
            stock=10,
            activo=True,
            categoria_id=None,
            marca=None,
            envio_gratis=False,
            cuotas_sin_interes=3,
        ),
        Producto(
            nombre="Adaptador Sin Cuotas",
            precio=Decimal("8000.00"),
            stock=4,
            activo=True,
            categoria_id=None,
            marca=None,
            envio_gratis=False,
            cuotas_sin_interes=0,
        ),
    ]
    db_session.add_all(productos)
    db_session.commit()

    # Filtro por rango de precio + envio_gratis
    r_precio = client.get(
        "/api/productos",
        params={"precio_min": "50000", "precio_max": "200000", "envio_gratis": "true"},
    )
    assert r_precio.status_code == 200
    assert [p["nombre"] for p in r_precio.json()] == ["Mouse G Pro"]

    # Multiselección OR de cuotas (3 o 12) + orden precio_desc
    r_cuotas = client.get(
        "/api/productos",
        params={"cuotas": "3,12", "orden": "precio_desc"},
    )
    assert r_cuotas.status_code == 200
    assert [p["nombre"] for p in r_cuotas.json()] == ["Monitor Optix", "Cable HDMI"]

    # Multiselección OR de marcas incluyendo "Genérico" (marca IS NULL)
    r_marcas = client.get(
        "/api/productos",
        params={"marca": "Logitech,Genérico", "solo_cuotas": "true", "orden": "precio_asc"},
    )
    assert r_marcas.status_code == 200
    assert [p["nombre"] for p in r_marcas.json()] == ["Cable HDMI", "Mouse G Pro"]

    # Compatibilidad con categoria=general + solo_cuotas=true
    r_gen = client.get(
        "/api/productos",
        params={"categoria": "general", "solo_cuotas": "true"},
    )
    assert r_gen.status_code == 200
    assert [p["nombre"] for p in r_gen.json()] == ["Cable HDMI"]


def _excel_bytes(rows: list[dict]) -> bytes:
    df = pd.DataFrame(rows)
    buf = BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def test_importar_excel_clasico_sin_nuevas_columnas_usa_defaults(client, db_session):
    headers = {"X-Admin-Token": ADMIN_TOKEN}
    contenido = _excel_bytes(
        [
            {"nombre": "Teclado Clasico", "precio": 45000, "stock": 8, "categoria": "Periféricos"},
            {"nombre": "Cable Auxiliar", "precio": 5000, "stock": 12, "categoria": ""},
        ]
    )
    res = client.post(
        "/api/productos/importar",
        files={
            "archivo": (
                "clasico.xlsx",
                contenido,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["creados"] == 2
    assert body["errores"] == 0

    productos = {p["nombre"]: p for p in client.get("/api/productos").json()}
    assert productos["Teclado Clasico"]["marca"] is None
    assert productos["Teclado Clasico"]["envio_gratis"] is False
    assert productos["Teclado Clasico"]["cuotas_sin_interes"] == 0
    assert productos["Cable Auxiliar"]["categoria"] == "General"
    assert productos["Cable Auxiliar"]["marca"] is None
    assert productos["Cable Auxiliar"]["envio_gratis"] is False
    assert productos["Cable Auxiliar"]["cuotas_sin_interes"] == 0


def test_importar_excel_con_marca_envio_gratis_y_cuotas_variaciones_formato(client):
    headers = {"X-Admin-Token": ADMIN_TOKEN}
    contenido = _excel_bytes(
        [
            {
                "Nombre": "Monitor 27",
                "Precio": 450000,
                "Stock": 4,
                "Categoria": "Monitores",
                "  Marca  ": "  MSI ",
                "Envío Gratis": "sí",
                "Cuotas Sin Interés": 6,
            },
            {
                "Nombre": "Mouse Inalambrico",
                "Precio": 80000,
                "Stock": 10,
                "Categoria": "Periféricos",
                "  Marca  ": "Logitech",
                "Envío Gratis": "TRUE",
                "Cuotas Sin Interés": 12,
            },
            {
                "Nombre": "Pad Mouse",
                "Precio": 15000,
                "Stock": 20,
                "Categoria": "Periféricos",
                "  Marca  ": "",
                "Envío Gratis": "no",
                "Cuotas Sin Interés": "",
            },
            {
                "Nombre": "Webcam HD",
                "Precio": 60000,
                "Stock": 6,
                "Categoria": "Periféricos",
                "  Marca  ": "Genius",
                "Envío Gratis": 1,
                "Cuotas Sin Interés": 3,
            },
            {
                "Nombre": "Hub USB",
                "Precio": 22000,
                "Stock": 9,
                "Categoria": "General",
                "  Marca  ": None,
                "Envío Gratis": 0,
                "Cuotas Sin Interés": 0,
            },
        ]
    )
    res = client.post(
        "/api/productos/importar",
        files={
            "archivo": (
                "completo.xlsx",
                contenido,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["creados"] == 5
    assert body["errores"] == 0

    por_nombre = {p["nombre"]: p for p in client.get("/api/productos").json()}
    assert por_nombre["Monitor 27"]["marca"] == "MSI"
    assert por_nombre["Monitor 27"]["envio_gratis"] is True
    assert por_nombre["Monitor 27"]["cuotas_sin_interes"] == 6

    assert por_nombre["Mouse Inalambrico"]["marca"] == "Logitech"
    assert por_nombre["Mouse Inalambrico"]["envio_gratis"] is True
    assert por_nombre["Mouse Inalambrico"]["cuotas_sin_interes"] == 12

    assert por_nombre["Pad Mouse"]["marca"] is None
    assert por_nombre["Pad Mouse"]["envio_gratis"] is False
    assert por_nombre["Pad Mouse"]["cuotas_sin_interes"] == 0

    assert por_nombre["Webcam HD"]["marca"] == "Genius"
    assert por_nombre["Webcam HD"]["envio_gratis"] is True
    assert por_nombre["Webcam HD"]["cuotas_sin_interes"] == 3

    assert por_nombre["Hub USB"]["categoria_id"] is None
    assert por_nombre["Hub USB"]["marca"] is None
    assert por_nombre["Hub USB"]["envio_gratis"] is False
    assert por_nombre["Hub USB"]["cuotas_sin_interes"] == 0


def test_importar_excel_reporta_fila_con_cuotas_invalidas_sin_corromper_validas(client):
    headers = {"X-Admin-Token": ADMIN_TOKEN}
    contenido = _excel_bytes(
        [
            {
                "nombre": "Producto Valido",
                "precio": 90000,
                "stock": 5,
                "marca": "Sony",
                "envio_gratis": "si",
                "cuotas_sin_interes": 9,
            },
            {
                "nombre": "Producto Cuotas 5",
                "precio": 50000,
                "stock": 3,
                "marca": "Sony",
                "envio_gratis": "no",
                "cuotas_sin_interes": 5,
            },
            {
                "nombre": "Producto Cuotas Negativas",
                "precio": 30000,
                "stock": 2,
                "marca": "Sony",
                "envio_gratis": "false",
                "cuotas_sin_interes": -3,
            },
        ]
    )
    res = client.post(
        "/api/productos/importar",
        files={
            "archivo": (
                "con_errores.xlsx",
                contenido,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total_filas"] == 3
    assert body["creados"] == 1
    assert body["errores"] == 2
    assert len(body["detalle_errores"]) == 2
    assert body["detalle_errores"][0]["fila"] == 3
    assert "cuotas_sin_interes" in body["detalle_errores"][0]["error"]
    assert body["detalle_errores"][1]["fila"] == 4
    assert "cuotas_sin_interes" in body["detalle_errores"][1]["error"]

    # Solo se persistió la fila válida
    productos = client.get("/api/productos").json()
    assert len(productos) == 1
    assert productos[0]["nombre"] == "Producto Valido"
    assert productos[0]["cuotas_sin_interes"] == 9
    assert productos[0]["envio_gratis"] is True
    assert productos[0]["marca"] == "Sony"
