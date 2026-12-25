import asyncio
from decimal import Decimal
from io import BytesIO
import os
from pathlib import Path
import uuid
import zipfile

from fastapi import UploadFile
from PIL import Image
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import Settings, validar_secretos_produccion
from app.db.session import Base, get_db
from app.main import ItemOrden, Orden, Producto, ProductoImagen, app
from app.security.file_validation import (
    leer_y_validar_xlsx,
    resolver_ruta_borrado_imagen_local,
)

ADMIN_TOKEN = "secret-admin-test-token-tanda4"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}
VALID_ORIGIN = {"Origin": "http://localhost:3000"}


def _valid_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (6, 6), color=(15, 23, 42)).save(buf, format="PNG")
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
    monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "test-comprobante-secret-tanda4-ok")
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


class TestCsrfYSecretosProduccion:
    def test_cookie_mutable_exige_origin_o_referer_valido_y_rechaza_403(self, client):
        res_login = client.post("/api/admin/login", json={"token": ADMIN_TOKEN})
        assert res_login.status_code == 200

        # GET con cookie no requiere Origin
        assert client.get("/api/admin/me").status_code == 200

        # POST con cookie SIN Origin/Referer -> 403 CSRF
        res_no_origin = client.post("/api/categorias", json={"nombre": "CSRF Sin Origin"})
        assert res_no_origin.status_code == 403

        # POST con cookie y Origin malicioso -> 403 CSRF
        res_bad_origin = client.post(
            "/api/categorias",
            json={"nombre": "CSRF Evil"},
            headers={"Origin": "https://evil.example.com"},
        )
        assert res_bad_origin.status_code == 403

        # POST con cookie y Origin permitido -> 201
        res_ok_origin = client.post(
            "/api/categorias",
            json={"nombre": "Categoria Origin OK"},
            headers=VALID_ORIGIN,
        )
        assert res_ok_origin.status_code == 201

        # POST con cookie y Referer permitido (fallback) -> 201
        res_ok_referer = client.post(
            "/api/categorias",
            json={"nombre": "Categoria Referer OK"},
            headers={"Referer": "http://localhost:3000/admin"},
        )
        assert res_ok_referer.status_code == 201

    def test_fail_fast_secretos_en_produccion(self, monkeypatch):
        monkeypatch.delenv("ADMIN_TOKEN", raising=False)
        monkeypatch.delenv("COMPROBANTE_TOKEN_SECRET", raising=False)

        # En development no falla aunque falten
        cfg_dev = Settings(
            environment="development",
            database_url="postgresql://u:p@localhost:5433/db",
        )
        validar_secretos_produccion(cfg_dev)

        # En production sin secretos -> RuntimeError
        cfg_prod_bad = Settings(
            environment="production",
            database_url="postgresql://u:p@localhost:5433/db",
        )
        with pytest.raises(RuntimeError, match="ADMIN_TOKEN"):
            validar_secretos_produccion(cfg_prod_bad)

        # En production con secretos cortos (< 32 chars) -> RuntimeError
        monkeypatch.setenv("ADMIN_TOKEN", "corto123")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "corto456")
        with pytest.raises(RuntimeError, match="COMPROBANTE_TOKEN_SECRET"):
            validar_secretos_produccion(cfg_prod_bad)

        # En production con secretos fuertes (>= 32 chars) -> OK
        monkeypatch.setenv("ADMIN_TOKEN", "A" * 32)
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "B" * 32)
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "C" * 32)
        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-1234567890-prod-real-token")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        validar_secretos_produccion(cfg_prod_bad)


class TestStockUrlsImagenesEIdempotencia:
    def test_orden_create_rechaza_producto_id_duplicado_e_idempotency_corta(self, client, db_session):
        prod = Producto(nombre="Placa Madre", precio=Decimal("100000.00"), stock=100, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        # Producto duplicado -> 422
        r_dup = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": str(uuid.uuid4())},
            json={
                "items": [
                    {"producto_id": prod.id, "cantidad": 50},
                    {"producto_id": prod.id, "cantidad": 50},
                ],
                "tipo_envio": "retiro_local",
                "cliente_email": "buyer@example.com",
            },
        )
        assert r_dup.status_code == 422

        # Idempotency-Key corta (< 16 chars) -> 422
        r_short = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": "clave-corta"},
            json={
                "items": [{"producto_id": prod.id, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_email": "buyer@example.com",
            },
        )
        assert r_short.status_code == 422

        # Reutilizar Idempotency-Key existente con payload diferente -> 409 (no filtra comprobante_token)
        idem = str(uuid.uuid4())
        orden_previa = Orden(
            total=Decimal("100000.00"),
            tipo_envio="retiro_local",
            costo_envio=Decimal("0.00"),
            estado="pendiente",
            idempotency_key=idem,
            init_point="https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=1",
            items=[ItemOrden(producto_id=prod.id, cantidad=1, precio_unitario=Decimal("100000.00"))],
        )
        db_session.add(orden_previa)
        db_session.commit()

        r_mismatch = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": idem},
            json={
                "items": [{"producto_id": prod.id, "cantidad": 2}],
                "tipo_envio": "retiro_local",
                "cliente_email": "atacante@example.com",
            },
        )
        assert r_mismatch.status_code == 409
        assert "comprobante_token" not in r_mismatch.text

    @pytest.mark.parametrize(
        "enlace_control",
        [
            "/\t/evil.com",
            "/\n/evil.com",
            "/\r/evil.com",
            "https://ejemplo.com/\x00test",
        ],
    )
    def test_rechaza_caracteres_de_control_en_enlaces_banner(self, client, enlace_control):
        res = client.post(
            "/api/admin/banners",
            headers=ADMIN_HEADERS,
            data={
                "titulo": "Banner Control",
                "imagen_url": "https://cdn.seguro.com/banner.webp",
                "enlace_url": enlace_control,
            },
        )
        assert res.status_code == 400

    def test_actualizar_producto_no_borra_imagen_previa_si_falla_validacion_o_commit(
        self, client, db_session, tmp_path
    ):
        images_dir = tmp_path / "static" / "images"
        foto_vieja = images_dir / "foto_previa.png"
        foto_vieja.write_bytes(_valid_png_bytes())

        prod = Producto(nombre="Prod Fotos", precio=Decimal("50000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.flush()
        db_session.add(
            ProductoImagen(
                producto_id=prod.id,
                url="/static/images/foto_previa.png",
                orden=0,
            )
        )
        db_session.commit()
        db_session.refresh(prod)

        # Intentar quitar la imagen previa y agregar una URL externa http:// inválida -> 400
        res_fail = client.put(
            f"/api/admin/productos/{prod.id}",
            headers=ADMIN_HEADERS,
            data={
                "imagenes_existentes": "[]",
                "imagen_url": "http://inseguro.ejemplo.com/mala.jpg",
            },
        )
        assert res_fail.status_code == 400
        # La foto vieja debe permanecer intacta en disco
        assert foto_vieja.exists()

        # Ahora con imagen nueva válida -> 200, foto vieja se borra post-commit y queda solo la nueva
        res_ok = client.put(
            f"/api/admin/productos/{prod.id}",
            headers=ADMIN_HEADERS,
            data={"imagenes_existentes": "[]"},
            files={"images": ("nueva.png", BytesIO(_valid_png_bytes()), "image/png")},
        )
        assert res_ok.status_code == 200
        assert not foto_vieja.exists()
        nueva_url = res_ok.json()["imagenes"][0]["url"]
        assert (images_dir / os.path.basename(nueva_url)).exists()

    def test_symlinks_y_zip_bomb_real_rechazados(self, tmp_path):
        images_dir = tmp_path / "images"
        images_dir.mkdir()
        real_file = images_dir / "real.png"
        real_file.write_bytes(_valid_png_bytes())
        symlink_file = images_dir / "link.png"
        symlink_file.symlink_to(real_file)

        # Symlink dentro de images_dir debe rechazarse para borrado
        assert resolver_ruta_borrado_imagen_local("/static/images/link.png", str(images_dir)) is None
        assert resolver_ruta_borrado_imagen_local("/static/images/real.png", str(images_dir)) == real_file.resolve()

        # ZIP cuya descompresión real supera max_uncompressed_bytes -> 413
        zbuf = BytesIO()
        with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", "<Types/>")
            zf.writestr("xl/sheet1.xml", "A" * (200 * 1024))  # 200 KB descomprimidos, < 1 KB comprimidos
        zbuf.seek(0)
        upload = UploadFile(filename="bomb.xlsx", file=zbuf)

        with pytest.raises(main_module.HTTPException) as exc_info:
            asyncio.run(
                leer_y_validar_xlsx(
                    upload,
                    max_bytes=5 * 1024 * 1024,
                    max_uncompressed_bytes=50 * 1024,
                )
            )
        assert exc_info.value.status_code == 413
