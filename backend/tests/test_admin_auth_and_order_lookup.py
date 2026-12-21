from decimal import Decimal
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.db.session import Base, get_db
from app.main import ItemOrden, Orden, Producto, Usuario, app
from app.security.admin_auth import (
    ADMIN_SESSION_COOKIE_NAME,
    crear_admin_session_cookie,
    validar_admin_session_cookie,
)

ADMIN_TOKEN = "super-secret-admin-token-test"
COMPROBANTE_SECRET = "test-comprobante-secret-tanda1"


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
    main_module.limiter._storage.reset()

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


class TestAdminCookieAuth:
    def test_login_sets_httponly_cookie_and_allows_admin_routes(self, client):
        assert client.get("/api/admin/me").status_code == 401

        res_bad = client.post("/api/admin/login", json={"token": "clave-incorrecta"})
        assert res_bad.status_code == 401
        assert ADMIN_SESSION_COOKIE_NAME not in res_bad.cookies

        res_ok = client.post("/api/admin/login", json={"token": ADMIN_TOKEN})
        assert res_ok.status_code == 200
        assert res_ok.json()["authenticated"] is True

        set_cookie_header = res_ok.headers.get("set-cookie", "").lower()
        assert f"{ADMIN_SESSION_COOKIE_NAME.lower()}=" in set_cookie_header
        assert "httponly" in set_cookie_header
        assert "samesite=lax" in set_cookie_header

        # El cliente conserva la cookie HttpOnly automáticamente
        assert client.get("/api/admin/me").status_code == 200
        assert client.get("/api/ordenes").status_code == 200
        assert client.get("/api/metricas").status_code == 200

        # Logout con cookie requiere Origin válido (defensa CSRF) e invalida la sesión
        res_logout_csrf = client.post("/api/admin/logout")
        assert res_logout_csrf.status_code == 403

        res_logout = client.post(
            "/api/admin/logout",
            headers={"Origin": "http://localhost:3000"},
        )
        assert res_logout.status_code == 200
        assert res_logout.json()["authenticated"] is False
        assert client.get("/api/admin/me").status_code == 401
        assert client.get("/api/ordenes").status_code == 401

    def test_query_string_admin_token_is_rejected_and_header_still_works(self, client):
        # El parámetro ?x_admin_token= ya no debe autorizar
        res_qs = client.get(f"/api/ordenes?x_admin_token={ADMIN_TOKEN}")
        assert res_qs.status_code == 401

        res_qs_me = client.get(f"/api/admin/me?x_admin_token={ADMIN_TOKEN}")
        assert res_qs_me.status_code == 401

        # El header X-Admin-Token sigue funcionando para compatibilidad/tests
        res_hdr = client.get("/api/admin/me", headers={"X-Admin-Token": ADMIN_TOKEN})
        assert res_hdr.status_code == 200
        assert res_hdr.json() == {"authenticated": True}

    def test_cookie_invalidation_on_tampering_or_token_rotation(self):
        cookie_val, _ = crear_admin_session_cookie(ADMIN_TOKEN, ttl_seconds=60)
        assert validar_admin_session_cookie(cookie_val, ADMIN_TOKEN) is True

        # Alterar firma o payload invalida la cookie
        assert validar_admin_session_cookie(cookie_val[:-1] + ("0" if cookie_val[-1] != "0" else "1"), ADMIN_TOKEN) is False
        assert validar_admin_session_cookie("invalida", ADMIN_TOKEN) is False

        # Rotar ADMIN_TOKEN invalida sesiones previas automáticamente
        assert validar_admin_session_cookie(cookie_val, "otro-admin-token-rotado") is False


class TestConsultarOrdenCliente:
    def _seed_orden(self, db_session, *, estado: str, email: str, sin_usuario: bool = False) -> Orden:
        prod = Producto(nombre="Monitor 27 QHD", precio=Decimal("250000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.flush()

        usuario_id = None
        direccion_envio = None
        if not sin_usuario:
            cli = Usuario(nombre="Ana Gómez", email=email, telefono="1155551234")
            db_session.add(cli)
            db_session.flush()
            usuario_id = cli.id
        else:
            direccion_envio = json.dumps({"email_destinatario": email, "calle": "Belgrano", "numero": "100"})

        orden = Orden(
            total=Decimal("250000.00"),
            tipo_envio="retiro_local",
            costo_envio=Decimal("0.00"),
            direccion_envio=direccion_envio,
            estado=estado,
            estado_envio="Listo para Retiro" if estado == "pagado" else None,
            usuario_id=usuario_id,
            items=[
                ItemOrden(
                    producto_id=prod.id,
                    cantidad=1,
                    precio_unitario=Decimal("250000.00"),
                )
            ],
        )
        db_session.add(orden)
        db_session.commit()
        db_session.refresh(orden)
        return orden

    def test_consulta_valida_devuelve_orden_y_comprobante_pdf_firmado(self, client, db_session):
        orden = self._seed_orden(db_session, estado="pagado", email="ana@ejemplo.com")

        res = client.post(
            "/api/ordenes/consultar",
            json={"orden_id": orden.id, "email": "  ANA@EJEMPLO.COM "},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["id"] == orden.id
        assert data["estado"] == "pagado"
        assert data["comprobante_disponible"] is True
        assert data["comprobante_token"]
        assert data["comprobante_url"].startswith(f"/api/ordenes/{orden.id}/comprobante.pdf?token=")
        assert "cliente" not in data

        # La URL firmada devuelta debe descargar efectivamente el PDF
        res_pdf = client.get(data["comprobante_url"])
        assert res_pdf.status_code == 200
        assert res_pdf.headers["content-type"].startswith("application/pdf")
        assert res_pdf.content.startswith(b"%PDF-")

    def test_consulta_orden_pendiente_oculta_comprobante(self, client, db_session):
        orden = self._seed_orden(db_session, estado="pendiente", email="pendiente@ejemplo.com")

        res = client.post(
            "/api/ordenes/consultar",
            json={"orden_id": orden.id, "email": "pendiente@ejemplo.com"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["comprobante_disponible"] is False
        assert data["comprobante_token"] is None
        assert data["comprobante_url"] is None

    def test_consulta_con_email_incorrecto_o_inexistente_devuelve_404_generico(self, client, db_session):
        orden = self._seed_orden(db_session, estado="pagado", email="dueno@ejemplo.com")

        res_wrong_email = client.post(
            "/api/ordenes/consultar",
            json={"orden_id": orden.id, "email": "atacante@ejemplo.com"},
        )
        res_missing_order = client.post(
            "/api/ordenes/consultar",
            json={"orden_id": 999999, "email": "dueno@ejemplo.com"},
        )
        assert res_wrong_email.status_code == 404
        assert res_missing_order.status_code == 404
        assert res_wrong_email.json()["detail"] == res_missing_order.json()["detail"]

    def test_consulta_fallback_email_en_direccion_envio(self, client, db_session):
        orden = self._seed_orden(
            db_session,
            estado="enviado",
            email="invitado@ejemplo.com",
            sin_usuario=True,
        )

        res = client.post(
            "/api/ordenes/consultar",
            json={"orden_id": orden.id, "email": "invitado@ejemplo.com"},
        )
        assert res.status_code == 200
        assert res.json()["comprobante_disponible"] is True
