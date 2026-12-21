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


def test_importar_excel_con_imagen_url_y_alias_devuelve_url_intacta(client):
    url_1 = "https://cdn.ejemplo.com/productos/rtx-4070.webp"
    url_2 = "https://images.ejemplo.com/gallery/teclado.jpg?w=800&q=85"
    url_3 = "https://cdn.ejemplo.com/extra/vista-2.png"

    df = pd.DataFrame(
        [
            {
                "nombre": "Placa RTX 4070",
                "precio": 950000,
                "stock": 3,
                "imagen_url": url_1,
            },
            {
                "nombre": "Teclado RGB",
                "precio": 85000,
                "stock": 7,
                "imagen_url": f"{url_2} | {url_3}",
            },
            {
                "nombre": "Cable Sin Foto",
                "precio": 4500,
                "stock": 12,
                "imagen_url": "",
            },
            {
                "nombre": "Producto URL Invalida",
                "precio": 10000,
                "stock": 1,
                "imagen_url": "ftp://servidor-invalido/foto.jpg",
            },
        ]
    )

    res = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "productos_con_imagenes.xlsx",
                _excel_bytes(df),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["creados"] == 3
    assert body["errores"] == 1
    assert body["detalle_errores"][0]["nombre"] == "Producto URL Invalida"

    listado = client.get("/api/productos").json()
    por_nombre = {p["nombre"]: p for p in listado}

    rtx = por_nombre["Placa RTX 4070"]
    assert rtx["imagen_url"] == url_1
    assert len(rtx["imagenes"]) == 1
    assert rtx["imagenes"][0]["url"] == url_1

    teclado = por_nombre["Teclado RGB"]
    assert teclado["imagen_url"] == url_2
    assert [img["url"] for img in teclado["imagenes"]] == [url_2, url_3]

    cable = por_nombre["Cable Sin Foto"]
    assert cable["imagen_url"] is None
    assert cable["imagenes"] == []

    # Verificar alias "Foto" con mayúsculas/espacios
    df_alias = pd.DataFrame(
        [{"nombre": "Monitor Alias", "precio": 300000, "stock": 4, "  Foto ": url_1}]
    )
    res_alias = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "alias_foto.xlsx",
                _excel_bytes(df_alias),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res_alias.status_code == 200
    assert res_alias.json()["creados"] == 1
    monitor = next(p for p in client.get("/api/productos").json() if p["nombre"] == "Monitor Alias")
    assert monitor["imagen_url"] == url_1
    assert monitor["imagenes"][0]["url"] == url_1


def test_admin_crear_y_editar_producto_con_imagen_url_externa(client):
    url_v1 = "https://cdn.ejemplo.com/mouse-v1.jpg"
    url_v2 = "https://cdn.ejemplo.com/mouse-v2.png"

    creado = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "Mouse Pro",
            "precio": 45000,
            "stock": 5,
            "imagen_url": url_v1,
        },
    )
    assert creado.status_code == 201, creado.text
    prod = creado.json()
    assert prod["imagen_url"] == url_v1
    assert [img["url"] for img in prod["imagenes"]] == [url_v1]

    # Editar quitando v1 y agregando v2 externa (sin intentar os.remove sobre URL externa)
    editado = client.put(
        f"/api/admin/productos/{prod['id']}",
        headers=ADMIN_HEADERS,
        data={
            "imagenes_existentes": "[]",
            "imagen_url": url_v2,
        },
    )
    assert editado.status_code == 200, editado.text
    prod_edit = editado.json()
    assert prod_edit["imagen_url"] == url_v2
    assert [img["url"] for img in prod_edit["imagenes"]] == [url_v2]


def test_reimportar_excel_agrega_imagen_a_producto_existente_sin_duplicar(client):
    # 1) Producto ya existente con 0 imágenes (como tras importar antes del fix)
    creado = client.post(
        "/api/productos",
        headers=ADMIN_HEADERS,
        data={
            "nombre": "Procesador AMD Ryzen 5 5600X",
            "precio": "250000",
            "stock": "5",
            "marca": "AMD",
        },
    )
    assert creado.status_code == 201
    prod_id = creado.json()["id"]
    assert creado.json()["imagenes"] == []

    # 2) Re-importar Excel con imagen_url para el mismo producto
    url_ryzen = "https://cdn.ejemplo.com/ryzen-5-5600x.webp"
    df = pd.DataFrame(
        [
            {
                "nombre": "Procesador AMD Ryzen 5 5600X",
                "precio": 255000,
                "stock": 8,
                "marca": "AMD",
                "imagen_url": url_ryzen,
            }
        ]
    )
    res_reimp = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "electrostore_productos_prueba_v3.xlsx",
                _excel_bytes(df),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res_reimp.status_code == 200, res_reimp.text
    assert res_reimp.json()["creados"] == 0
    assert res_reimp.json()["actualizados"] == 1
    assert res_reimp.json()["errores"] == 0

    # Verificar que GET /api/productos y GET /api/productos/{id} devuelven la URL en galería imagenes (sin duplicar producto)
    listado = client.get("/api/productos").json()
    assert len(listado) == 1
    assert listado[0]["id"] == prod_id
    assert len(listado[0]["imagenes"]) == 1
    assert listado[0]["imagenes"][0]["url"] == url_ryzen
    assert listado[0]["imagen_url"] == url_ryzen

    detalle = client.get(f"/api/productos/{prod_id}").json()
    assert len(detalle["imagenes"]) == 1
    assert detalle["imagenes"][0]["url"] == url_ryzen

    # 3) Re-importar nuevamente el mismo Excel NO duplica la imagen en galería
    res_dup = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "electrostore_productos_prueba_v3.xlsx",
                _excel_bytes(df),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res_dup.status_code == 200
    detalle_dup = client.get(f"/api/productos/{prod_id}").json()
    assert len(detalle_dup["imagenes"]) == 1
    assert detalle_dup["imagenes"][0]["url"] == url_ryzen


def test_importar_excel_multiples_urls_pipe_con_comas_y_columnas_2_a_4_y_hacer_principal(client):
    # 4 URLs separadas por | incluyendo comas en query/transformaciones de CDN (NO debe hacer split por coma)
    urls_pipe = [
        "https://res.cloudinary.com/demo/image/upload/w_800,q_auto/gpu-1.webp",
        "https://res.cloudinary.com/demo/image/upload/w_800,q_auto/gpu-2.webp",
        "https://res.cloudinary.com/demo/image/upload/w_800,q_auto/gpu-3.webp",
        "https://res.cloudinary.com/demo/image/upload/w_800,q_auto/gpu-4.webp",
    ]
    # 4 URLs distribuidas en imagen_url + imagen_url_2..4
    urls_cols = [
        "https://cdn.ejemplo.com/nb-frente.jpg",
        "https://cdn.ejemplo.com/nb-perfil.jpg",
        "https://cdn.ejemplo.com/nb-teclado.jpg",
        "https://cdn.ejemplo.com/nb-puertos.jpg",
    ]

    df = pd.DataFrame(
        [
            {
                "nombre": "GPU Multigaleria Pipe",
                "precio": 750000,
                "stock": 4,
                "imagen_url": " | ".join(urls_pipe),
                "imagen_url_2": "",
                "imagen_url_3": "",
                "imagen_url_4": "",
            },
            {
                "nombre": "Notebook Multigaleria Columnas",
                "precio": 1100000,
                "stock": 3,
                "imagen_url": urls_cols[0],
                "imagen_url_2": urls_cols[1],
                "imagen_url_3": urls_cols[2],
                "imagen_url_4": urls_cols[3],
            },
        ]
    )

    res = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "multi_imagenes.xlsx",
                _excel_bytes(df),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["creados"] == 2
    assert res.json()["errores"] == 0

    por_nombre = {p["nombre"]: p for p in client.get("/api/productos").json()}

    gpu = por_nombre["GPU Multigaleria Pipe"]
    assert gpu["imagen_url"] == urls_pipe[0]
    assert [img["url"] for img in gpu["imagenes"]] == urls_pipe
    assert [img["orden"] for img in gpu["imagenes"]] == [0, 1, 2, 3]

    nb = por_nombre["Notebook Multigaleria Columnas"]
    assert nb["imagen_url"] == urls_cols[0]
    assert [img["url"] for img in nb["imagenes"]] == urls_cols
    assert [img["orden"] for img in nb["imagenes"]] == [0, 1, 2, 3]

    # Re-importar con 4 URLs repetidas + 3 nuevas -> no duplica y respeta tope máximo de 6 imágenes
    df_reimp = pd.DataFrame(
        [
            {
                "nombre": "Notebook Multigaleria Columnas",
                "precio": 1150000,
                "stock": 5,
                "imagen_url": " | ".join(
                    urls_cols
                    + [
                        "https://cdn.ejemplo.com/nb-5.jpg",
                        "https://cdn.ejemplo.com/nb-6.jpg",
                        "https://cdn.ejemplo.com/nb-7-excede.jpg",
                    ]
                ),
            }
        ]
    )
    res_re = client.post(
        "/api/productos/importar",
        headers=ADMIN_HEADERS,
        files={
            "archivo": (
                "multi_reimp.xlsx",
                _excel_bytes(df_reimp),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res_re.status_code == 200
    assert res_re.json()["actualizados"] == 1

    nb_act = client.get(f"/api/productos/{nb['id']}").json()
    assert len(nb_act["imagenes"]) == 6
    assert [img["url"] for img in nb_act["imagenes"]] == urls_cols + [
        "https://cdn.ejemplo.com/nb-5.jpg",
        "https://cdn.ejemplo.com/nb-6.jpg",
    ]

    # Marcar la tercera imagen como Principal (moverla al índice 0 vía imagenes_existentes)
    ids_reordenados = [
        nb_act["imagenes"][2]["id"],
        nb_act["imagenes"][0]["id"],
        nb_act["imagenes"][1]["id"],
    ]
    res_princ = client.put(
        f"/api/admin/productos/{nb['id']}",
        headers=ADMIN_HEADERS,
        data={"imagenes_existentes": str(ids_reordenados)},
    )
    assert res_princ.status_code == 200, res_princ.text
    nb_princ = res_princ.json()
    assert nb_princ["imagen_url"] == urls_cols[2]
    assert [img["url"] for img in nb_princ["imagenes"]] == [
        urls_cols[2],
        urls_cols[0],
        urls_cols[1],
    ]
