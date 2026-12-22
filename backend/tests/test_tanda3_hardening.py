import asyncio
from decimal import Decimal
from io import BytesIO
import json
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import Settings
from app.db.session import Base, get_db
from app.main import (
    Producto,
    app,
    enviar_alerta_stock_agotado,
    enviar_alerta_stock_bajo,
    enviar_alerta_venta,
    enviar_comprobante_email,
)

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
    monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "test-comprobante-secret-t3")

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


class TestValidacionJsonbPrecioYUrls:
    def test_especificaciones_tecnicas_limites_grupos_items_y_bytes(self, client):
        # 1) Más de 20 grupos -> 422
        grupos_21 = [
            {"grupo": f"Grupo {i}", "items": [{"clave": "K", "valor": "V"}]}
            for i in range(21)
        ]
        r_grupos = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={
                "nombre": "Prod Muchos Grupos",
                "precio": "1000",
                "stock": "1",
                "especificaciones_tecnicas": json.dumps(grupos_21),
            },
        )
        assert r_grupos.status_code == 422

        # 2) Más de 30 ítems en un grupo -> 422
        grupo_31_items = [
            {
                "grupo": "General",
                "items": [{"clave": f"C{i}", "valor": f"V{i}"} for i in range(31)],
            }
        ]
        r_items = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={
                "nombre": "Prod Muchos Items",
                "precio": "1000",
                "stock": "1",
                "especificaciones_tecnicas": json.dumps(grupo_31_items),
            },
        )
        assert r_items.status_code == 422

        # 3) Payload serializado > 32 KB -> 422
        payload_gigante = [
            {
                "grupo": f"G{g}",
                "items": [{"clave": f"Clave_{i}", "valor": "X" * 280} for i in range(20)],
            }
            for g in range(10)
        ]
        raw_gigante = json.dumps(payload_gigante)
        assert len(raw_gigante.encode("utf-8")) > 32 * 1024
        r_bytes = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={
                "nombre": "Prod JSONB Gigante",
                "precio": "1000",
                "stock": "1",
                "especificaciones_tecnicas": raw_gigante,
            },
        )
        assert r_bytes.status_code == 422

    def test_rechaza_precio_y_stock_negativos_en_alta_y_edicion(self, client, db_session):
        r_neg_precio = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Negativo", "precio": "-100", "stock": "5"},
        )
        assert r_neg_precio.status_code == 422

        r_neg_stock = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={"nombre": "Negativo Stock", "precio": "100", "stock": "-1"},
        )
        assert r_neg_stock.status_code == 422

        prod = Producto(nombre="Válido", precio=Decimal("1000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        r_edit_precio = client.put(
            f"/api/admin/productos/{prod.id}",
            headers=ADMIN_HEADERS,
            data={"precio": "-50"},
        )
        assert r_edit_precio.status_code == 422

        r_edit_stock = client.put(
            f"/api/admin/productos/{prod.id}",
            headers=ADMIN_HEADERS,
            data={"stock": "-3"},
        )
        assert r_edit_stock.status_code == 422

    def test_rechaza_http_externo_en_imagenes_y_protocol_relative_en_banners(self, client):
        # Producto con imagen http:// externa -> 400
        r_prod_http = client.post(
            "/api/productos",
            headers=ADMIN_HEADERS,
            data={
                "nombre": "Prod HTTP",
                "precio": "1000",
                "stock": "2",
                "imagen_url": "http://cdn.inseguro.com/foto.jpg",
            },
        )
        assert r_prod_http.status_code == 400

        # Banner con imagen http:// externa -> 400
        r_banner_http = client.post(
            "/api/admin/banners",
            headers=ADMIN_HEADERS,
            data={
                "titulo": "Banner HTTP",
                "imagen_url": "http://cdn.inseguro.com/banner.jpg",
            },
        )
        assert r_banner_http.status_code == 400

        # Banner con enlace protocol-relative //evil.com -> 400
        for enlace_malicioso in ("//evil.com/phishing", "/\\evil.com", "javascript:alert(1)", "http://evil.com"):
            r_banner_link = client.post(
                "/api/admin/banners",
                headers=ADMIN_HEADERS,
                data={
                    "titulo": "Banner Enlace Malo",
                    "imagen_url": "https://cdn.seguro.com/banner.webp",
                    "enlace_url": enlace_malicioso,
                },
            )
            assert r_banner_link.status_code == 400, f"Debió rechazar {enlace_malicioso}"

        # Banner válido con https:// y enlace interno /?solo_cuotas=true -> 201
        r_banner_ok = client.post(
            "/api/admin/banners",
            headers=ADMIN_HEADERS,
            data={
                "titulo": "Banner Seguro",
                "imagen_url": "https://cdn.seguro.com/banner.webp",
                "enlace_url": "/?solo_cuotas=true",
            },
        )
        assert r_banner_ok.status_code == 201


class TestEmailsWebhookYErrores:
    def test_escape_html_en_correos_electronicos(self, monkeypatch):
        monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "admin@electrostore.com")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "test-comprobante-secret-t3")
        send_mock = AsyncMock()

        with patch.object(main_module.fm, "send_message", send_mock):
            asyncio.run(
                enviar_alerta_venta(
                    {
                        "orden_id": 42,
                        "total": 50000,
                        "tipo_envio": "envio_domicilio",
                        "items": [
                            {
                                "cantidad": 1,
                                "producto_nombre": '<img src=x onerror="alert(1)">',
                                "precio_unitario": 50000,
                            }
                        ],
                        "cliente": {
                            "nombre": "<script>alert('xss')</script>",
                            "apellido": "Test",
                            "email": "user@test.com",
                            "telefono": "11223344",
                        },
                        "direccion_envio": json.dumps(
                            {
                                "nombre_destinatario": '<b>Dest</b>',
                                "calle": '<a href="https://evil.test">Phish</a>',
                                "numero": "123",
                                "localidad": "Tucuman",
                                "provincia": "Tucuman",
                                "codigo_postal": "4000",
                                "indicaciones": "<script>steal()</script>",
                            }
                        ),
                    }
                )
            )
            asyncio.run(enviar_alerta_stock_bajo(1, "<script>bajo</script>", 2))
            asyncio.run(enviar_alerta_stock_agotado(1, "<script>agotado</script>"))
            asyncio.run(
                enviar_comprobante_email(
                    orden_id=42,
                    destinatario="cliente@test.com",
                    nombre_cliente='<script>cli()</script>',
                    estado_orden="pagado",
                    total=50000.0,
                    pdf_bytes=b"%PDF-1.4 test",
                )
            )

        assert send_mock.await_count == 4
        for call in send_mock.await_args_list:
            body = call.args[0].body
            assert "<script>" not in body
            assert 'onerror="alert(1)"' not in body
            assert '<a href="https://evil.test">' not in body

        venta_body = send_mock.await_args_list[0].args[0].body
        assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in venta_body
        assert "&lt;script&gt;steal()&lt;/script&gt;" in venta_body

    def test_webhook_valida_firma_antes_de_parsear_body_y_tolerancia_default_300(
        self, client, monkeypatch
    ):
        from app.core.config import get_settings

        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "test-webhook-secret-tanda3")
        get_settings.cache_clear()

        cfg = Settings(database_url="postgresql://u:p@localhost:5433/db")
        assert cfg.mercadopago_webhook_tolerance_seconds == 300
        assert not hasattr(cfg, "MP_WEBHOOK_SECRET")

        # Sin headers x-signature / x-request-id -> 403 incluso con JSON inválido o evento no-payment
        r_bad_json = client.post(
            "/webhook/mercadopago",
            content=b"no-es-json",
            headers={"Content-Type": "application/json"},
        )
        assert r_bad_json.status_code == 403

        r_non_payment = client.post(
            "/webhook/mercadopago",
            json={"type": "merchant_order", "data": {"id": "123"}},
        )
        assert r_non_payment.status_code == 403

    def test_errores_500_sanitizados_y_trusted_host(self, db_session_factory, monkeypatch):
        monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)

        # 1) TrustedHostMiddleware rechaza host arbitrario
        bad_host_client = TestClient(app, base_url="http://evil.example.com")
        res_host = bad_host_client.get("/")
        assert res_host.status_code == 400

        # 2) Handler global de excepciones no controladas no filtra detalles internos
        def _broken_db():
            raise RuntimeError("SECRET_PG_CONNECTION_STRING_LEAK")
            yield  # pragma: no cover

        prev = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = _broken_db
        try:
            err_client = TestClient(app, raise_server_exceptions=False)
            res_500 = err_client.get("/api/productos")
            assert res_500.status_code == 500
            assert res_500.json() == {"detail": "Error interno del servidor."}
            assert "SECRET_PG_CONNECTION_STRING_LEAK" not in res_500.text
        finally:
            if prev is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = prev

        # 3) Error en db.commit() al importar Excel no filtra texto de excepción
        class _FailCommitDB:
            def begin_nested(self):
                class _Ctx:
                    def __enter__(self_inner):
                        return None
                    def __exit__(self_inner, exc_type, exc, tb):
                        return False
                return _Ctx()

            def scalars(self, *args, **kwargs):
                class _R:
                    def first(self_inner):
                        return None
                return _R()

            def add(self, *args, **kwargs):
                pass

            def flush(self):
                pass

            def commit(self):
                raise RuntimeError("DETAIL: Key (nombre)=(X) violates pg_internal_secret")

            def rollback(self):
                pass

            def close(self):
                pass

        def _fail_commit_dep():
            db = _FailCommitDB()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _fail_commit_dep
        try:
            buf = BytesIO()
            pd.DataFrame([{"nombre": "Prod Fail", "precio": 100}]).to_excel(buf, index=False)
            c = TestClient(app)
            res_imp = c.post(
                "/api/productos/importar",
                headers=ADMIN_HEADERS,
                files={
                    "archivo": (
                        "test.xlsx",
                        BytesIO(buf.getvalue()),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            assert res_imp.status_code == 500
            assert "pg_internal_secret" not in res_imp.text
            assert res_imp.json()["detail"] == "Error interno al guardar los productos importados."
        finally:
            if prev is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = prev
