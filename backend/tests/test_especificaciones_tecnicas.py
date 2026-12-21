import json
from io import BytesIO

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base, get_db
from app.main import app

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


def _excel_bytes(df: pd.DataFrame) -> BytesIO:
    buf = BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)
    return buf


def test_alta_edicion_y_consulta_especificaciones_tecnicas_agrupadas(client):
    specs_iniciales = [
        {
            "grupo": "  Procesador  ",
            "items": [
                {"clave": " Modelo ", "valor": " Ryzen 7 7800X3D "},
                {"clave": "Núcleos", "valor": "8"},
                # Fila completamente vacía que debe descartarse limpiamente
                {"clave": "   ", "valor": ""},
            ],
        },
        {
            "grupo": "Conectividad",
            "items": [
                {"clave": "Socket", "valor": "AM5"},
            ],
        },
        # Grupo completamente vacío descartado automáticamente
        {"grupo": "  ", "items": [{"clave": "", "valor": ""}]},
    ]

    res_create = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "CPU Ryzen 7 7800X3D",
            "precio": "520000",
            "stock": "6",
            "marca": "AMD",
            "especificaciones_tecnicas": json.dumps(specs_iniciales),
        },
    )
    assert res_create.status_code == 201, res_create.text
    creado = res_create.json()
    assert creado["especificaciones_tecnicas"] == [
        {
            "grupo": "Procesador",
            "items": [
                {"clave": "Modelo", "valor": "Ryzen 7 7800X3D"},
                {"clave": "Núcleos", "valor": "8"},
            ],
        },
        {
            "grupo": "Conectividad",
            "items": [{"clave": "Socket", "valor": "AM5"}],
        },
    ]

    # GET /api/productos/{id} devuelve exactamente los grupos sanitizados
    detalle = client.get(f"/api/productos/{creado['id']}").json()
    assert detalle["especificaciones_tecnicas"] == creado["especificaciones_tecnicas"]

    # Edición omitiendo especificaciones_tecnicas conserva las actuales
    res_put_sin = client.put(
        f"/api/admin/productos/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"precio": "530000"},
    )
    assert res_put_sin.status_code == 200
    assert res_put_sin.json()["especificaciones_tecnicas"] == creado["especificaciones_tecnicas"]

    # Edición reemplazando especificaciones_tecnicas
    specs_nuevas = [
        {"grupo": "Memoria", "items": [{"clave": "Caché L3", "valor": "96 MB"}]}
    ]
    res_put = client.put(
        f"/api/admin/productos/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"especificaciones_tecnicas": json.dumps(specs_nuevas)},
    )
    assert res_put.status_code == 200
    assert res_put.json()["especificaciones_tecnicas"] == specs_nuevas


@pytest.mark.parametrize(
    "payload_invalido",
    [
        "{no-es-json",
        json.dumps({"grupo": "NoEsLista"}),
        json.dumps([{"grupo": "", "items": [{"clave": "RAM", "valor": "16 GB"}]}]),
        json.dumps([{"grupo": "Memoria", "items": []}]),
        json.dumps([{"grupo": "Memoria", "items": [{"clave": "RAM", "valor": "   "}]}]),
        json.dumps([{"grupo": "Memoria", "items": [{"clave": "", "valor": "16 GB"}]}]),
    ],
)
def test_rechaza_especificaciones_tecnicas_invalidas_con_422(client, payload_invalido):
    res = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "Producto Specs Malas",
            "precio": "10000",
            "stock": "2",
            "especificaciones_tecnicas": payload_invalido,
        },
    )
    assert res.status_code == 422


def test_revertir_especificaciones_tecnicas_via_co11(client):
    specs_v1 = [
        {"grupo": "Pantalla", "items": [{"clave": "Tamaño", "valor": "15.6 pulgadas"}]},
        {"grupo": "Memoria", "items": [{"clave": "RAM", "valor": "16 GB DDR5"}]},
    ]
    creado = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "Notebook Gamer",
            "precio": "1200000",
            "stock": "4",
            "especificaciones_tecnicas": json.dumps(specs_v1),
        },
    ).json()

    # Editar limpiando a lista vacía
    editado = client.put(
        f"/api/admin/productos/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"especificaciones_tecnicas": "[]"},
    )
    assert editado.status_code == 200
    assert editado.json()["especificaciones_tecnicas"] == []

    # Revertir vía CO-11 restaura specs_v1
    rev = client.post(
        f"/api/admin/productos/{creado['id']}/revertir",
        headers=ADMIN_HEADERS,
        json={"especificaciones_tecnicas": specs_v1},
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["producto"]["especificaciones_tecnicas"] == specs_v1


def test_importar_excel_con_especificaciones_json_texto_y_default(client):
    specs_json = json.dumps(
        [{"grupo": "Audio", "items": [{"clave": "Drivers", "valor": "50 mm"}]}]
    )
    df = pd.DataFrame(
        [
            {
                "nombre": "Auriculares JSON",
                "precio": 80000,
                "stock": 5,
                "Especificaciones Técnicas": specs_json,
            },
            {
                "nombre": "Teclado Texto",
                "precio": 65000,
                "stock": 8,
                "Especificaciones Técnicas": "Switches: Tipo=Red | Vida útil=50M; Conectividad: Interfaz=USB-C",
            },
            {
                "nombre": "Mouse Sin Specs",
                "precio": 25000,
                "stock": 10,
                "Especificaciones Técnicas": "",
            },
            {
                "nombre": "Fila Specs Rota",
                "precio": 10000,
                "stock": 1,
                "Especificaciones Técnicas": "GrupoSinDosPuntos",
            },
        ]
    )

    res = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "specs.xlsx",
                _excel_bytes(df),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["creados"] == 3
    assert body["errores"] == 1
    assert body["detalle_errores"][0]["nombre"] == "Fila Specs Rota"

    prods = {p["nombre"]: p for p in client.get("/api/productos").json()}
    assert prods["Auriculares JSON"]["especificaciones_tecnicas"] == [
        {"grupo": "Audio", "items": [{"clave": "Drivers", "valor": "50 mm"}]}
    ]
    assert prods["Teclado Texto"]["especificaciones_tecnicas"] == [
        {
            "grupo": "Switches",
            "items": [
                {"clave": "Tipo", "valor": "Red"},
                {"clave": "Vida útil", "valor": "50M"},
            ],
        },
        {
            "grupo": "Conectividad",
            "items": [{"clave": "Interfaz", "valor": "USB-C"}],
        },
    ]
    assert prods["Mouse Sin Specs"]["especificaciones_tecnicas"] == []
