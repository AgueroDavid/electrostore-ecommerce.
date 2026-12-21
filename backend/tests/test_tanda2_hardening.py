from decimal import Decimal
from io import BytesIO
import uuid
import zipfile

import pandas as pd
from PIL import Image
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import get_settings
from app.db.session import Base, get_db
from app.main import Producto, ProductoImagen, _eliminar_imagenes_producto, app

ADMIN_TOKEN = "secret-admin-test-token"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}


def _valid_image_bytes(fmt: str = "PNG") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color=(37, 99, 235)).save(buf, format=fmt)
    return buf.getvalue()


def _make_xlsx_bytes(rows: list[dict]) -> bytes:
    buf = BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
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
    static_dir = tmp_path / "static"
    images_dir = static_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main_module, "STATIC_DIR", str(static_dir))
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


class TestPathTraversalYArchivos:
    @pytest.mark.parametrize(
        "url_maliciosa",
        [
            "/static/../../secret.txt",
            "/static/images/../../secret.txt",
            "/static/%2e%2e/secret.txt",
            "/static/images/..\\..\\secret.txt",
            "/static//etc/passwd",
        ],
    )
    def test_rechaza_path_traversal_en_producto_y_banner(self, client, url_maliciosa):
        res_prod = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={
                "nombre": "Producto Traversal",
                "precio": "10000",
                "stock": "5",
                "imagen_url": url_maliciosa,
            },
        )
        assert res_prod.status_code == 400

        res_banner = client.post(
            "/api/admin/banners",
            headers=ADMIN_HEADERS,
            data={
                "titulo": "Banner Traversal",
                "imagen_url": url_maliciosa,
            },
        )
        assert res_banner.status_code == 400

    def test_borrado_de_imagen_no_elimina_archivos_fuera_de_images_dir(self, client, db_session, tmp_path):
        archivo_sensible = tmp_path / "sensible.txt"
        archivo_sensible.write_text("NO BORRAR", encoding="utf-8")

        prod = Producto(nombre="Prod Con Ruta Mala", precio=Decimal("1000.00"), stock=3, activo=True)
        db_session.add(prod)
        db_session.flush()
        db_session.add(
            ProductoImagen(
                producto_id=prod.id,
                url="/static/../../sensible.txt",
                orden=0,
            )
        )
        db_session.commit()
        db_session.refresh(prod)

        # Ni actualizar_producto (quitando la imagen) ni _eliminar_imagenes_producto deben tocar sensible.txt
        res = client.put(
            f"/api/admin/productos/{prod.id}",
            headers=ADMIN_HEADERS,
            data={"imagenes_existentes": "[]"},
        )
        assert res.status_code == 200
        assert archivo_sensible.exists()

        # Verificar también la función auxiliar directa
        db_session.expire_all()
        prod_bd = db_session.get(Producto, prod.id)
        db_session.add(
            ProductoImagen(
                producto_id=prod_bd.id,
                url="/static/images/../../sensible.txt",
                orden=0,
            )
        )
        db_session.commit()
        db_session.refresh(prod_bd)
        _eliminar_imagenes_producto(prod_bd, db_session)
        db_session.commit()
        assert archivo_sensible.exists()

    def test_subida_imagen_producto_valida_magic_bytes_pillow_y_tamano(self, client, tmp_path):
        # 1) Imagen válida -> 201
        res_ok = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Mouse Óptico", "precio": "25000", "stock": "4"},
            files={"images": ("foto.png", BytesIO(_valid_image_bytes("PNG")), "image/png")},
        )
        assert res_ok.status_code == 201, res_ok.text
        body = res_ok.json()
        assert len(body["imagenes"]) == 1
        assert body["imagenes"][0]["url"].startswith("/static/images/")

        # 2) Archivo HTML disfrazado de .jpg -> 400
        res_fake = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Fake JPG", "precio": "1000", "stock": "1"},
            files={"images": ("evil.jpg", BytesIO(b"<html><script>alert(1)</script></html>"), "image/jpeg")},
        )
        assert res_fake.status_code == 400

        # 3) Cabecera PNG falsa pero contenido corrupto -> 400 (Pillow verify falla)
        res_corrupt = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Corrupt PNG", "precio": "1000", "stock": "1"},
            files={"images": ("bad.png", BytesIO(b"\x89PNG\r\n\x1a\nnot-a-real-png"), "image/png")},
        )
        assert res_corrupt.status_code == 400

        # 4) Archivo mayor a max_upload_mb -> 400
        max_bytes = get_settings().max_upload_mb * 1024 * 1024
        oversized = _valid_image_bytes("JPEG") + (b"\x00" * (max_bytes + 1024))
        res_big = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Imagen Gigante", "precio": "1000", "stock": "1"},
            files={"images": ("big.jpg", BytesIO(oversized), "image/jpeg")},
        )
        assert res_big.status_code == 400

    def test_importar_excel_valida_magic_bytes_tamano_y_tope_de_filas(self, client, monkeypatch):
        # 1) Archivo falso con extensión .xlsx sin magic bytes ZIP -> 400
        res_fake = client.post(
            "/api/productos/importar",
            headers=ADMIN_HEADERS,
            files={
                "archivo": (
                    "falso.xlsx",
                    BytesIO(b"esto no es un archivo zip"),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert res_fake.status_code == 400

        # 2) ZIP válido pero sin estructura OOXML ([Content_Types].xml) -> 400
        zip_buf = BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("hola.txt", "sin content types")
        res_non_ooxml = client.post(
            "/api/productos/importar",
            headers=ADMIN_HEADERS,
            files={
                "archivo": (
                    "no_ooxml.xlsx",
                    BytesIO(zip_buf.getvalue()),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert res_non_ooxml.status_code == 400

        # 3) Tamaño mayor a max_upload_mb -> 413
        max_bytes = get_settings().max_upload_mb * 1024 * 1024
        res_big = client.post(
            "/api/productos/importar",
            headers=ADMIN_HEADERS,
            files={
                "archivo": (
                    "pesado.xlsx",
                    BytesIO(b"PK\x03\x04" + b"0" * (max_bytes + 1024)),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert res_big.status_code == 413

        # 4) Excede max_excel_rows -> 400
        original_settings = get_settings()
        monkeypatch.setattr(
            main_module,
            "get_settings",
            lambda: original_settings.model_copy(update={"max_excel_rows": 2}),
        )
        xlsx_3_rows = _make_xlsx_bytes(
            [
                {"nombre": "P1", "precio": 100},
                {"nombre": "P2", "precio": 200},
                {"nombre": "P3", "precio": 300},
            ]
        )
        res_rows = client.post(
            "/api/productos/importar",
            headers=ADMIN_HEADERS,
            files={
                "archivo": (
                    "muchas_filas.xlsx",
                    BytesIO(xlsx_3_rows),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert res_rows.status_code == 400
        assert "máximo permitido de 2 filas" in res_rows.json()["detail"]


class TestOrdenCreateRateLimitYHeaders:
    def test_orden_create_valida_topes_tipo_envio_y_email(self, client):
        headers = {"Idempotency-Key": str(uuid.uuid4())}

        # cantidad > 50 -> 422
        r_qty = client.post(
            "/api/ordenes",
            headers=headers,
            json={
                "items": [{"producto_id": 1, "cantidad": 51}],
                "tipo_envio": "retiro_local",
                "cliente_email": "ok@ejemplo.com",
            },
        )
        assert r_qty.status_code == 422

        # len(items) > max_order_items -> 422
        demasiados_items = [
            {"producto_id": i + 1, "cantidad": 1}
            for i in range(main_module.MAX_ORDER_ITEMS_LIMIT + 1)
        ]
        r_items = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": str(uuid.uuid4())},
            json={
                "items": demasiados_items,
                "tipo_envio": "retiro_local",
                "cliente_email": "ok@ejemplo.com",
            },
        )
        assert r_items.status_code == 422

        # tipo_envio inválido -> 422
        r_tipo = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": str(uuid.uuid4())},
            json={
                "items": [{"producto_id": 1, "cantidad": 1}],
                "tipo_envio": "drone_espacial",
                "cliente_email": "ok@ejemplo.com",
            },
        )
        assert r_tipo.status_code == 422

        # cliente_email inválido -> 422
        r_email = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": str(uuid.uuid4())},
            json={
                "items": [{"producto_id": 1, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_email": "no-es-un-email",
            },
        )
        assert r_email.status_code == 422

    def test_paginacion_productos_y_cabeceras_seguridad_backend(self, client, db_session):
        for i in range(5):
            db_session.add(
                Producto(
                    nombre=f"Prod {i}",
                    precio=Decimal("1000.00") * (i + 1),
                    stock=10,
                    activo=True,
                )
            )
        db_session.commit()

        res = client.get("/api/productos?limit=2&offset=1&orden=precio_asc")
        assert res.status_code == 200
        data = res.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert [p["nombre"] for p in data] == ["Prod 1", "Prod 2"]

        # Cabeceras de seguridad FastAPI
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert res.headers.get("x-frame-options") == "DENY"
        assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    def test_rate_limit_cotizar_envio_retorna_429_al_exceder_20_por_minuto(self, client, monkeypatch):
        monkeypatch.setenv("ANDREANI_CONTRATO", "TEST")
        statuses = [
            client.get("/api/envios/cotizar?cp_destino=4000&peso=1000&valor=10000").status_code
            for _ in range(21)
        ]
        assert statuses[:20] == [200] * 20
        assert statuses[20] == 429
