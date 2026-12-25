"""Tests de endurecimiento Tanda 5:
- X-Comprobante-Token en comprobante.pdf + fallback query + rate limit 20/min + CORS
- Cabeceras Cache-Control: no-store en /api/admin/* y /api/ordenes* y HSTS en producción
- Protección de GET /api/ordenes/{id}/estado-pago (X-Comprobante-Token o sesión admin)
- Restricción de GET /api/productos?ver_todos=true a administradores
- Unificación de verificar_admin y admin_login usando get_settings().admin_token
"""

from decimal import Decimal
import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import get_settings
from app.comprobante_pdf import generar_comprobante_token
from app.db.session import Base, get_db
from app.main import Categoria, ItemOrden, Orden, Producto, Usuario, app

ADMIN_TOKEN = "secret-admin-test-token-tanda5"
COMPROBANTE_SECRET = "secret-comprobante-test-tanda5-32ch"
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
    monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", COMPROBANTE_SECRET)
    get_settings.cache_clear()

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


def _seed_orden_pagada(
    db_session,
    *,
    nombre_prod: str = "SSD NVMe 1TB",
    email: str | None = None,
) -> Orden:
    import uuid

    prod = Producto(nombre=nombre_prod, precio=Decimal("85000.00"), stock=5, activo=True)
    email_cli = email or f"lucia-{uuid.uuid4().hex[:8]}@ejemplo.com"
    cli = Usuario(nombre="Lucía Pérez", email=email_cli, telefono="1144445555")
    db_session.add_all([prod, cli])
    db_session.flush()

    orden = Orden(
        total=Decimal("85000.00"),
        tipo_envio="retiro_local",
        costo_envio=Decimal("0.00"),
        estado="pagado",
        estado_envio="Listo para Retiro",
        id_pago=f"MP-TANDA5-{uuid.uuid4().hex[:8]}",
        usuario_id=cli.id,
        items=[
            ItemOrden(
                producto_id=prod.id,
                cantidad=1,
                precio_unitario=Decimal("85000.00"),
            )
        ],
    )
    db_session.add(orden)
    db_session.commit()
    db_session.refresh(orden)
    return orden


class TestComprobanteHeaderYRateLimit:
    def test_comprobante_acepta_header_y_fallback_query_y_cors(self, client, db_session):
        orden = _seed_orden_pagada(db_session)
        token = generar_comprobante_token(orden.id)

        # Descarga vía cabecera X-Comprobante-Token (sin token en URL)
        res_hdr = client.get(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            headers={"X-Comprobante-Token": token},
        )
        assert res_hdr.status_code == 200
        assert res_hdr.headers["content-type"] == "application/pdf"
        assert res_hdr.headers.get("cache-control") == "no-store"
        assert res_hdr.content.startswith(b"%PDF")

        # Fallback por query string preservado para enlaces directos en correos
        res_qs = client.get(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            params={"token": token},
        )
        assert res_qs.status_code == 200
        assert res_qs.content.startswith(b"%PDF")

        # Token inválido por cabecera -> 403
        res_bad = client.get(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            headers={"X-Comprobante-Token": "token-invalido"},
        )
        assert res_bad.status_code == 403

        # CORS preflight permite cabecera X-Comprobante-Token
        res_opt = client.options(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-Comprobante-Token",
            },
        )
        assert res_opt.status_code == 200
        allowed = res_opt.headers.get("access-control-allow-headers", "").lower()
        assert "x-comprobante-token" in allowed

    def test_comprobante_rate_limit_20_por_minuto(self, client, db_session):
        orden = _seed_orden_pagada(db_session)
        token = generar_comprobante_token(orden.id)
        headers = {"X-Comprobante-Token": token}

        for _ in range(20):
            res = client.get(f"/api/ordenes/{orden.id}/comprobante.pdf", headers=headers)
            assert res.status_code == 200

        res_21 = client.get(f"/api/ordenes/{orden.id}/comprobante.pdf", headers=headers)
        assert res_21.status_code == 429


class TestCabecerasCacheControlYHsts:
    def test_cache_control_no_store_en_admin_y_ordenes(self, client, db_session):
        orden = _seed_orden_pagada(db_session)
        token = generar_comprobante_token(orden.id)

        r_admin = client.get("/api/admin/me", headers=ADMIN_HEADERS)
        assert r_admin.status_code == 200
        assert r_admin.headers.get("cache-control") == "no-store"

        r_ordenes = client.get("/api/ordenes", headers=ADMIN_HEADERS)
        assert r_ordenes.status_code == 200
        assert r_ordenes.headers.get("cache-control") == "no-store"

        r_estado = client.get(
            f"/api/ordenes/{orden.id}/estado-pago",
            headers={"X-Comprobante-Token": token},
        )
        assert r_estado.status_code == 200
        assert r_estado.headers.get("cache-control") == "no-store"

        # Rutas públicas de catálogo no fuerzan no-store desde el middleware
        r_catalogo = client.get("/api/productos")
        assert r_catalogo.status_code == 200
        assert r_catalogo.headers.get("cache-control") != "no-store"

    def test_hsts_solo_en_produccion(self, client, monkeypatch):
        monkeypatch.setattr(main_module, "_is_production", False)
        r_dev = client.get("/")
        assert r_dev.status_code == 200
        assert "strict-transport-security" not in r_dev.headers

        monkeypatch.setattr(main_module, "_is_production", True)
        r_prod = client.get("/")
        assert r_prod.status_code == 200
        assert (
            r_prod.headers.get("strict-transport-security")
            == "max-age=31536000; includeSubDomains"
        )


class TestProteccionEstadoPago:
    def test_estado_pago_exige_token_o_sesion_admin(self, client, db_session):
        orden1 = _seed_orden_pagada(db_session, nombre_prod="Monitor 24")
        orden2 = _seed_orden_pagada(db_session, nombre_prod="Teclado TKL")

        token1 = generar_comprobante_token(orden1.id)
        token2 = generar_comprobante_token(orden2.id)

        # Sin credenciales -> 403 incluso si el ID no existe (evita enumeración)
        assert client.get(f"/api/ordenes/{orden1.id}/estado-pago").status_code == 403
        assert client.get("/api/ordenes/999999/estado-pago").status_code == 403

        # Token de otra orden o inválido -> 403
        assert (
            client.get(
                f"/api/ordenes/{orden1.id}/estado-pago",
                headers={"X-Comprobante-Token": token2},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/ordenes/{orden1.id}/estado-pago",
                headers={"X-Comprobante-Token": "invalido"},
            ).status_code
            == 403
        )

        # Token válido de la orden -> 200
        r_ok = client.get(
            f"/api/ordenes/{orden1.id}/estado-pago",
            headers={"X-Comprobante-Token": token1},
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {
            "orden_id": orden1.id,
            "estado": "pagado",
            "estado_envio": "Listo para Retiro",
        }

        # Sesión admin por cookie HttpOnly -> 200 en existente y 404 en inexistente
        r_login = client.post("/api/admin/login", json={"token": ADMIN_TOKEN})
        assert r_login.status_code == 200
        assert client.get(f"/api/ordenes/{orden1.id}/estado-pago").status_code == 200
        assert client.get("/api/ordenes/999999/estado-pago").status_code == 404


class TestProductosVerTodosAdmin:
    def test_ver_todos_requiere_admin_y_devuelve_sin_stock(self, client, db_session):
        p_con_stock = Producto(
            nombre="Mouse Gamer", precio=Decimal("25000.00"), stock=10, activo=True
        )
        p_sin_stock = Producto(
            nombre="Mouse Agotado", precio=Decimal("25000.00"), stock=0, activo=True
        )
        p_inactivo = Producto(
            nombre="Mouse Borrado", precio=Decimal("25000.00"), stock=5, activo=False
        )
        db_session.add_all([p_con_stock, p_sin_stock, p_inactivo])
        db_session.commit()

        # Público sin ver_todos -> solo activos con stock > 0
        r_pub = client.get("/api/productos")
        assert r_pub.status_code == 200
        nombres_pub = {p["nombre"] for p in r_pub.json()}
        assert nombres_pub == {"Mouse Gamer"}

        # Público con ver_todos=true -> 401
        r_unauth = client.get("/api/productos?ver_todos=true")
        assert r_unauth.status_code == 401

        # Admin con X-Admin-Token -> 200, incluye stock 0 pero excluye inactivos
        r_hdr = client.get("/api/productos?ver_todos=true", headers=ADMIN_HEADERS)
        assert r_hdr.status_code == 200
        nombres_admin = {p["nombre"] for p in r_hdr.json()}
        assert nombres_admin == {"Mouse Gamer", "Mouse Agotado"}

        # Admin con cookie HttpOnly -> 200
        assert client.post("/api/admin/login", json={"token": ADMIN_TOKEN}).status_code == 200
        r_cookie = client.get("/api/productos?ver_todos=true")
        assert r_cookie.status_code == 200
        assert {p["nombre"] for p in r_cookie.json()} == {"Mouse Gamer", "Mouse Agotado"}


class TestAdminTokenDesdeSettings:
    def test_verificar_admin_y_login_usan_get_settings(self, client, monkeypatch):
        original_settings = get_settings()
        token_settings = "token-exclusivo-desde-get-settings-32chars"
        # os.environ conserva ADMIN_TOKEN distinto para comprobar que ambos usan get_settings()
        monkeypatch.setattr(
            main_module,
            "get_settings",
            lambda: original_settings.model_copy(
                update={"admin_token": SecretStr(token_settings)}
            ),
        )

        # El valor viejo de os.environ ya no autoriza
        assert client.post("/api/admin/login", json={"token": ADMIN_TOKEN}).status_code == 401
        assert client.get("/api/admin/me", headers=ADMIN_HEADERS).status_code == 401

        # El valor proveniente de get_settings().admin_token autoriza login y verificar_admin
        assert (
            client.get("/api/admin/me", headers={"X-Admin-Token": token_settings}).status_code
            == 200
        )
        r_login = client.post("/api/admin/login", json={"token": token_settings})
        assert r_login.status_code == 200
        assert client.get("/api/admin/me").status_code == 200


class TestA01CategoriaStockPaginacionEIdempotenciaEmail:
    def test_productos_por_categoria_filtra_stock_paginacion_y_ver_todos_admin(
        self, client, db_session
    ):
        cat = Categoria(nombre="Periféricos", orden=1)
        db_session.add(cat)
        db_session.flush()

        p1 = Producto(
            nombre="Teclado A", precio=Decimal("30000.00"), stock=5, activo=True, categoria_id=cat.id
        )
        p2 = Producto(
            nombre="Teclado B", precio=Decimal("35000.00"), stock=2, activo=True, categoria_id=cat.id
        )
        p_sin_stock = Producto(
            nombre="Teclado Agotado",
            precio=Decimal("40000.00"),
            stock=0,
            activo=True,
            categoria_id=cat.id,
        )
        p_inactivo = Producto(
            nombre="Teclado Inactivo",
            precio=Decimal("45000.00"),
            stock=8,
            activo=False,
            categoria_id=cat.id,
        )
        db_session.add_all([p1, p2, p_sin_stock, p_inactivo])
        db_session.commit()

        # Público: solo activos con stock > 0
        r_pub = client.get(f"/api/productos/categoria/{cat.id}")
        assert r_pub.status_code == 200
        assert [p["nombre"] for p in r_pub.json()] == ["Teclado A", "Teclado B"]

        # Paginación acotada con skip/limit
        r_pag = client.get(f"/api/productos/categoria/{cat.id}?skip=1&limit=1")
        assert r_pag.status_code == 200
        assert [p["nombre"] for p in r_pag.json()] == ["Teclado B"]

        # Tope máximo de limit (> 500) y skip negativo -> 422
        assert client.get(f"/api/productos/categoria/{cat.id}?limit=501").status_code == 422
        assert client.get(f"/api/productos/categoria/{cat.id}?skip=-1").status_code == 422

        # ver_todos=true sin admin -> 401
        assert (
            client.get(f"/api/productos/categoria/{cat.id}?ver_todos=true").status_code
            == 401
        )

        # ver_todos=true con admin -> incluye stock=0 pero excluye activo=False
        r_admin = client.get(
            f"/api/productos/categoria/{cat.id}?ver_todos=true",
            headers=ADMIN_HEADERS,
        )
        assert r_admin.status_code == 200
        assert [p["nombre"] for p in r_admin.json()] == [
            "Teclado A",
            "Teclado B",
            "Teclado Agotado",
        ]

    def test_idempotencia_rechaza_409_si_reintento_omite_email_o_envia_otro(
        self, client, db_session
    ):
        prod = Producto(nombre="Auriculares Pro", precio=Decimal("70000.00"), stock=10, activo=True)
        cli = Usuario(nombre="Juan", email="juan@ejemplo.com", telefono="1122334455")
        db_session.add_all([prod, cli])
        db_session.flush()

        idem_key = f"idem-{uuid.uuid4()}"
        orden_previa = Orden(
            total=Decimal("70000.00"),
            tipo_envio="retiro_local",
            costo_envio=Decimal("0.00"),
            estado="pendiente",
            usuario_id=cli.id,
            idempotency_key=idem_key,
            init_point="https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=123",
            items=[
                ItemOrden(
                    producto_id=prod.id,
                    cantidad=1,
                    precio_unitario=Decimal("70000.00"),
                )
            ],
        )
        db_session.add(orden_previa)
        db_session.commit()
        db_session.refresh(orden_previa)

        # Reintento omitiendo cliente_email (None) frente a orden con email -> 409 Conflict
        r_null = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": idem_key},
            json={
                "items": [{"producto_id": prod.id, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_email": None,
            },
        )
        assert r_null.status_code == 409

        # Reintento con otro email -> 409 Conflict
        r_otro = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": idem_key},
            json={
                "items": [{"producto_id": prod.id, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_email": "otro@ejemplo.com",
            },
        )
        assert r_otro.status_code == 409

        # Reintento con el mismo email (case/whitespace insensible) -> 201 reutilizando orden
        r_ok = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": idem_key},
            json={
                "items": [{"producto_id": prod.id, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_email": "  JUAN@EJEMPLO.COM ",
            },
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["id"] == orden_previa.id


class TestA02ValidacionSecretosYAndreaniHttps:
    def test_produccion_rechaza_placeholders_claves_iguales_y_webhook_faltante(self, monkeypatch):
        from app.core.config import Settings, validar_secretos_produccion

        cfg_prod = Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost:5433/db",
            admin_token=None,
            comprobante_token_secret=None,
            mercadopago_webhook_secret=None,
        )
        cfg_dev = Settings(
            _env_file=None,
            environment="development",
            database_url="postgresql://u:p@localhost:5433/db",
            admin_token=None,
            comprobante_token_secret=None,
            mercadopago_webhook_secret=None,
        )

        # En development no exige los secretos
        monkeypatch.delenv("ADMIN_TOKEN", raising=False)
        monkeypatch.delenv("COMPROBANTE_TOKEN_SECRET", raising=False)
        monkeypatch.delenv("MERCADOPAGO_WEBHOOK_SECRET", raising=False)
        validar_secretos_produccion(cfg_dev)

        # Placeholders de .env.example (aunque midan > 32 chars) -> RuntimeError
        monkeypatch.setenv("ADMIN_TOKEN", "replace-with-strong-random-admin-token-min-32-chars")
        monkeypatch.setenv(
            "COMPROBANTE_TOKEN_SECRET",
            "replace-with-strong-random-comprobante-hmac-secret-32",
        )
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "your-webhook-secret")
        with pytest.raises(RuntimeError) as exc_placeholders:
            validar_secretos_produccion(cfg_prod)
        msg = str(exc_placeholders.value)
        assert "ADMIN_TOKEN" in msg
        assert "COMPROBANTE_TOKEN_SECRET" in msg
        assert "MERCADOPAGO_WEBHOOK_SECRET" in msg

        # Placeholders changeme / example también rechazados
        monkeypatch.setenv("ADMIN_TOKEN", "changeme-" + "x" * 30)
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "example-" + "y" * 30)
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "real-webhook-secret-prod-value")
        with pytest.raises(RuntimeError) as exc_markers:
            validar_secretos_produccion(cfg_prod)
        assert "ADMIN_TOKEN" in str(exc_markers.value)
        assert "COMPROBANTE_TOKEN_SECRET" in str(exc_markers.value)

        # ADMIN_TOKEN == COMPROBANTE_TOKEN_SECRET -> RuntimeError (separación de claves)
        mismo_secreto = "Z9kLmPqR2sTvWxY4aBcDeFgHiJkLmN01"
        monkeypatch.setenv("ADMIN_TOKEN", mismo_secreto)
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", mismo_secreto)
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "W8jKnOqS3tUwXzA5bCdEfGhIjKlMnO12")
        with pytest.raises(RuntimeError, match="distintos"):
            validar_secretos_produccion(cfg_prod)

        # Falta MERCADOPAGO_WEBHOOK_SECRET en producción -> RuntimeError
        monkeypatch.setenv("ADMIN_TOKEN", "A9kLmPqR2sTvWxY4aBcDeFgHiJkLmN01")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "B9kLmPqR2sTvWxY4aBcDeFgHiJkLmN02")
        monkeypatch.delenv("MERCADOPAGO_WEBHOOK_SECRET", raising=False)
        with pytest.raises(RuntimeError, match="MERCADOPAGO_WEBHOOK_SECRET"):
            validar_secretos_produccion(cfg_prod)

        # Secretos reales, distintos y completos -> OK
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "W8jKnOqS3tUwXzA5bCdEfGhIjKlMnO12")
        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-9876543210-prod-real-token")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        validar_secretos_produccion(cfg_prod)

    @pytest.mark.parametrize(
        "bad_url",
        [
            "http://api.qa.andreani.com",
            "ftp://api.andreani.com",
            "https://",
            "not-a-url",
        ],
    )
    def test_andreani_rechaza_base_url_sin_https_antes_de_enviar_credenciales(
        self, monkeypatch, bad_url
    ):
        import asyncio
        from fastapi import HTTPException
        import app.andreani as andreani_module
        from app.core.config import Settings

        called = {"http": False}

        class _ForbiddenClient:
            def __init__(self, *args, **kwargs):
                called["http"] = True
                raise AssertionError("No debe iniciar conexión HTTP con URL no HTTPS")

        monkeypatch.setattr(andreani_module.httpx, "AsyncClient", _ForbiddenClient)
        monkeypatch.setenv("ANDREANI_USER", "prod_user")
        monkeypatch.setenv("ANDREANI_PASS", "prod_pass")
        monkeypatch.setenv("ANDREANI_CONTRATO", "CONTRATO_REAL_123")
        monkeypatch.setattr(
            andreani_module,
            "get_settings",
            lambda: Settings(
                _env_file=None,
                environment="production",
                database_url="postgresql://u:p@localhost:5433/db",
                andreani_base_url=bad_url,
            ),
        )

        with pytest.raises(HTTPException) as exc_tok:
            asyncio.run(andreani_module.obtener_token())
        assert exc_tok.value.status_code == 500
        assert called["http"] is False

        with pytest.raises(HTTPException) as exc_cot:
            asyncio.run(andreani_module.cotizar_envio("4000", 1000, 10000.0))
        assert exc_cot.value.status_code == 500
        assert called["http"] is False


class TestA03SanitizacionInjection:
    def test_alertas_stock_sanitizan_crlf_y_control_chars_en_subject(self, monkeypatch):
        import asyncio
        from unittest.mock import AsyncMock

        enviados = []

        async def _capture(msg):
            enviados.append(msg)

        monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "alerts@ejemplo.com")
        monkeypatch.setattr(main_module.fm, "send_message", AsyncMock(side_effect=_capture))

        nombre_malicioso = "Teclado Pro\r\nBcc: atacante@evil.test\x00\nX-Injected: 1"
        asyncio.run(main_module.enviar_alerta_stock_bajo(10, nombre_malicioso, 2))
        asyncio.run(main_module.enviar_alerta_stock_agotado(10, nombre_malicioso))

        assert len(enviados) == 2
        for msg in enviados:
            assert "\r" not in msg.subject
            assert "\n" not in msg.subject
            assert "\x00" not in msg.subject

    def test_busqueda_nombre_escapa_comodines_like_y_valida_max_length(self, client, db_session):
        p_percent = Producto(nombre="Descuento 50% OFF", precio=Decimal("10000.00"), stock=5, activo=True)
        p_underscore = Producto(nombre="Cable USB_C", precio=Decimal("8000.00"), stock=5, activo=True)
        p_normal = Producto(nombre="Monitor Gamer", precio=Decimal("150000.00"), stock=5, activo=True)
        db_session.add_all([p_percent, p_underscore, p_normal])
        db_session.commit()

        # '%' literal solo debe matchear productos que contienen '%' y NO todo el catálogo
        r_pct = client.get("/api/productos", params={"nombre": "%"})
        assert r_pct.status_code == 200
        assert [p["nombre"] for p in r_pct.json()] == ["Descuento 50% OFF"]

        # '_' literal solo debe matchear productos que contienen '_' y NO cualquier carácter
        r_under = client.get("/api/productos", params={"nombre": "USB_C"})
        assert r_under.status_code == 200
        assert [p["nombre"] for p in r_under.json()] == ["Cable USB_C"]

        # Más de 120 caracteres -> 422
        r_largo = client.get("/api/productos", params={"nombre": "a" * 121})
        assert r_largo.status_code == 422

    def test_etiqueta_envio_normaliza_unicode_fuera_de_latin1_sin_500(self, client, db_session):
        import json

        prod = Producto(nombre="Notebook", precio=Decimal("500000.00"), stock=3, activo=True)
        cli = Usuario(nombre="Sofía 🚀 — “Test”", email="sofia-unicode@ejemplo.com", telefono="1133334444")
        db_session.add_all([prod, cli])
        db_session.flush()

        orden = Orden(
            total=Decimal("500000.00"),
            tipo_envio="envio_domicilio",
            costo_envio=Decimal("4000.00"),
            direccion_envio=json.dumps(
                {
                    "nombre_destinatario": "Sofía 🚀 — “Test”",
                    "calle": "Av. Libertador 🏢",
                    "numero": "1234",
                    "localidad": "San Miguel • Tucumán",
                    "provincia": "Tucumán",
                    "codigo_postal": "4000",
                    "indicaciones": "Tocar timbre 🔔 — puerta “azul”… gracias 😊",
                }
            ),
            estado="pagado",
            usuario_id=cli.id,
        )
        db_session.add(orden)
        db_session.commit()
        db_session.refresh(orden)

        res = client.get(
            f"/api/ordenes/{orden.id}/etiqueta-envio",
            headers=ADMIN_HEADERS,
        )
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.content.startswith(b"%PDF")


class TestA04EnviosYRateLimitStorage:
    def test_cotizar_envio_valida_cp_peso_y_valor(self, client, monkeypatch):
        monkeypatch.setenv("ANDREANI_CONTRATO", "TEST")

        # CP válido 4 dígitos y CPA válido 8 caracteres -> 200
        r_4 = client.get("/api/envios/cotizar?cp_destino=4000&peso=1500&valor=50000")
        assert r_4.status_code == 200
        assert r_4.json()["cotizacion"]["tarifaConIva"] > 0

        r_cpa = client.get("/api/envios/cotizar?cp_destino=T4000AAA&peso=1000&valor=0")
        assert r_cpa.status_code == 200

        # Peso negativo, cero o extremo (> 100000 g) -> 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=-100000&valor=0").status_code == 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=0&valor=0").status_code == 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=100001&valor=0").status_code == 422

        # Valor negativo, NaN, inf o > 100M -> 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=1000&valor=-1").status_code == 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=1000&valor=nan").status_code == 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=1000&valor=inf").status_code == 422
        assert client.get("/api/envios/cotizar?cp_destino=4000&peso=1000&valor=100000001").status_code == 422

        # CP inválido -> 422
        for bad_cp in ("123", "12345", "ABCD", "T4000AA1", "4000;DROP"):
            assert (
                client.get(f"/api/envios/cotizar?cp_destino={bad_cp}&peso=1000&valor=0").status_code
                == 422
            )

    def test_calcular_envio_valida_cp_cpa_y_rate_limit_30(self, client):
        # CP 4 dígitos y CPA 8 caracteres válidos
        r_4 = client.get("/api/envios/calcular?cp=4000")
        assert r_4.status_code == 200
        assert r_4.json()["costo"] == 2500

        r_cpa = client.get("/api/envios/calcular?cp=T4000AAA")
        assert r_cpa.status_code == 200
        assert r_cpa.json()["costo"] == 2500

        # CPs inválidos -> 422
        assert client.get("/api/envios/calcular?cp=12").status_code == 422
        assert client.get("/api/envios/calcular?cp=INVALIDO").status_code == 422

        # Rate limit propio de 30/minute (resetear contador antes de probar)
        main_module.limiter._storage.reset()
        statuses = [client.get("/api/envios/calcular?cp=1000").status_code for _ in range(31)]
        assert statuses[:30] == [200] * 30
        assert statuses[30] == 429

    def test_rate_limit_storage_uri_config_default_y_env(self, monkeypatch):
        from app.core.config import Settings

        monkeypatch.delenv("RATE_LIMIT_STORAGE_URI", raising=False)
        cfg_default = Settings(
            _env_file=None,
            database_url="postgresql://u:p@localhost:5433/db",
        )
        assert cfg_default.rate_limit_storage_uri == "memory://"

        monkeypatch.setenv("RATE_LIMIT_STORAGE_URI", "redis://localhost:6379/0")
        cfg_redis = Settings(
            _env_file=None,
            database_url="postgresql://u:p@localhost:5433/db",
        )
        assert cfg_redis.rate_limit_storage_uri == "redis://localhost:6379/0"


class TestA05WildcardsProduccion:
    @pytest.mark.parametrize(
        ("env_var", "valor_malo"),
        [
            ("CORS_ORIGINS", "*"),
            ("CORS_ORIGINS", "https://tienda.ejemplo.com, *"),
            ("ALLOWED_HOSTS", "*"),
            ("ALLOWED_HOSTS", "api.tienda.com,*"),
            ("FORWARDED_ALLOW_IPS", "*"),
            ("FORWARDED_ALLOW_IPS", "127.0.0.1, *"),
        ],
    )
    def test_produccion_rechaza_wildcard_en_cors_hosts_y_proxy(
        self, monkeypatch, env_var, valor_malo
    ):
        from app.core.config import Settings, validar_secretos_produccion

        monkeypatch.setenv("ADMIN_TOKEN", "A9kLmPqR2sTvWxY4aBcDeFgHiJkLmN01")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "B9kLmPqR2sTvWxY4aBcDeFgHiJkLmN02")
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "W8jKnOqS3tUwXzA5bCdEfGhIjKlMnO12")
        monkeypatch.setenv("CORS_ORIGINS", "https://tienda.midominio.com")
        monkeypatch.setenv("ALLOWED_HOSTS", "api.midominio.com")
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
        monkeypatch.setenv(env_var, valor_malo)

        cfg_prod = Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost:5433/db",
        )
        with pytest.raises(ValueError, match=env_var):
            validar_secretos_produccion(cfg_prod)

        # En development no bloquea
        cfg_dev = Settings(
            _env_file=None,
            environment="development",
            database_url="postgresql://u:p@localhost:5433/db",
        )
        validar_secretos_produccion(cfg_dev)

    def test_produccion_acepta_cors_hosts_y_proxy_explicitos(self, monkeypatch):
        from app.core.config import Settings, validar_secretos_produccion

        monkeypatch.setenv("ADMIN_TOKEN", "A9kLmPqR2sTvWxY4aBcDeFgHiJkLmN01")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "B9kLmPqR2sTvWxY4aBcDeFgHiJkLmN02")
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "W8jKnOqS3tUwXzA5bCdEfGhIjKlMnO12")
        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-9876543210-prod-real-token")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        monkeypatch.setenv("CORS_ORIGINS", "https://tienda.midominio.com")
        monkeypatch.setenv("ALLOWED_HOSTS", "api.midominio.com")
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1,10.0.0.10")

        cfg_prod = Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost:5433/db",
        )
        validar_secretos_produccion(cfg_prod)


class TestA07RevocacionLogoutYTtl:
    def test_logout_revoca_nonce_e_impide_reutilizar_cookie_capturada(self, client):
        import app.security.admin_auth as admin_auth_module

        res_login = client.post("/api/admin/login", json={"token": ADMIN_TOKEN})
        assert res_login.status_code == 200
        cookie_val = res_login.cookies.get(admin_auth_module.ADMIN_SESSION_COOKIE_NAME)
        assert cookie_val

        # Antes del logout la cookie funciona
        assert client.get("/api/admin/me").status_code == 200

        # Logout revoca el nonce en el servidor
        res_logout = client.post(
            "/api/admin/logout",
            headers={"Origin": "http://localhost:3000"},
        )
        assert res_logout.status_code == 200
        assert res_logout.json() == {"authenticated": False}
        assert len(admin_auth_module._REVOKED_NONCES) == 1

        # Reutilizar exactamente la misma cookie capturada debe devolver 401
        res_replay = client.get(
            "/api/admin/me",
            headers={
                "Cookie": f"{admin_auth_module.ADMIN_SESSION_COOKIE_NAME}={cookie_val}"
            },
        )
        assert res_replay.status_code == 401

    def test_logout_sin_cookie_o_con_cookie_invalida_no_contamina_revocados(self, client):
        import app.security.admin_auth as admin_auth_module

        admin_auth_module.limpiar_nonces_revocados()

        # Logout sin cookie -> idempotente, no inserta nada
        r_sin = client.post("/api/admin/logout")
        assert r_sin.status_code == 200
        assert r_sin.json() == {"authenticated": False}
        assert len(admin_auth_module._REVOKED_NONCES) == 0

        # Logout con cookie alterada/forjada y Origin válido -> idempotente, no contamina registro
        r_bad = client.post(
            "/api/admin/logout",
            headers={
                "Origin": "http://localhost:3000",
                "Cookie": f"{admin_auth_module.ADMIN_SESSION_COOKIE_NAME}=9999999999.noncefalso.{'0'*64}",
            },
        )
        assert r_bad.status_code == 200
        assert r_bad.json() == {"authenticated": False}
        assert len(admin_auth_module._REVOKED_NONCES) == 0

    @pytest.mark.parametrize(
        ("env_val", "esperado"),
        [
            ("abc", 43200),
            ("", 43200),
            ("-10", 300),
            ("0", 300),
            ("10", 300),
            ("300", 300),
            ("3600", 3600),
            ("86400", 86400),
            ("999999", 86400),
        ],
    )
    def test_admin_session_ttl_parseo_y_cotas_seguras(self, monkeypatch, env_val, esperado):
        from app.security.admin_auth import get_admin_session_ttl_seconds

        monkeypatch.setenv("ADMIN_SESSION_TTL_SECONDS", env_val)
        assert get_admin_session_ttl_seconds() == esperado


class TestA09SecurityLoggingYSanitizacion:
    def test_eventos_seguridad_y_ausencia_de_secretos_en_logs(
        self, client, db_session, caplog, monkeypatch
    ):
        import logging
        from unittest.mock import MagicMock

        orden_pagada = _seed_orden_pagada(db_session, nombre_prod="Monitor Log")
        orden_pend = Orden(
            total=Decimal("10000.00"),
            tipo_envio="retiro_local",
            costo_envio=Decimal("0.00"),
            estado="pendiente",
        )
        db_session.add(orden_pend)
        db_session.commit()
        db_session.refresh(orden_pend)

        bad_admin_token = "clave-admin-invalida-secreta-999"
        bad_comp_token = "token-comprobante-invalido-secreto-888"

        with caplog.at_level(logging.INFO, logger="app.main"):
            # 1) Login fallido (WARNING) y exitoso (INFO)
            assert client.post("/api/admin/login", json={"token": bad_admin_token}).status_code == 401
            r_login = client.post("/api/admin/login", json={"token": ADMIN_TOKEN})
            assert r_login.status_code == 200
            cookie_val = r_login.cookies.get("electrostore_admin_session")

            # 2) Rechazo CSRF en logout (WARNING) y logout válido con revocación (INFO)
            assert client.post("/api/admin/logout").status_code == 403
            assert (
                client.post(
                    "/api/admin/logout",
                    headers={"Origin": "http://localhost:3000"},
                ).status_code
                == 200
            )

            # 3) Acceso no autorizado en verificar_admin (WARNING) y CSRF en mutación (WARNING)
            assert client.get("/api/admin/me", headers={"X-Admin-Token": bad_admin_token}).status_code == 401
            assert client.post("/api/admin/login", json={"token": ADMIN_TOKEN}).status_code == 200
            assert client.post("/api/categorias", json={"nombre": "CSRF Log Test"}).status_code == 403

            # 4) Rechazos 403 en estado-pago y comprobante.pdf (sin cookie admin)
            client.cookies.clear()
            assert (
                client.get(
                    f"/api/ordenes/{orden_pagada.id}/estado-pago",
                    headers={"X-Comprobante-Token": bad_comp_token},
                ).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/ordenes/{orden_pagada.id}/comprobante.pdf",
                    headers={"X-Comprobante-Token": bad_comp_token},
                ).status_code
                == 403
            )

            # 5) Auditoría INFO en borrado de orden y reembolso manual
            assert (
                client.delete(
                    f"/api/admin/ordenes/{orden_pend.id}",
                    headers=ADMIN_HEADERS,
                ).status_code
                == 204
            )
            fake_refund = MagicMock()
            fake_refund.create.return_value = {"status": 200, "response": {"id": 1}}
            fake_sdk = MagicMock()
            fake_sdk.refund.return_value = fake_refund
            monkeypatch.setattr(main_module, "mp_sdk", fake_sdk)
            assert (
                client.post(
                    f"/api/ordenes/{orden_pagada.id}/reembolso",
                    headers=ADMIN_HEADERS,
                ).status_code
                == 200
            )

        mensajes = [rec.getMessage() for rec in caplog.records]
        texto_total = "\n".join(mensajes)

        assert "security.admin_login_failed" in texto_total
        assert "security.admin_login_success" in texto_total
        assert "security.admin_logout_csrf_rejected" in texto_total
        assert "security.admin_logout_revoked" in texto_total
        assert "security.admin_auth_failed" in texto_total
        assert "security.admin_csrf_rejected" in texto_total
        assert "security.comprobante_token_rejected event=estado_pago" in texto_total
        assert "security.comprobante_token_rejected event=comprobante_pdf" in texto_total
        assert f"audit.admin_order_deleted orden_id={orden_pend.id}" in texto_total
        assert f"audit.admin_order_refunded orden_id={orden_pagada.id}" in texto_total

        # Política estricta: nunca filtrar secretos, tokens ni cookies en logs
        assert ADMIN_TOKEN not in texto_total
        assert bad_admin_token not in texto_total
        assert bad_comp_token not in texto_total
        if cookie_val:
            assert cookie_val not in texto_total

    def test_rate_limit_handler_emite_warning_y_conserva_429(self, client, caplog):
        import logging

        main_module.limiter._storage.reset()
        with caplog.at_level(logging.WARNING, logger="app.main"):
            for _ in range(30):
                assert client.get("/api/envios/calcular?cp=4000").status_code == 200
            r_429 = client.get("/api/envios/calcular?cp=4000")
            assert r_429.status_code == 429

        assert any(
            rec.levelno == logging.WARNING and "security.rate_limit_exceeded" in rec.getMessage()
            for rec in caplog.records
        )

    def test_sanitizacion_crlf_log_injection_en_webhook_y_cp(self, client, caplog, monkeypatch):
        import json
        import logging
        from unittest.mock import AsyncMock

        # 1) Helper directo y x-request-id en webhook
        sanitizado = main_module._sanitize_log_value("req-1\r\nFAKE LOG ENTRY\x00\t" + "x" * 200)
        assert "\r" not in sanitizado
        assert "\n" not in sanitizado
        assert "\x00" not in sanitizado
        assert len(sanitizado) <= 123

        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "webhook-secret-log-test-123456")
        get_settings.cache_clear()
        with caplog.at_level(logging.WARNING, logger="app.main"):
            r_wh = client.post(
                "/webhook/mercadopago?data.id=123",
                headers={
                    "x-signature": "ts=1700000000,v1=deadbeef",
                    "x-request-id": "req-ok\r\nINJECTED_LINE",
                },
                json={"type": "payment", "data": {"id": "123"}},
            )
            assert r_wh.status_code == 403

        wh_logs = [rec.getMessage() for rec in caplog.records if "Webhook rechazado" in rec.getMessage()]
        assert wh_logs
        for line in wh_logs:
            assert "\r" not in line
            assert "\n" not in line

        # 2) CP con CRLF en error de cotización al crear orden
        caplog.clear()
        monkeypatch.setattr(main_module, "mp_access_token", "TEST-mp-token")
        monkeypatch.setattr(main_module, "cotizar_envio", AsyncMock(side_effect=RuntimeError("boom")))
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()
        with caplog.at_level(logging.ERROR, logger="app.main"):
            r_ord = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-log-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": 1, "cantidad": 1}],
                    "tipo_envio": "envio_domicilio",
                    "direccion_envio": json.dumps({"codigo_postal": "4000\r\nFORGED"}),
                    "cliente_email": "test@ejemplo.com",
                },
            )
            assert r_ord.status_code == 502

        cp_logs = [rec.getMessage() for rec in caplog.records if "No se pudo cotizar" in rec.getMessage()]
        assert cp_logs
        for line in cp_logs:
            assert "\r" not in line
            assert "\n" not in line


class TestA10SsrfDefensaEnProfundidad:
    @pytest.mark.parametrize(
        "bad_payment_id",
        [
            "../123",
            "123/refund",
            "123 456",
            "123?foo=bar",
            "a" * 65,
            "123\r\nFAKE",
        ],
    )
    def test_webhook_rechaza_payment_id_malformado_antes_de_llamar_sdk(
        self, client, caplog, monkeypatch, bad_payment_id
    ):
        import logging
        from unittest.mock import MagicMock

        # Simulamos firma válida para ejercitar la validación defensiva de payment_id
        monkeypatch.setattr(main_module, "_validar_firma_webhook", lambda _req: bad_payment_id)
        fake_payment = MagicMock()
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment
        monkeypatch.setattr(main_module, "mp_sdk", fake_sdk)

        with caplog.at_level(logging.WARNING, logger="app.main"):
            res = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": {"id": bad_payment_id}},
            )

        assert res.status_code == 400
        fake_payment.get.assert_not_called()
        warn_logs = [
            rec.getMessage()
            for rec in caplog.records
            if "security.webhook_invalid_payment_id" in rec.getMessage()
        ]
        assert warn_logs
        for line in warn_logs:
            assert "\r" not in line
            assert "\n" not in line

    @pytest.mark.parametrize(
        "ssrf_url",
        [
            "https://localhost",
            "https://localhost:8443",
            "https://127.0.0.1",
            "https://[::1]",
            "https://169.254.169.254",
            "https://10.0.0.1",
            "https://192.168.1.10",
            "https://0.0.0.0",
            "https://metadata.internal",
            "https://printer.local",
        ],
    )
    def test_andreani_bloquea_hosts_locales_e_ips_no_globales(self, monkeypatch, ssrf_url):
        import asyncio
        from fastapi import HTTPException
        import app.andreani as andreani_module
        from app.core.config import Settings

        called = {"http": False}

        class _ForbiddenClient:
            def __init__(self, *args, **kwargs):
                called["http"] = True
                raise AssertionError("No debe abrir conexión HTTP a host bloqueado")

        monkeypatch.setattr(andreani_module.httpx, "AsyncClient", _ForbiddenClient)
        monkeypatch.setenv("ANDREANI_USER", "u")
        monkeypatch.setenv("ANDREANI_PASS", "p")
        monkeypatch.setenv("ANDREANI_CONTRATO", "CONTRATO_REAL")
        monkeypatch.setattr(
            andreani_module,
            "get_settings",
            lambda: Settings(
                _env_file=None,
                environment="production",
                database_url="postgresql://u:p@localhost:5433/db",
                andreani_base_url=ssrf_url,
            ),
        )

        with pytest.raises(HTTPException) as exc:
            asyncio.run(andreani_module.obtener_token())
        assert exc.value.status_code == 500
        assert called["http"] is False

    def test_andreani_usa_follow_redirects_false_en_host_publico_https(self, monkeypatch):
        import asyncio
        import app.andreani as andreani_module
        from app.core.config import Settings

        captured_kwargs = {}

        class _DummyResponse:
            status_code = 200
            headers = {"x-authorization-token": "tok-andreani"}

        class _DummyClient:
            def __init__(self, *args, **kwargs):
                captured_kwargs.update(kwargs)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, *args, **kwargs):
                return _DummyResponse()

        monkeypatch.setattr(andreani_module.httpx, "AsyncClient", _DummyClient)
        monkeypatch.setenv("ANDREANI_USER", "u")
        monkeypatch.setenv("ANDREANI_PASS", "p")
        monkeypatch.setattr(
            andreani_module,
            "get_settings",
            lambda: Settings(
                _env_file=None,
                environment="production",
                database_url="postgresql://u:p@localhost:5433/db",
                andreani_base_url="https://api.qa.andreani.com",
            ),
        )

        tok = asyncio.run(andreani_module.obtener_token())
        assert tok == "tok-andreani"
        assert captured_kwargs.get("follow_redirects") is False








