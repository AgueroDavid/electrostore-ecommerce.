import os
from io import BytesIO

from PIL import Image
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.db.session import Base, get_db
from app.main import Banner, app

ADMIN_TOKEN = "secret-admin-test-token"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}


def _valid_image_bytes(fmt: str) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), color=(15, 23, 42)).save(buf, format=fmt)
    return buf.getvalue()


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
def client(db_session_factory, monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    # Aislar el directorio de imágenes estáticas para no ensuciar el disco del proyecto
    images_dir = tmp_path / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main_module, "IMAGES_DIR", str(images_dir))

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


def test_crear_banners_con_imagen_y_url_orden_correlativo_sin_duplicados(client, tmp_path):
    # 1) Alta con archivo de imagen válido (.png)
    res1 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={
            "titulo": "Promo 12 Cuotas Sin Interés",
            "enlace_url": "/?solo_cuotas=true",
            "activo": "true",
        },
        files={"imagen": ("hero.png", BytesIO(_valid_image_bytes("PNG")), "image/png")},
    )
    assert res1.status_code == 201, res1.text
    b1 = res1.json()
    assert b1["titulo"] == "Promo 12 Cuotas Sin Interés"
    assert b1["orden"] == 0
    assert b1["activo"] is True
    assert b1["enlace_url"] == "/?solo_cuotas=true"
    assert b1["imagen_url"].startswith("/static/images/banner_")
    assert b1["imagen_url"].endswith(".png")

    archivo_fisico = tmp_path / "images" / os.path.basename(b1["imagen_url"])
    assert archivo_fisico.exists()

    # 2) Alta con imagen_url externa
    res2 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={
            "titulo": "Semana Componentes",
            "imagen_url": "https://cdn.electrostore.test/banner-componentes.webp",
            "enlace_url": "/?categoria=Componentes",
            "activo": "true",
        },
    )
    assert res2.status_code == 201, res2.text
    b2 = res2.json()
    assert b2["orden"] == 1
    assert b2["imagen_url"] == "https://cdn.electrostore.test/banner-componentes.webp"

    # Verificar que no existen órdenes duplicados
    lista_admin = client.get("/api/admin/banners", headers=ADMIN_HEADERS).json()
    assert [b["orden"] for b in lista_admin] == [0, 1]


def test_validacion_formato_tamano_y_auth_banners(client):
    # Sin token de admin -> rechazado
    res_unauth = client.get("/api/admin/banners")
    assert res_unauth.status_code in {401, 403}

    # Extensión inválida (.gif no permitida en banners)
    res_ext = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Banner GIF"},
        files={"imagen": ("anim.gif", BytesIO(b"GIF89a"), "image/gif")},
    )
    assert res_ext.status_code == 400

    # Tamaño mayor a 5 MB -> rechazado
    res_big = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Banner Pesado"},
        files={"imagen": ("grande.jpg", BytesIO(b"x" * (5 * 1024 * 1024 + 10)), "image/jpeg")},
    )
    assert res_big.status_code == 400

    # Sin imagen ni imagen_url -> rechazado
    res_missing = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Sin imagen"},
    )
    assert res_missing.status_code == 400


def test_get_banners_publico_filtra_inactivos_y_respeta_orden(client):
    r1 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Activo 1", "imagen_url": "https://cdn.test/1.jpg", "activo": "true"},
    )
    r2 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Inactivo", "imagen_url": "https://cdn.test/2.jpg", "activo": "false"},
    )
    r3 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Activo 2", "imagen_url": "https://cdn.test/3.jpg", "activo": "true"},
    )
    assert r1.status_code == r2.status_code == r3.status_code == 201

    publicos = client.get("/api/banners")
    assert publicos.status_code == 200
    assert [b["titulo"] for b in publicos.json()] == ["Activo 1", "Activo 2"]

    todos = client.get("/api/admin/banners", headers=ADMIN_HEADERS)
    assert todos.status_code == 200
    assert [b["titulo"] for b in todos.json()] == ["Activo 1", "Inactivo", "Activo 2"]


def test_editar_toggle_activo_y_reemplazar_imagen_banner(client, tmp_path):
    creado = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Original", "enlace_url": "/?envio_gratis=true", "activo": "true"},
        files={"imagen": ("v1.jpg", BytesIO(_valid_image_bytes("JPEG")), "image/jpeg")},
    ).json()
    archivo_v1 = tmp_path / "images" / os.path.basename(creado["imagen_url"])
    assert archivo_v1.exists()

    # Toggle rápido de activo -> false sin tocar título ni enlace
    res_toggle = client.put(
        f"/api/admin/banners/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"activo": "false"},
    )
    assert res_toggle.status_code == 200
    assert res_toggle.json()["activo"] is False
    assert res_toggle.json()["titulo"] == "Original"
    assert res_toggle.json()["enlace_url"] == "/?envio_gratis=true"
    assert client.get("/api/banners").json() == []

    # Edición completa con reemplazo de imagen y limpieza de enlace
    res_edit = client.put(
        f"/api/admin/banners/{creado['id']}",
        headers=ADMIN_HEADERS,
        data={"titulo": "Actualizado", "enlace_url": "", "activo": "true"},
        files={"imagen": ("v2.webp", BytesIO(_valid_image_bytes("WEBP")), "image/webp")},
    )
    assert res_edit.status_code == 200
    actualizado = res_edit.json()
    assert actualizado["titulo"] == "Actualizado"
    assert actualizado["enlace_url"] is None
    assert actualizado["activo"] is True
    assert actualizado["imagen_url"].endswith(".webp")
    assert not archivo_v1.exists()  # archivo local anterior fue eliminado
    assert (tmp_path / "images" / os.path.basename(actualizado["imagen_url"])).exists()


def test_reordenar_y_eliminar_banner_limpia_archivo_local(client, tmp_path):
    b1 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Primero", "activo": "true"},
        files={"imagen": ("b1.png", BytesIO(_valid_image_bytes("PNG")), "image/png")},
    ).json()
    b2 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Segundo", "imagen_url": "https://cdn.test/b2.jpg", "activo": "true"},
    ).json()
    b3 = client.post(
        "/api/admin/banners",
        headers=ADMIN_HEADERS,
        data={"titulo": "Tercero", "imagen_url": "https://cdn.test/b3.jpg", "activo": "true"},
    ).json()

    # Reordenar: b3 -> 0, b1 -> 1, b2 -> 2
    res_reorden = client.put(
        "/api/admin/banners/reordenar",
        headers=ADMIN_HEADERS,
        json=[
            {"id": b3["id"], "orden": 0},
            {"id": b1["id"], "orden": 1},
            {"id": b2["id"], "orden": 2},
        ],
    )
    assert res_reorden.status_code == 200
    assert [b["titulo"] for b in res_reorden.json()] == ["Tercero", "Primero", "Segundo"]
    assert [b["orden"] for b in res_reorden.json()] == [0, 1, 2]

    # Eliminar b1 y verificar que se borra el archivo físico y se renormaliza orden
    archivo_b1 = tmp_path / "images" / os.path.basename(b1["imagen_url"])
    assert archivo_b1.exists()

    res_del = client.delete(f"/api/admin/banners/{b1['id']}", headers=ADMIN_HEADERS)
    assert res_del.status_code == 204
    assert not archivo_b1.exists()

    restantes = client.get("/api/admin/banners", headers=ADMIN_HEADERS).json()
    assert [b["titulo"] for b in restantes] == ["Tercero", "Segundo"]
    assert [b["orden"] for b in restantes] == [0, 1]
