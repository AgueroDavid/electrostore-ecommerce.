"""Tests de regresión — Fase 1 Auditoría Mercado Pago (C-1 a C-5, C-7, M-1, M-7 BE):

- C-1: Idempotencia en webhook approved para órdenes ya enviado/entregado/reembolsado (sin auto-reembolso).
- C-2: Query de reembolso compatible con PostgreSQL (sin LEFT OUTER JOIN + FOR UPDATE) y HTTP fuera de transacción.
- C-3: Validación de currency_id == ARS, live_mode == True en producción y transaction_amount seguro.
- C-4: Timeouts acotados (RequestOptions), x-idempotency-key determinista y ejecución fuera del event loop.
- C-5: Estado rejected mantiene reserva de stock para permitir reintento en Checkout Pro.
- C-7: Estados refunded/charged_back en enviado/entregado (sin reponer stock + alerta), partial refund e in_mediation.
- M-1: Soporte de payment_id alfanumérico en _reembolsar_pago_no_aplicable.
- M-7 (BE): Reembolso admin permitido en pagado/enviado/entregado restaurando stock solo en pagado.
"""

import json
import logging
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from mercadopago.config import RequestOptions
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import selectinload, sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import get_settings
from app.db.session import Base, get_db
from app.main import (
    ItemOrden,
    Orden,
    Producto,
    Usuario,
    _procesar_pago_mercadopago,
    _reembolsar_pago_no_aplicable,
    app,
    enviar_alerta_evento_pago_admin,
)

ADMIN_TOKEN = "secret-admin-test-token-mp-f1-32ch"
COMPROBANTE_SECRET = "secret-comprobante-mp-f1-32chars!!"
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
        get_settings.cache_clear()


def _seed_orden(
    db_session,
    *,
    estado: str = "pendiente",
    id_pago: str | None = None,
    cantidad: int = 2,
    stock_inicial: int = 10,
    precio: Decimal = Decimal("15000.00"),
) -> tuple[Orden, Producto]:
    prod = Producto(
        nombre=f"Producto MP {uuid.uuid4().hex[:6]}",
        precio=precio,
        stock=stock_inicial,
        activo=True,
    )
    cli = Usuario(
        nombre="Cliente Test",
        email=f"cliente-{uuid.uuid4().hex[:8]}@ejemplo.com",
        telefono="1155550000",
    )
    db_session.add_all([prod, cli])
    db_session.flush()

    orden = Orden(
        total=precio * cantidad,
        tipo_envio="retiro_local",
        costo_envio=Decimal("0.00"),
        estado=estado,
        estado_envio="Enviado" if estado == "enviado" else ("Entregado" if estado == "entregado" else None),
        id_pago=id_pago,
        usuario_id=cli.id,
        items=[
            ItemOrden(
                producto_id=prod.id,
                cantidad=cantidad,
                precio_unitario=precio,
            )
        ],
    )
    db_session.add(orden)
    db_session.commit()
    db_session.refresh(orden)
    db_session.refresh(prod)
    return orden, prod


class TestC1IdempotenciaEstadosPosteriores:
    @pytest.mark.parametrize("estado_actual", ["pagado", "enviado", "entregado", "reembolsado"])
    def test_webhook_approved_duplicado_mismo_payment_id_no_reembolsa_ni_reenvia_emails(
        self, client, db_session, estado_actual
    ):
        orden, prod = _seed_orden(db_session, estado=estado_actual, id_pago="555100")
        stock_antes = prod.stock

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 555100,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_refund_api = MagicMock()
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        fake_sdk.refund.return_value = fake_refund_api
        send_mock = AsyncMock()

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="555100"),
            patch.object(main_module.fm, "send_message", send_mock),
        ):
            r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "555100"}})

        assert r.status_code == 200
        fake_refund_api.create.assert_not_called()
        send_mock.assert_not_called()

        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == estado_actual
        assert db_session.get(Producto, prod.id).stock == stock_antes

    @pytest.mark.parametrize("estado_actual", ["pagado", "enviado", "entregado"])
    def test_webhook_approved_con_otro_payment_id_si_reembolsa_excedente(
        self, client, db_session, estado_actual
    ):
        orden, _ = _seed_orden(db_session, estado=estado_actual, id_pago="555100")

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 555999,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_refund_api = MagicMock()
        fake_refund_api.create.return_value = {"status": 201, "response": {"id": 91}}
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        fake_sdk.refund.return_value = fake_refund_api

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="555999"),
        ):
            r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "555999"}})

        assert r.status_code == 200
        fake_refund_api.create.assert_called_once()
        args, kwargs = fake_refund_api.create.call_args
        assert args[0] == 555999
        req_opts = kwargs.get("request_options")
        assert isinstance(req_opts, RequestOptions)
        assert req_opts.connection_timeout == main_module.MP_REFUND_TIMEOUT_SECONDS
        assert req_opts.custom_headers["x-idempotency-key"] == "auto-refund-555999"

        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == estado_actual
        assert db_session.get(Orden, orden.id).id_pago == "555100"


class TestC2ReembolsoPostgresYReglasAdmin:
    def test_query_reembolso_compilada_en_postgresql_no_usa_left_outer_join_con_for_update(self):
        stmt = (
            select(Orden)
            .options(selectinload(Orden.items))
            .where(Orden.id == 1)
            .with_for_update(of=Orden)
        )
        compiled_sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "LEFT OUTER JOIN" not in compiled_sql.upper()
        assert "FOR UPDATE OF ordenes" in compiled_sql

    def test_reembolso_admin_libera_transaccion_antes_de_llamar_mp_y_pasa_request_options(
        self, db_session_factory, monkeypatch
    ):
        monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", COMPROBANTE_SECRET)
        get_settings.cache_clear()

        with db_session_factory() as seed_db:
            orden, prod = _seed_orden(
                seed_db, estado="pagado", id_pago="987654", cantidad=2, stock_inicial=5
            )
            orden_id, prod_id = orden.id, prod.id

        session_holder: dict[str, object] = {}

        def _override_get_db():
            db = db_session_factory()
            session_holder["db"] = db
            try:
                yield db
            finally:
                db.close()

        tx_state_during_http: list[bool] = []

        def _fake_refund_create(payment_id_arg, refund_object=None, request_options=None):
            tx_state_during_http.append(session_holder["db"].in_transaction())
            assert payment_id_arg == 987654
            assert refund_object == {}
            assert isinstance(request_options, RequestOptions)
            assert request_options.connection_timeout == main_module.MP_REFUND_TIMEOUT_SECONDS
            assert request_options.max_retries == main_module.MP_REFUND_MAX_RETRIES
            assert request_options.custom_headers["x-idempotency-key"] == f"refund-orden-{orden_id}-987654"
            return {"status": 201, "response": {"id": 77}}

        fake_refund_api = MagicMock()
        fake_refund_api.create.side_effect = _fake_refund_create
        fake_sdk = MagicMock()
        fake_sdk.refund.return_value = fake_refund_api

        prev = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = _override_get_db
        try:
            with (
                patch.object(main_module, "mp_sdk", fake_sdk),
                patch.object(main_module.fm, "send_message", AsyncMock()),
            ):
                tc = TestClient(app)
                res = tc.post(f"/api/ordenes/{orden_id}/reembolso", headers=ADMIN_HEADERS)
        finally:
            if prev is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = prev

        assert res.status_code == 200
        assert tx_state_during_http == [False]

        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "reembolsado"
            assert verify_db.get(Producto, prod_id).stock == 7

    @pytest.mark.parametrize(
        ("estado_inicial", "debe_restaurar_stock"),
        [
            ("pagado", True),
            ("enviado", False),
            ("entregado", False),
        ],
    )
    def test_reembolso_admin_en_pagado_enviado_entregado_restaura_stock_solo_en_pagado(
        self, client, db_session, estado_inicial, debe_restaurar_stock
    ):
        orden, prod = _seed_orden(
            db_session,
            estado=estado_inicial,
            id_pago="321654",
            cantidad=3,
            stock_inicial=10,
        )

        fake_refund_api = MagicMock()
        fake_refund_api.create.return_value = {"status": 201, "response": {"id": 12}}
        fake_sdk = MagicMock()
        fake_sdk.refund.return_value = fake_refund_api

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module.fm, "send_message", AsyncMock()),
        ):
            r = client.post(f"/api/ordenes/{orden.id}/reembolso", headers=ADMIN_HEADERS)

        assert r.status_code == 200
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "reembolsado"
        expected_stock = 13 if debe_restaurar_stock else 10
        assert db_session.get(Producto, prod.id).stock == expected_stock

    @pytest.mark.parametrize("estado_invalido", ["pendiente", "cancelado"])
    def test_reembolso_admin_rechaza_409_en_pendiente_o_cancelado(
        self, client, db_session, estado_invalido
    ):
        orden, _ = _seed_orden(db_session, estado=estado_invalido, id_pago="111222")
        r = client.post(f"/api/ordenes/{orden.id}/reembolso", headers=ADMIN_HEADERS)
        assert r.status_code == 409

    def test_reembolsar_pago_no_aplicable_acepta_payment_id_alfanumerico(self):
        fake_refund_api = MagicMock()
        fake_refund_api.create.return_value = {"status": 201, "response": {"id": 3}}
        fake_sdk = MagicMock()
        fake_sdk.refund.return_value = fake_refund_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            res = _reembolsar_pago_no_aplicable("PAY-ALPHA_01", 42)

        assert res.resultado == "refunded"
        assert res.error is False
        args, kwargs = fake_refund_api.create.call_args
        assert args[0] == "PAY-ALPHA_01"
        assert kwargs["request_options"].custom_headers["x-idempotency-key"] == "auto-refund-PAY-ALPHA_01"


class TestC3ValidacionCurrencyLiveModeYAmount:
    @pytest.mark.parametrize("currency_invalida", ["USD", "CLP", "", None])
    def test_webhook_rechaza_currency_id_distinto_de_ars(
        self, client, db_session, caplog, currency_invalida
    ):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 700001,
                "status": "approved",
                "currency_id": currency_invalida,
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_refund_api = MagicMock()
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        fake_sdk.refund.return_value = fake_refund_api

        with (
            caplog.at_level(logging.ERROR, logger="app.main"),
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="700001"),
        ):
            r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "700001"}})

        assert r.status_code == 200
        fake_refund_api.create.assert_not_called()
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pendiente"
        assert any("security.mp_currency_mismatch" in rec.getMessage() for rec in caplog.records)

    def test_webhook_rechaza_live_mode_false_en_produccion(
        self, client, db_session, monkeypatch, caplog
    ):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)
        orig_settings = get_settings()
        monkeypatch.setattr(
            main_module,
            "get_settings",
            lambda: orig_settings.model_copy(update={"environment": "production"}),
        )

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 700002,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": False,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with (
            caplog.at_level(logging.ERROR, logger="app.main"),
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="700002"),
        ):
            r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "700002"}})

        assert r.status_code == 200
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pendiente"
        assert any(
            "security.mp_non_live_payment_in_production" in rec.getMessage()
            for rec in caplog.records
        )

    @pytest.mark.parametrize("raw_amount", [None, 0, -500, "NaN", "invalid", True])
    def test_webhook_maneja_transaction_amount_invalido_sin_503(
        self, client, db_session, caplog, raw_amount
    ):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 700003,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": raw_amount,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with (
            caplog.at_level(logging.ERROR, logger="app.main"),
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="700003"),
        ):
            r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "700003"}})

        assert r.status_code == 200
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pendiente"
        assert any(
            "security.mp_invalid_transaction_amount" in rec.getMessage()
            for rec in caplog.records
        )


class TestC4TimeoutsYRequestOptions:
    def test_sdk_por_defecto_tiene_timeout_acotado(self):
        assert main_module.mp_sdk.request_options.connection_timeout <= 10.0
        assert main_module.mp_sdk.request_options.max_retries <= 1

    def test_webhook_consulta_pago_con_timeout_menor_a_sla_22s(self, db_session):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)
        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 800001,
                "status": "pending",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(db_session, "800001", BackgroundTasks())

        assert res.resultado == "pending"
        args, kwargs = fake_payment_api.get.call_args
        assert args[0] == "800001"
        req_opts = kwargs.get("request_options")
        assert isinstance(req_opts, RequestOptions)
        assert req_opts.connection_timeout == main_module.MP_PAYMENT_TIMEOUT_SECONDS
        assert req_opts.max_retries == main_module.MP_PAYMENT_MAX_RETRIES
        # Peor caso (1 intento + 1 retry) * 6s = 12s < 22s de SLA de Mercado Pago
        assert req_opts.connection_timeout * (req_opts.max_retries + 1) < 22.0

    def test_crear_orden_pasa_request_options_con_timeout_e_idempotency_key(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Monitor 27", precio=Decimal("200000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        fake_pref_api = MagicMock()
        fake_pref_api.create.return_value = {
            "status": 201,
            "response": {
                "id": "PREF-001",
                "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-001",
                "sandbox_init_point": "https://sandbox.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-001",
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-pref-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "comprador@ejemplo.com",
                },
            )

        assert r.status_code == 201
        orden_id = r.json()["id"]
        _, kwargs = fake_pref_api.create.call_args
        req_opts = kwargs.get("request_options")
        assert isinstance(req_opts, RequestOptions)
        assert req_opts.connection_timeout == main_module.MP_PREFERENCE_TIMEOUT_SECONDS
        assert req_opts.max_retries == main_module.MP_PREFERENCE_MAX_RETRIES
        assert req_opts.custom_headers["x-idempotency-key"] == f"pref-orden-{orden_id}"


class TestC5YC7EstadosNoAprobados:
    def test_rejected_mantiene_reserva_y_permite_reintento_approved_exitoso(
        self, client, db_session
    ):
        orden, prod = _seed_orden(
            db_session, estado="pendiente", id_pago=None, cantidad=2, stock_inicial=8
        )

        # 1) Primer intento de tarjeta: rejected
        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 900001,
                "status": "rejected",
                "status_detail": "cc_rejected_bad_filled_security_code",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_refund_api = MagicMock()
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        fake_sdk.refund.return_value = fake_refund_api

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="900001"),
        ):
            r_rej = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": {"id": "900001"}},
            )
        assert r_rej.status_code == 200

        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pendiente"
        assert db_session.get(Producto, prod.id).stock == 8  # NO repuso stock

        # 2) Segundo intento en Checkout Pro: approved con nuevo payment_id
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 900002,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="900002"),
            patch.object(main_module.fm, "send_message", AsyncMock()),
        ):
            r_ok = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": {"id": "900002"}},
            )
        assert r_ok.status_code == 200
        fake_refund_api.create.assert_not_called()

        db_session.expire_all()
        orden_final = db_session.get(Orden, orden.id)
        assert orden_final.estado == "pagado"
        assert orden_final.id_pago == "900002"

    @pytest.mark.parametrize("estado_cancel", ["cancelled", "expired"])
    def test_cancelled_y_expired_cancelan_orden_pendiente_y_restauran_stock(
        self, db_session_factory, estado_cancel
    ):
        with db_session_factory() as seed_db:
            orden, prod = _seed_orden(
                seed_db, estado="pendiente", id_pago=None, cantidad=2, stock_inicial=5
            )
            orden_id, prod_id = orden.id, prod.id

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 910001,
                "status": estado_cancel,
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "910001", BackgroundTasks())

        assert res.resultado == "cancelled"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "cancelado"
            assert verify_db.get(Producto, prod_id).stock == 7

    @pytest.mark.parametrize("estado_previo", ["enviado", "entregado"])
    @pytest.mark.parametrize("mp_status", ["refunded", "charged_back"])
    def test_refunded_y_charged_back_en_enviado_entregado_no_restauran_stock_y_alertan_admin(
        self, db_session_factory, estado_previo, mp_status
    ):
        with db_session_factory() as seed_db:
            orden, prod = _seed_orden(
                seed_db,
                estado=estado_previo,
                id_pago="920001",
                cantidad=2,
                stock_inicial=10,
            )
            orden_id, prod_id, orden_total = orden.id, prod.id, float(orden.total)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 920001,
                "status": mp_status,
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": orden_total,
                "transaction_amount_refunded": orden_total,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "920001", bg)

        assert res.resultado == "refunded"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "reembolsado"
            assert verify_db.get(Producto, prod_id).stock == 10  # NO restaura stock físico
        assert enviar_alerta_evento_pago_admin in [t.func for t in bg.tasks]

    def test_refunded_en_orden_pendiente_es_noop(self, db_session_factory):
        with db_session_factory() as seed_db:
            orden, prod = _seed_orden(
                seed_db, estado="pendiente", id_pago=None, cantidad=2, stock_inicial=10
            )
            orden_id, prod_id, orden_total = orden.id, prod.id, float(orden.total)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 920002,
                "status": "refunded",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": orden_total,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "920002", BackgroundTasks())

        assert res.resultado == "noop"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "pendiente"
            assert verify_db.get(Producto, prod_id).stock == 10

    def test_reembolso_parcial_alerta_admin_sin_restaurar_stock_ni_anular_orden(self, db_session):
        orden, prod = _seed_orden(
            db_session, estado="pagado", id_pago="920003", cantidad=2, stock_inicial=10
        )
        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 920003,
                "status": "refunded",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
                "transaction_amount_refunded": float(orden.total) / 2,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(db_session, "920003", bg)

        assert res.resultado == "partial_refund_alert"
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pagado"
        assert db_session.get(Producto, prod.id).stock == 10
        assert enviar_alerta_evento_pago_admin in [t.func for t in bg.tasks]

    def test_in_mediation_dispara_alerta_admin(self, db_session):
        orden, _ = _seed_orden(db_session, estado="entregado", id_pago="930001")
        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 930001,
                "status": "in_mediation",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(db_session, "930001", bg)

        assert res.resultado == "in_mediation"
        assert enviar_alerta_evento_pago_admin in [t.func for t in bg.tasks]


class TestFase2ResilienciaPreferenciaFirmaYTtl:
    def test_error_4xx_de_mp_en_preferencia_compensa_orden_y_libera_stock_inmediatamente(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Placa Video", precio=Decimal("300000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        fake_pref_api = MagicMock()
        fake_pref_api.create.return_value = {
            "status": 400,
            "response": {"error": "invalid_items", "message": "Bad Request"},
        }
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-4xx-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 2}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "cliente4xx@ejemplo.com",
                },
            )

        assert r.status_code == 502
        db_session.expire_all()
        assert db_session.get(Producto, prod.id).stock == 5
        orden = db_session.scalars(select(Orden).order_by(Orden.id.desc())).first()
        assert orden is not None
        assert orden.estado == "cancelado"

    def test_error_transitorio_503_conserva_orden_y_reintento_misma_key_no_duplica_stock(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Fuente 750W", precio=Decimal("90000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = [
            TimeoutError("MP timeout"),
            {
                "status": 201,
                "response": {
                    "id": "PREF-RETRY-1",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-RETRY-1",
                },
            },
        ]
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        idem_key = f"idem-retry-{uuid.uuid4()}"
        body = {
            "items": [{"producto_id": prod.id, "cantidad": 2}],
            "tipo_envio": "retiro_local",
            "cliente_email": "reintento@ejemplo.com",
        }
        with patch.object(main_module, "mp_sdk", fake_sdk):
            r1 = client.post("/api/ordenes", headers={"Idempotency-Key": idem_key}, json=body)
            assert r1.status_code == 503

            r2 = client.post("/api/ordenes", headers={"Idempotency-Key": idem_key}, json=body)
            assert r2.status_code == 201

        db_session.expire_all()
        assert db_session.get(Producto, prod.id).stock == 3  # Solo descontó una vez (5 - 2)
        ordenes = db_session.scalars(select(Orden)).all()
        assert len(ordenes) == 1
        assert ordenes[0].id == r2.json()["id"]

    def test_preferencia_excluye_ticket_y_atm_y_genera_expiration_date_to_futuro_con_tz(
        self, client, db_session, monkeypatch
    ):
        from datetime import datetime, timedelta, timezone

        prod = Producto(nombre="Gabinete ATX", precio=Decimal("75000.00"), stock=4, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        captured: dict = {}

        def _capture_pref(pref_data, request_options=None):
            captured.update(pref_data)
            return {
                "status": 201,
                "response": {
                    "id": "PREF-OFFLINE-1",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-OFFLINE-1",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-offline-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "offline@ejemplo.com",
                },
            )

        assert r.status_code == 201
        excluded = captured["payment_methods"]["excluded_payment_types"]
        assert {"id": "ticket"} in excluded
        assert {"id": "atm"} in excluded
        exp_dt = datetime.fromisoformat(captured["expiration_date_to"])
        assert exp_dt.tzinfo is not None
        assert exp_dt > datetime.now(timezone.utc) + timedelta(minutes=25)

    def test_cron_ttl_respeta_margen_de_gracia_de_5_minutos(self, db_session_factory, monkeypatch):
        from datetime import datetime, timedelta, timezone

        monkeypatch.setattr(main_module, "SessionLocal", db_session_factory)
        monkeypatch.setattr(main_module, "ORDEN_PENDIENTE_TTL_MINUTOS", 30)
        monkeypatch.setattr(main_module, "ORDEN_PENDIENTE_GRACE_MINUTOS", 5)

        ahora = datetime.now(timezone.utc)
        with db_session_factory() as db:
            orden_en_gracia, prod_g = _seed_orden(db, estado="pendiente", cantidad=1, stock_inicial=5)
            orden_en_gracia.fecha_creacion = ahora - timedelta(minutes=32)

            orden_expirada, prod_e = _seed_orden(db, estado="pendiente", cantidad=2, stock_inicial=5)
            orden_expirada.fecha_creacion = ahora - timedelta(minutes=36)
            db.commit()
            id_gracia, id_prod_g = orden_en_gracia.id, prod_g.id
            id_exp, id_prod_e = orden_expirada.id, prod_e.id

        canceladas = main_module._liberar_ordenes_pendientes_expiradas()
        assert canceladas == 1

        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, id_gracia).estado == "pendiente"
            assert verify_db.get(Producto, id_prod_g).stock == 5
            assert verify_db.get(Orden, id_exp).estado == "cancelado"
            assert verify_db.get(Producto, id_prod_e).stock == 7

    def test_webhook_acepta_data_id_case_insensitive(self, client, db_session):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": "PAY-AbC123",
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden.id),
                "transaction_amount": float(orden.total),
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="pay-abc123"),
            patch.object(main_module.fm, "send_message", AsyncMock()),
        ):
            r = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": {"id": "PAY-AbC123"}},
            )

        assert r.status_code == 200
        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pagado"

    def test_crear_orden_rechaza_init_point_no_oficial_y_respeta_flag_sandbox(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Webcam HD", precio=Decimal("40000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        # 1) init_point fuera de dominio oficial MP -> 502 y no se guarda
        fake_pref_api = MagicMock()
        fake_pref_api.create.return_value = {
            "status": 201,
            "response": {
                "id": "PREF-EVIL",
                "init_point": "https://evil-phishing.example.com/checkout",
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_bad = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-evil-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "evil@ejemplo.com",
                },
            )
        assert r_bad.status_code == 502

        # 2) Por defecto (MERCADOPAGO_USE_SANDBOX=false) usa init_point
        fake_pref_api.create.return_value = {
            "status": 201,
            "response": {
                "id": "PREF-LIVE",
                "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-LIVE",
                "sandbox_init_point": "https://sandbox.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-LIVE",
            },
        }
        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_default = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-def-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "def@ejemplo.com",
                },
            )
        assert r_default.status_code == 201
        assert "www.mercadopago.com.ar" in r_default.json()["init_point"]

        # 3) Con MERCADOPAGO_USE_SANDBOX=true en development usa sandbox_init_point
        monkeypatch.setenv("MERCADOPAGO_USE_SANDBOX", "true")
        get_settings.cache_clear()
        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_sbx = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-sbx-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "sbx@ejemplo.com",
                },
            )
        assert r_sbx.status_code == 201
        assert "sandbox.mercadopago.com.ar" in r_sbx.json()["init_point"]

    def test_validar_secretos_produccion_exige_mp_token_real_y_public_api_https(self, monkeypatch):
        from app.core.config import Settings, validar_secretos_produccion

        monkeypatch.setenv("ADMIN_TOKEN", "A9kLmPqR2sTvWxY4aBcDeFgHiJkLmN01")
        monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", "B9kLmPqR2sTvWxY4aBcDeFgHiJkLmN02")
        monkeypatch.setenv("MERCADOPAGO_WEBHOOK_SECRET", "W8jKnOqS3tUwXzA5bCdEfGhIjKlMnO12")
        monkeypatch.setenv("CORS_ORIGINS", "https://tienda.midominio.com")
        monkeypatch.setenv("ALLOWED_HOSTS", "api.midominio.com")
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")

        cfg_prod = Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost:5433/db",
        )

        # Token TEST- en producción -> RuntimeError
        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "TEST-1234567890-sandbox-token")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        with pytest.raises(RuntimeError, match="TEST-"):
            validar_secretos_produccion(cfg_prod)

        # PUBLIC_API_URL con http o localhost en producción -> RuntimeError
        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-1234567890-real-prod-token")
        monkeypatch.setenv("PUBLIC_API_URL", "http://localhost:8000")
        with pytest.raises(RuntimeError, match="PUBLIC_API_URL"):
            validar_secretos_produccion(cfg_prod)

        # Configuración completa y segura -> OK
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        validar_secretos_produccion(cfg_prod)


class TestFase3RetornoYConstraintsPostgres:
    def test_retorno_pending_redirige_a_pago_exitoso_y_filtra_external_reference_no_numerico(
        self, client
    ):
        # pending con external_reference numérico -> /pago-exitoso?orden=...
        r_pend_ok = client.get(
            "/api/mp/retorno/pending",
            params={"external_reference": "456", "token": "tok123"},
            follow_redirects=False,
        )
        assert r_pend_ok.status_code == 302
        assert r_pend_ok.headers["location"].endswith("/pago-exitoso?orden=456&token=tok123")

        # pending sin external_reference o con valor no numérico -> /mis-compras
        r_pend_bad = client.get(
            "/api/mp/retorno/pending",
            params={"external_reference": "../evil"},
            follow_redirects=False,
        )
        assert r_pend_bad.status_code == 302
        assert r_pend_bad.headers["location"].endswith("/mis-compras")

        # success ignora external_reference no numérico
        r_succ_bad = client.get(
            "/api/mp/retorno/success",
            params={"external_reference": "abc<script>"},
            follow_redirects=False,
        )
        assert r_succ_bad.status_code == 302
        assert r_succ_bad.headers["location"].endswith("/pago-exitoso")

    def test_constraint_check_stock_no_negativo_en_bd(self, db_session):
        from sqlalchemy.exc import IntegrityError

        prod = Producto(nombre="Prod Negativo", precio=Decimal("1000.00"), stock=-1, activo=True)
        db_session.add(prod)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_indice_unico_parcial_ordenes_id_pago_permite_multiples_null_y_bloquea_duplicado(
        self, db_session
    ):
        from sqlalchemy.exc import IntegrityError

        # Múltiples órdenes pendientes con id_pago=None están permitidas
        o1 = Orden(total=Decimal("1000.00"), estado="pendiente", id_pago=None)
        o2 = Orden(total=Decimal("2000.00"), estado="pendiente", id_pago=None)
        db_session.add_all([o1, o2])
        db_session.commit()

        # Dos órdenes con el mismo id_pago no nulo -> IntegrityError
        o3 = Orden(total=Decimal("3000.00"), estado="pagado", id_pago="MP-UNICO-777")
        o4 = Orden(total=Decimal("4000.00"), estado="pagado", id_pago="MP-UNICO-777")
        db_session.add_all([o3, o4])
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_crear_orden_normaliza_email_y_tolera_race_condition_de_usuario(
        self, db_session_factory
    ):
        from sqlalchemy.exc import IntegrityError

        with db_session_factory() as seed_db:
            prod = Producto(nombre="Mouse Wireless", precio=Decimal("25000.00"), stock=10, activo=True)
            seed_db.add(prod)
            seed_db.commit()
            prod_id = prod.id

        # 1) Dos órdenes con el mismo email en distinta capitalización reutilizan un solo Usuario
        payload1 = main_module.OrdenCreate(
            items=[main_module.ItemOrdenCreate(producto_id=prod_id, cantidad=1)],
            tipo_envio="retiro_local",
            cliente_nombre="Ana",
            cliente_apellido="Lopez",
            cliente_email="Ana.Lopez@Ejemplo.COM",
        )
        payload2 = main_module.OrdenCreate(
            items=[main_module.ItemOrdenCreate(producto_id=prod_id, cantidad=1)],
            tipo_envio="retiro_local",
            cliente_nombre="Ana",
            cliente_apellido="Lopez",
            cliente_email="ana.lopez@ejemplo.com",
        )
        with db_session_factory() as db1:
            o1 = main_module.crear_orden_con_reserva(db1, payload1, f"idem-u1-{uuid.uuid4()}")
        with db_session_factory() as db2:
            o2 = main_module.crear_orden_con_reserva(db2, payload2, f"idem-u2-{uuid.uuid4()}")

        assert o1.usuario_id == o2.usuario_id
        with db_session_factory() as verify_db:
            usuarios = verify_db.scalars(select(Usuario)).all()
            assert len(usuarios) == 1
            assert usuarios[0].email == "ana.lopez@ejemplo.com"

        # 2) Race condition: IntegrityError en flush de Usuario se recupera mediante SAVEPOINT
        with db_session_factory() as db_race:
            existente = Usuario(nombre="Carrera", email="carrera@ejemplo.com", telefono="111")
            db_race.add(existente)
            db_race.commit()
            existente_id = existente.id

        payload_race = main_module.OrdenCreate(
            items=[main_module.ItemOrdenCreate(producto_id=prod_id, cantidad=1)],
            tipo_envio="retiro_local",
            cliente_nombre="Carrera",
            cliente_email="CARRERA@EJEMPLO.COM",
        )
        with db_session_factory() as db_sim:
            orig_scalars = db_sim.scalars
            estado_llamada = {"primer_usuario_miss": True}

            def _scalars_con_carrera(stmt, *args, **kwargs):
                sql_txt = str(stmt)
                if "FROM usuarios" in sql_txt and estado_llamada["primer_usuario_miss"]:
                    estado_llamada["primer_usuario_miss"] = False
                    fake_res = MagicMock()
                    fake_res.first.return_value = None
                    return fake_res
                return orig_scalars(stmt, *args, **kwargs)

            with patch.object(db_sim, "scalars", side_effect=_scalars_con_carrera):
                o_race = main_module.crear_orden_con_reserva(
                    db_sim, payload_race, f"idem-race-{uuid.uuid4()}"
                )

        assert o_race.usuario_id == existente_id

    def test_actualizar_stock_admin_funciona_con_for_update(self, client, db_session):
        prod = Producto(nombre="SSD 2TB", precio=Decimal("120000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        r = client.patch(
            f"/api/productos/{prod.id}/stock",
            data={"stock": "12"},
            headers=ADMIN_HEADERS,
        )
        assert r.status_code == 200
        assert r.json()["stock"] == 12


class TestFase4HardeningAuditoriaYRetornoEfimero:
    @pytest.mark.parametrize("bad_data", ["texto-invalido", 12345, [1, 2, 3], True])
    def test_webhook_tolera_body_data_no_dict_sin_500(self, client, bad_data):
        with patch.object(main_module, "_validar_firma_webhook", return_value="123"):
            r = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": bad_data},
            )
        assert r.status_code == 200

    def test_crear_orden_sin_email_no_envia_email_hardcodeado_de_prueba(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Cable HDMI", precio=Decimal("8000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        captured: dict = {}

        def _capture_pref(pref_data, request_options=None):
            captured.update(pref_data)
            return {
                "status": 201,
                "response": {
                    "id": "PREF-NOEMAIL",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-NOEMAIL",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-noemail-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                },
            )

        assert r.status_code == 201
        payer = captured.get("payer") or {}
        assert payer.get("email") != "clientedeprueba@gmail.com"
        assert "email" not in payer

    def test_webhook_deduplica_por_x_request_id_en_tabla_webhook_eventos_y_no_registra_503(
        self, client, db_session
    ):
        orden, _ = _seed_orden(db_session, estado="pendiente", id_pago=None)

        fake_payment_api = MagicMock()
        # 1er intento falla temporalmente (503) -> NO debe guardarse en webhook_eventos
        # 2do intento aprueba -> SÍ se guarda en webhook_eventos
        # 3er intento con mismo x-request-id -> se corta antes de llamar a MP API
        fake_payment_api.get.side_effect = [
            TimeoutError("timeout transitorio MP"),
            {
                "status": 200,
                "response": {
                    "id": 950001,
                    "status": "approved",
                    "currency_id": "ARS",
                    "live_mode": True,
                    "external_reference": str(orden.id),
                    "transaction_amount": float(orden.total),
                },
            },
        ]
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api

        req_id = f"req-dedup-{uuid.uuid4()}"
        payload = {"type": "payment", "action": "payment.created", "data": {"id": "950001"}}
        headers = {"x-request-id": req_id}

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="950001"),
            patch.object(main_module.fm, "send_message", AsyncMock()),
        ):
            r1 = client.post("/webhook/mercadopago", headers=headers, json=payload)
            assert r1.status_code == 503

            r2 = client.post("/webhook/mercadopago", headers=headers, json=payload)
            assert r2.status_code == 200

            r3 = client.post("/webhook/mercadopago", headers=headers, json=payload)
            assert r3.status_code == 200

        # Solo 2 llamadas reales a MP (fallo + éxito); el 3ro fue cortado por webhook_eventos
        assert fake_payment_api.get.call_count == 2

        db_session.expire_all()
        assert db_session.get(Orden, orden.id).estado == "pagado"
        ev = db_session.scalars(
            select(main_module.WebhookEvento).where(main_module.WebhookEvento.request_id == req_id)
        ).first()
        assert ev is not None
        assert ev.payment_id == "950001"
        assert ev.payment_status == "approved"
        assert ev.resultado == "ok"

    def test_token_retorno_efimero_sirve_para_estado_pago_pero_no_descarga_pdf_y_expira(
        self, client, db_session
    ):
        from app.comprobante_pdf import generar_retorno_token, validar_retorno_token

        orden, _ = _seed_orden(db_session, estado="pagado", id_pago="960001")
        rt = generar_retorno_token(orden.id)

        # Aceptado en GET /estado-pago
        r_estado = client.get(
            f"/api/ordenes/{orden.id}/estado-pago",
            headers={"X-Comprobante-Token": rt},
        )
        assert r_estado.status_code == 200
        assert r_estado.json()["estado"] == "pagado"

        # Rechazado en GET /comprobante.pdf (no da acceso al PDF permanente)
        r_pdf = client.get(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            headers={"X-Comprobante-Token": rt},
        )
        assert r_pdf.status_code == 403

        # Rechazado para otra orden y tras expirar TTL
        assert validar_retorno_token(orden.id + 1, rt) is False
        rt_expirado = generar_retorno_token(orden.id, ttl_seconds=10, now_ts=1_000_000)
        assert validar_retorno_token(orden.id, rt_expirado, now_ts=1_000_005) is True
        assert validar_retorno_token(orden.id, rt_expirado, now_ts=1_000_020) is False


class TestQualityScoreYCheckoutUx:
    def test_preferencia_items_completos_shipments_y_statement_descriptor(
        self, client, db_session, monkeypatch
    ):
        cat_nb = main_module.Categoria(nombre="Notebooks", orden=1)
        db_session.add(cat_nb)
        db_session.flush()

        prod_con_meta = Producto(
            nombre="Notebook Pro 16",
            descripcion="Notebook aluminio 16GB RAM SSD 1TB",
            precio=Decimal("500000.00"),
            stock=5,
            activo=True,
            categoria_id=cat_nb.id,
        )
        prod_minimo = Producto(
            nombre="Adaptador USB-C",
            descripcion=None,
            precio=Decimal("12000.00"),
            stock=5,
            activo=True,
        )
        db_session.add_all([prod_con_meta, prod_minimo])
        db_session.flush()

        db_session.add_all([
            main_module.ProductoImagen(producto_id=prod_con_meta.id, url="/static/images/nb16.webp", orden=0),
            main_module.ProductoImagen(producto_id=prod_minimo.id, url="http://localhost:8000/inseguro.png", orden=0),
        ])
        db_session.commit()

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        monkeypatch.setattr(
            main_module,
            "cotizar_envio",
            AsyncMock(return_value={"tarifaConIva": 6500.0, "diasEntrega": 3, "estado": "ok"}),
        )
        get_settings.cache_clear()

        captured: dict = {}

        def _capture_pref(pref_data, request_options=None):
            captured.update(pref_data)
            return {
                "status": 201,
                "response": {
                    "id": "PREF-QS-1",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-QS-1",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        import json

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-qs-{uuid.uuid4()}"},
                json={
                    "items": [
                        {"producto_id": prod_con_meta.id, "cantidad": 1},
                        {"producto_id": prod_minimo.id, "cantidad": 2},
                    ],
                    "tipo_envio": "envio_domicilio",
                    "direccion_envio": json.dumps({
                        "calle": "Av. Corrientes",
                        "numero": "S/N",
                        "codigo_postal": "1043",
                        "localidad": "CABA",
                        "provincia": "Buenos Aires",
                    }),
                    "cliente_nombre": "María",
                    "cliente_apellido": "Gómez",
                    "cliente_email": "maria@ejemplo.com",
                    "cliente_telefono": "+54 9 11 5555-1234",
                    "cliente_dni": "20-35123456-7",
                },
            )

        assert r.status_code == 201
        orden_id = r.json()["id"]

        # M-1: statement_descriptor
        assert captured["statement_descriptor"] == "ELECTROSTORE"

        # H-1: envío en shipments (NO dentro de items)
        assert captured["shipments"] == {"cost": 6500.0, "mode": "not_specified"}
        assert len(captured["items"]) == 2
        items_by_id = {it["id"]: it for it in captured["items"]}

        it_nb = items_by_id[str(prod_con_meta.id)]
        assert it_nb["description"] == "Notebook aluminio 16GB RAM SSD 1TB"
        assert it_nb["category_id"] == "computing"
        assert it_nb["picture_url"] == "https://api.electrostore.com/static/images/nb16.webp"

        it_min = items_by_id[str(prod_minimo.id)]
        assert it_min["description"] == "Adaptador USB-C"
        assert it_min["category_id"] == "electronics"
        assert "picture_url" not in it_min

        # H-2: payer identification (CUIT 11 dígitos), phone con area_code, address sin street_number=0
        payer = captured["payer"]
        assert payer["identification"] == {"type": "CUIT", "number": "20351234567"}
        assert payer["phone"] == {"area_code": "11", "number": "55551234"}
        assert payer["address"] == {"zip_code": "1043", "street_name": "Av. Corrientes"}
        assert "street_number" not in payer["address"]

        # Consistencia de total con envío (500000 + 2*12000 + 6500 = 530500)
        db_session.expire_all()
        orden_db = db_session.get(Orden, orden_id)
        assert orden_db.total == Decimal("530500.00")

    def test_retiro_local_envia_payer_identification_dni_y_sin_shipments(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Auriculares BT", precio=Decimal("35000.00"), stock=3, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        captured: dict = {}

        def _capture_pref(pref_data, request_options=None):
            captured.update(pref_data)
            return {
                "status": 201,
                "response": {
                    "id": "PREF-RETIRO-1",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-RETIRO-1",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-retiro-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_nombre": "Lucas",
                    "cliente_apellido": "Diaz",
                    "cliente_email": "lucas@ejemplo.com",
                    "cliente_telefono": "41234567",
                    "cliente_dni": "35.123.456",
                },
            )

        assert r.status_code == 201
        assert "shipments" not in captured
        assert captured["payer"]["identification"] == {"type": "DNI", "number": "35123456"}
        # Teléfono ambiguo de 8 dígitos -> solo number, sin inventar area_code
        assert captured["payer"]["phone"] == {"number": "41234567"}

    @pytest.mark.parametrize(
        ("telefono_in", "esperado"),
        [
            ("+54 9 11 5555-1234", {"area_code": "11", "number": "55551234"}),
            ("0381 15 412-3456", {"area_code": "381", "number": "4123456"}),
            ("3514123456", {"area_code": "351", "number": "4123456"}),
            ("2221412345", {"area_code": "2221", "number": "412345"}),
            ("011-15-6789-0123", {"area_code": "11", "number": "67890123"}),
            ("41234567", {"number": "41234567"}),
            ("", None),
        ],
    )
    def test_parsear_telefono_argentino_mp(self, telefono_in, esperado):
        assert main_module._parsear_telefono_argentino_mp(telefono_in) == esperado

    def test_retorno_failure_redirige_a_checkout_con_query_pago_rechazado(self, client):
        r = client.get("/api/mp/retorno/failure", follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"].endswith("/checkout?pago=rechazado")


class TestP2WebhookSlaYBinaryModeYGuardiaReembolso:
    def test_webhook_difiere_generacion_pdf_a_background_tasks(self, db_session_factory):
        with db_session_factory() as seed_db:
            orden, _ = _seed_orden(seed_db, estado="pendiente", id_pago=None)
            orden_id, orden_total = orden.id, float(orden.total)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 970001,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": orden_total,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        pdf_mock = MagicMock(return_value=b"%PDF-1.4-fake")
        bg = BackgroundTasks()

        with (
            db_session_factory() as wh_db,
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "generar_comprobante_pdf_bytes", pdf_mock),
        ):
            res = _procesar_pago_mercadopago(wh_db, "970001", bg)

        assert res.resultado == "ok"
        # H-3: el PDF NO se genera de forma síncrona dentro del camino crítico del webhook
        pdf_mock.assert_not_called()
        assert main_module.generar_y_enviar_comprobante_background in [t.func for t in bg.tasks]

    def test_webhook_difiere_auto_reembolso_a_background_y_alerta_admin_si_falla(
        self, db_session_factory
    ):
        import asyncio

        with db_session_factory() as seed_db:
            orden, _ = _seed_orden(seed_db, estado="cancelado", id_pago=None)
            orden_id, orden_total = orden.id, float(orden.total)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 970002,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": orden_total,
            },
        }
        fake_refund_api = MagicMock()
        fake_refund_api.create.return_value = {"status": 500, "response": {"error": "mp_down"}}
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        fake_sdk.refund.return_value = fake_refund_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "970002", bg)

        # H-3: responde inmediatamente sin bloquear el webhook esperando refund().create
        assert res.resultado == "refund_scheduled"
        assert res.error is False
        fake_refund_api.create.assert_not_called()
        refund_tasks = [
            t for t in bg.tasks if t.func is main_module._ejecutar_reembolso_no_aplicable_background
        ]
        assert len(refund_tasks) == 1

        # Al ejecutarse la tarea en background y fallar MP, alerta al admin
        alerta_mock = AsyncMock()
        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "enviar_alerta_evento_pago_admin", alerta_mock),
        ):
            asyncio.run(refund_tasks[0]())

        fake_refund_api.create.assert_called_once()
        alerta_mock.assert_awaited_once()
        assert alerta_mock.call_args.args[2] == "auto_refund_failed"

    def test_preferencia_configura_binary_mode_true_por_defecto_y_permite_override(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Teclado Compacto", precio=Decimal("45000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        monkeypatch.delenv("MERCADOPAGO_BINARY_MODE", raising=False)
        get_settings.cache_clear()

        captured: list[dict] = []

        def _capture_pref(pref_data, request_options=None):
            captured.append(dict(pref_data))
            return {
                "status": 201,
                "response": {
                    "id": f"PREF-BIN-{len(captured)}",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-BIN",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r1 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-bin1-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "bin1@ejemplo.com",
                },
            )
            assert r1.status_code == 201

            monkeypatch.setenv("MERCADOPAGO_BINARY_MODE", "false")
            get_settings.cache_clear()
            r2 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-bin2-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "bin2@ejemplo.com",
                },
            )
            assert r2.status_code == 201

        assert captured[0]["binary_mode"] is True
        assert captured[1]["binary_mode"] is False

    def test_reembolso_admin_marca_en_proceso_rechaza_409_concurrente_y_revierte_si_falla_mp(
        self, client, db_session
    ):
        # 1) Si la orden ya está en reembolso_en_proceso -> 409 sin llamar a MP
        orden_en_curso, _ = _seed_orden(
            db_session, estado="reembolso_en_proceso", id_pago="980001"
        )
        fake_refund_api = MagicMock()
        fake_sdk = MagicMock()
        fake_sdk.refund.return_value = fake_refund_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_409 = client.post(
                f"/api/ordenes/{orden_en_curso.id}/reembolso",
                headers=ADMIN_HEADERS,
            )
        assert r_409.status_code == 409
        fake_refund_api.create.assert_not_called()

        # 2) Si MP rechaza (502) durante el reembolso -> revierte estado y estado_envio originales
        orden_env, prod_env = _seed_orden(
            db_session, estado="enviado", id_pago="980002", cantidad=2, stock_inicial=5
        )
        estado_en_vuelo: list[str] = []

        def _fail_refund(pid, refund_object=None, request_options=None):
            assert refund_object == {}
            db_session.expire_all()
            estado_en_vuelo.append(db_session.get(Orden, orden_env.id).estado)
            return {"status": 400, "response": {"error": "insufficient_funds"}}

        fake_refund_api.create.side_effect = _fail_refund
        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_502 = client.post(
                f"/api/ordenes/{orden_env.id}/reembolso",
                headers=ADMIN_HEADERS,
            )
        assert r_502.status_code == 502
        assert estado_en_vuelo == ["reembolso_en_proceso"]

        db_session.expire_all()
        orden_revertida = db_session.get(Orden, orden_env.id)
        assert orden_revertida.estado == "enviado"
        assert orden_revertida.estado_envio == "Enviado"
        assert db_session.get(Producto, prod_env.id).stock == 5

        # 3) Webhook approved duplicado durante reembolso_en_proceso -> idempotente, no auto-reembolsa
        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 980001,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_en_curso.id),
                "transaction_amount": float(orden_en_curso.total),
            },
        }
        fake_sdk.payment.return_value = fake_payment_api
        fake_refund_api.reset_mock()
        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "_validar_firma_webhook", return_value="980001"),
        ):
            r_wh = client.post(
                "/webhook/mercadopago",
                json={"type": "payment", "data": {"id": "980001"}},
            )
        assert r_wh.status_code == 200
        fake_refund_api.create.assert_not_called()


class TestP3SdkDinamicoUrlCompartidaYRetencionWebhooks:
    def test_obtener_mp_sdk_refleja_rotacion_de_token_desde_settings(self, monkeypatch):
        orig_sdk = main_module.mp_sdk
        orig_default = main_module._mp_sdk_default_instance
        orig_cached = main_module._mp_sdk_cached_token
        try:
            # Alinear referencias para ejercitar rotación real
            main_module.mp_sdk = main_module._mp_sdk_default_instance
            monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-rotado-111")
            get_settings.cache_clear()
            sdk_1 = main_module._obtener_mp_sdk()
            assert sdk_1.request_options.access_token == "APP_USR-rotado-111"

            monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "APP_USR-rotado-222")
            get_settings.cache_clear()
            sdk_2 = main_module._obtener_mp_sdk()
            assert sdk_2.request_options.access_token == "APP_USR-rotado-222"
            assert sdk_2 is not sdk_1
        finally:
            main_module.mp_sdk = orig_sdk
            main_module._mp_sdk_default_instance = orig_default
            main_module._mp_sdk_cached_token = orig_cached
            get_settings.cache_clear()

    @pytest.mark.parametrize(
        ("url", "esperado"),
        [
            ("https://api.electrostore.com", True),
            ("https://mi-tienda.com.ar/api", True),
            ("http://api.electrostore.com", False),
            ("https://localhost:8000", False),
            ("https://127.0.0.1", False),
            ("https://[::1]:8000", False),
            ("https://backend.local", False),
            ("https://user:pass@api.electrostore.com", False),
            ("https://api.electrostore.com\r\n", False),
            ("", False),
        ],
    )
    def test_es_public_api_url_valida_consistente(self, url, esperado):
        from app.core.config import es_public_api_url_valida

        assert es_public_api_url_valida(url) is esperado

    def test_crear_orden_rechaza_public_api_url_local_e_ipv6_loopback(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Hub USB", precio=Decimal("15000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setenv("MERCADOPAGO_ACCESS_TOKEN", "TEST-token-local-check")
        for bad_url in ("https://backend.local", "https://[::1]"):
            monkeypatch.setenv("PUBLIC_API_URL", bad_url)
            get_settings.cache_clear()
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-badurl-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "url@ejemplo.com",
                },
            )
            assert r.status_code == 500

    def test_depurar_webhook_eventos_antiguos_elimina_solo_expirados(
        self, db_session_factory, monkeypatch
    ):
        from datetime import datetime, timedelta, timezone

        monkeypatch.setattr(main_module, "SessionLocal", db_session_factory)
        ahora = datetime.now(timezone.utc)
        with db_session_factory() as db:
            ev_viejo = main_module.WebhookEvento(
                request_id="req-old-95d",
                payment_id="1001",
                resultado="ok",
                recibido_en=ahora - timedelta(days=95),
            )
            ev_reciente = main_module.WebhookEvento(
                request_id="req-new-10d",
                payment_id="1002",
                resultado="ok",
                recibido_en=ahora - timedelta(days=10),
            )
            db.add_all([ev_viejo, ev_reciente])
            db.commit()

        eliminados = main_module._depurar_webhook_eventos_antiguos(dias=90)
        assert eliminados == 1

        with db_session_factory() as verify_db:
            restantes = verify_db.scalars(select(main_module.WebhookEvento)).all()
            assert [e.request_id for e in restantes] == ["req-new-10d"]


class TestPulidoFinalAuditoria:
    @pytest.mark.parametrize("mp_status", ["refunded", "charged_back"])
    def test_webhook_recupera_orden_interrumpida_en_reembolso_en_proceso_y_alerta_admin(
        self, db_session_factory, mp_status
    ):
        with db_session_factory() as seed_db:
            orden, prod = _seed_orden(
                seed_db,
                estado="reembolso_en_proceso",
                id_pago="995001",
                cantidad=2,
                stock_inicial=10,
            )
            orden_id, prod_id, orden_total = orden.id, prod.id, float(orden.total)

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 995001,
                "status": mp_status,
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": orden_total,
                "transaction_amount_refunded": orden_total,
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "995001", bg)

        assert res.resultado == "refunded"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "reembolsado"
            assert verify_db.get(Producto, prod_id).stock == 10  # NO restaura stock automáticamente

        alerta_tasks = [t for t in bg.tasks if t.func is enviar_alerta_evento_pago_admin]
        assert len(alerta_tasks) == 1
        assert alerta_tasks[0].args[2] == f"{mp_status}_recovered"
        assert "reembolso_en_proceso" in alerta_tasks[0].args[3]

    def test_preferencia_respeta_flag_mercadopago_send_notification_url(
        self, client, db_session, monkeypatch
    ):
        prod = Producto(nombre="Cargador GaN", precio=Decimal("28000.00"), stock=5, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        captured: list[dict] = []

        def _capture_pref(pref_data, request_options=None):
            captured.append(dict(pref_data))
            return {
                "status": 201,
                "response": {
                    "id": f"PREF-NURL-{len(captured)}",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-NURL",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api

        with patch.object(main_module, "mp_sdk", fake_sdk):
            monkeypatch.delenv("MERCADOPAGO_SEND_NOTIFICATION_URL", raising=False)
            get_settings.cache_clear()
            r1 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-nurl1-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "nurl1@ejemplo.com",
                },
            )
            assert r1.status_code == 201

            monkeypatch.setenv("MERCADOPAGO_SEND_NOTIFICATION_URL", "false")
            get_settings.cache_clear()
            r2 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-nurl2-{uuid.uuid4()}"},
                json={
                    "items": [{"producto_id": prod.id, "cantidad": 1}],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "nurl2@ejemplo.com",
                },
            )
            assert r2.status_code == 201

        assert "notification_url" in captured[0]
        assert captured[0]["notification_url"].endswith("/webhook/mercadopago?source_news=webhooks")
        assert "notification_url" not in captured[1]


class TestEnvioGratisYCuotasGlobalesMp:
    def test_carrito_100_porciento_envio_gratis_no_cobra_ni_envia_shipments(
        self, client, db_session, monkeypatch
    ):
        prod1 = Producto(
            nombre="Notebook Pro",
            precio=Decimal("420000.00"),
            stock=5,
            activo=True,
            envio_gratis=True,
        )
        prod2 = Producto(
            nombre="Mouse Wireless",
            precio=Decimal("30000.00"),
            stock=5,
            activo=True,
            envio_gratis=True,
        )
        db_session.add_all([prod1, prod2])
        db_session.commit()
        db_session.refresh(prod1)
        db_session.refresh(prod2)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        captured: list[dict] = []

        def _capture_pref(pref_data, request_options=None):
            captured.append(dict(pref_data))
            return {
                "status": 201,
                "response": {
                    "id": "PREF-FREE-SHIP",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-FREE-SHIP",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api
        cotizar_mock = AsyncMock(return_value={"tarifaConIva": 5600})

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "cotizar_envio", cotizar_mock),
        ):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-free-ship-{uuid.uuid4()}"},
                json={
                    "items": [
                        {"producto_id": prod1.id, "cantidad": 1},
                        {"producto_id": prod2.id, "cantidad": 1},
                    ],
                    "tipo_envio": "envio_domicilio",
                    "direccion_envio": json.dumps(
                        {"calle": "Av. Corrientes", "numero": "1234", "codigo_postal": "1425"}
                    ),
                    "cliente_email": "freeship@ejemplo.com",
                },
            )

        assert r.status_code == 201
        cotizar_mock.assert_not_awaited()
        orden_id = r.json()["id"]
        db_session.expire_all()
        orden = db_session.get(Orden, orden_id)
        assert orden is not None
        assert orden.costo_envio == Decimal("0.00")
        assert orden.total == Decimal("450000.00")
        assert len(captured) == 1
        assert "shipments" not in captured[0]

    def test_carrito_mixto_cobra_envio_y_envia_shipments_a_mp(
        self, client, db_session, monkeypatch
    ):
        prod_gratis = Producto(
            nombre="Notebook Pro",
            precio=Decimal("420000.00"),
            stock=5,
            activo=True,
            envio_gratis=True,
        )
        prod_pago = Producto(
            nombre="Cable USB-C",
            precio=Decimal("10000.00"),
            stock=5,
            activo=True,
            envio_gratis=False,
        )
        db_session.add_all([prod_gratis, prod_pago])
        db_session.commit()
        db_session.refresh(prod_gratis)
        db_session.refresh(prod_pago)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-123")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()

        captured: list[dict] = []

        def _capture_pref(pref_data, request_options=None):
            captured.append(dict(pref_data))
            return {
                "status": 201,
                "response": {
                    "id": "PREF-MIX-SHIP",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-MIX-SHIP",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api
        cotizar_mock = AsyncMock(return_value={"tarifaConIva": 5600})

        with (
            patch.object(main_module, "mp_sdk", fake_sdk),
            patch.object(main_module, "cotizar_envio", cotizar_mock),
        ):
            r = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-mix-ship-{uuid.uuid4()}"},
                json={
                    "items": [
                        {"producto_id": prod_gratis.id, "cantidad": 1},
                        {"producto_id": prod_pago.id, "cantidad": 1},
                    ],
                    "tipo_envio": "envio_domicilio",
                    "direccion_envio": json.dumps(
                        {"calle": "Av. Corrientes", "numero": "1234", "codigo_postal": "1425"}
                    ),
                    "cliente_email": "mixship@ejemplo.com",
                },
            )

        assert r.status_code == 201
        cotizar_mock.assert_awaited_once()
        orden_id = r.json()["id"]
        db_session.expire_all()
        orden = db_session.get(Orden, orden_id)
        assert orden is not None
        assert orden.costo_envio == Decimal("5600.00")
        assert orden.total == Decimal("435600.00")
        assert len(captured) == 1
        assert captured[0]["shipments"] == {"cost": 5600.0, "mode": "not_specified"}

    def test_config_cuotas_sin_interes_validacion_y_endpoint_publico(self, client, monkeypatch):
        from pydantic import ValidationError
        from app.core.config import Settings

        # Valores permitidos: {0, 3, 6, 9, 12}
        for valido in (0, 3, 6, 9, 12):
            cfg = Settings(
                database_url="postgresql://user:pass@localhost:5432/db",
                mercadopago_cuotas_sin_interes=valido,
            )
            assert cfg.mercadopago_cuotas_sin_interes == valido

        # Valores no permitidos son rechazados
        for invalido in (-1, 1, 5, 18):
            with pytest.raises(ValidationError):
                Settings(
                    database_url="postgresql://user:pass@localhost:5432/db",
                    mercadopago_cuotas_sin_interes=invalido,
                )

        # Endpoint público refleja default 0 y override por entorno
        monkeypatch.delenv("MERCADOPAGO_CUOTAS_SIN_INTERES", raising=False)
        get_settings.cache_clear()
        r_default = client.get("/api/config/publica")
        assert r_default.status_code == 200
        assert r_default.json() == {"mp_cuotas_sin_interes": 0}

        monkeypatch.setenv("MERCADOPAGO_CUOTAS_SIN_INTERES", "6")
        get_settings.cache_clear()
        r_override = client.get("/api/config/publica")
        assert r_override.status_code == 200
        assert r_override.json() == {"mp_cuotas_sin_interes": 6}
        get_settings.cache_clear()


class TestValidacionShippingCouponYRefundBody:
    def _seed_orden_con_envio(
        self,
        db_session,
        *,
        precio_prod: Decimal = Decimal("420000.00"),
        costo_envio: Decimal = Decimal("5600.00"),
    ) -> Orden:
        prod = Producto(nombre="Monitor Gamer 240Hz", precio=precio_prod, stock=5, activo=True)
        db_session.add(prod)
        db_session.flush()
        orden = Orden(
            total=precio_prod + costo_envio,
            estado="pendiente",
            tipo_envio="envio_domicilio",
            costo_envio=costo_envio,
            direccion_envio='{"codigo_postal":"1425","calle":"Corrientes","numero":"1234"}',
            idempotency_key=f"idem-ship-{uuid.uuid4()}",
        )
        orden.items.append(
            ItemOrden(producto_id=prod.id, cantidad=1, precio_unitario=precio_prod)
        )
        db_session.add(orden)
        db_session.commit()
        db_session.refresh(orden)
        return orden

    def test_pago_aprobado_con_shipping_amount_separado_y_cuotas_confirma_orden(
        self, db_session_factory
    ):
        with db_session_factory() as seed_db:
            orden_id = self._seed_orden_con_envio(seed_db).id

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 197457591662,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": 420000,
                "shipping_amount": 5600,
                "coupon_amount": 0,
                "transaction_details": {"total_paid_amount": 509400.64},
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "197457591662", bg)

        assert res.resultado == "ok"
        assert res.error is False
        assert not any(
            t.func is main_module._ejecutar_reembolso_no_aplicable_background
            for t in bg.tasks
        )
        with db_session_factory() as verify_db:
            orden = verify_db.get(Orden, orden_id)
            assert orden.estado == "pagado"
            assert orden.id_pago == "197457591662"

    def test_pago_aprobado_con_shipping_amount_y_cupon_promocional_mp_confirma_orden(
        self, db_session_factory
    ):
        with db_session_factory() as seed_db:
            orden_id = self._seed_orden_con_envio(seed_db).id

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 197457591663,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": 420000,
                "shipping_amount": 5600,
                "coupon_amount": 10000,
                "transaction_details": {"total_paid_amount": 415600},
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "197457591663", bg)

        assert res.resultado == "ok"
        with db_session_factory() as verify_db:
            orden = verify_db.get(Orden, orden_id)
            assert orden.estado == "pagado"
            assert orden.id_pago == "197457591663"

    @pytest.mark.parametrize(
        "tx_amount,ship_amount,coupon_amount,total_paid",
        [
            # Subpago de productos
            (410000, 5600, 0, 415600),
            # Subpago de envío
            (420000, 2000, 0, 422000),
            # Guarda anti-doble-conteo: sin cupón suficiente, total_paid_amount < orden.total
            (420000, 5600, 0, 420000),
            # Cupón insuficiente para cubrir diferencia
            (420000, 5600, 2000, 420000),
        ],
    )
    def test_pago_insuficiente_o_doble_conteo_rechaza_y_loguea_montos(
        self, db_session_factory, caplog, tx_amount, ship_amount, coupon_amount, total_paid
    ):
        with db_session_factory() as seed_db:
            orden_id = self._seed_orden_con_envio(seed_db).id

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 197457591664,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": tx_amount,
                "shipping_amount": ship_amount,
                "coupon_amount": coupon_amount,
                "transaction_details": {"total_paid_amount": total_paid},
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with (
            caplog.at_level(logging.WARNING),
            db_session_factory() as wh_db,
            patch.object(main_module, "mp_sdk", fake_sdk),
        ):
            res = _procesar_pago_mercadopago(wh_db, "197457591664", bg)

        assert res.resultado == "refund_scheduled"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "pendiente"
        assert any("payment.amount_insufficient" in rec.message for rec in caplog.records)
        assert any(f"orden_total=425600.00" in rec.message for rec in caplog.records)

    @pytest.mark.parametrize("ship_amount", [0, 5600])
    def test_pago_donde_transaction_amount_ya_incluye_envio_confirma_sin_duplicar(
        self, db_session_factory, ship_amount
    ):
        with db_session_factory() as seed_db:
            orden_id = self._seed_orden_con_envio(seed_db).id

        fake_payment_api = MagicMock()
        fake_payment_api.get.return_value = {
            "status": 200,
            "response": {
                "id": 197457591665,
                "status": "approved",
                "currency_id": "ARS",
                "live_mode": True,
                "external_reference": str(orden_id),
                "transaction_amount": 425600,
                "shipping_amount": ship_amount,
                "coupon_amount": 0,
                "transaction_details": {"total_paid_amount": 425600},
            },
        }
        fake_sdk = MagicMock()
        fake_sdk.payment.return_value = fake_payment_api
        bg = BackgroundTasks()

        with db_session_factory() as wh_db, patch.object(main_module, "mp_sdk", fake_sdk):
            res = _procesar_pago_mercadopago(wh_db, "197457591665", bg)

        assert res.resultado == "ok"
        with db_session_factory() as verify_db:
            assert verify_db.get(Orden, orden_id).estado == "pagado"

    def test_reembolso_automatico_envia_body_json_vacio_y_loguea_error_detallado_en_alerta(
        self, caplog
    ):
        import asyncio
        import mercadopago

        # 1) Verificar contra el SDK real (3.7.0) con HttpClient mockeado que se envía data="{}"
        real_sdk = mercadopago.SDK("APP_USR-test-token")
        fake_http = MagicMock()
        fake_http.post.return_value = {
            "status": 400,
            "response": {
                "error": "bad_request",
                "message": "The payment cannot be refunded",
                "cause": [{"code": 2017, "description": "insufficient_money_for_refund"}],
            },
        }
        real_refund_resource = real_sdk.refund()
        real_refund_resource._MPBase__http_client = fake_http
        wrapped_sdk = MagicMock()
        wrapped_sdk.refund.return_value = real_refund_resource

        alerta_mock = AsyncMock()
        with (
            caplog.at_level(logging.ERROR),
            patch.object(main_module, "mp_sdk", wrapped_sdk),
            patch.object(main_module, "enviar_alerta_evento_pago_admin", alerta_mock),
        ):
            asyncio.run(
                main_module._ejecutar_reembolso_no_aplicable_background(
                    "197457591662", 2, "pago_insuficiente"
                )
            )

        fake_http.post.assert_called_once()
        _, post_kwargs = fake_http.post.call_args
        assert post_kwargs["data"] == "{}"
        assert post_kwargs["headers"]["Content-type"] == "application/json"
        assert post_kwargs["headers"]["x-idempotency-key"] == "auto-refund-197457591662"

        # 2) Verificar logging detallado (status, error, message, cause) y detalle en email al admin
        logs_joined = "\n".join(rec.message for rec in caplog.records)
        assert "status=400" in logs_joined
        assert "bad_request" in logs_joined
        assert "2017:insufficient_money_for_refund" in logs_joined

        alerta_mock.assert_awaited_once()
        detalle_email = alerta_mock.call_args.args[3]
        assert "status=400" in detalle_email
        assert "2017:insufficient_money_for_refund" in detalle_email


class TestCuotasPorProductoYConfigPagosMp:
    def test_config_pagos_consulta_mp_cachea_y_detecta_planes_y_cuotas_sin_interes(
        self, client, monkeypatch
    ):
        monkeypatch.setattr(main_module, "mp_access_token", "APP_USR-cuotas-test")
        main_module._invalidar_cache_config_pagos_mp()

        fake_pm = MagicMock()
        # Emisor 1: sin interés hasta 3 cuotas; Emisor 2: promo bancaria de 6 cuotas (no global).
        # Ninguno soporta 18 cuotas -> 18 NO debe aparecer en cuotas_disponibles.
        fake_pm._get.return_value = {
            "status": 200,
            "response": [
                {
                    "payment_method_id": "visa",
                    "issuer": {"id": "1", "name": "Banco A"},
                    "payer_costs": [
                        {"installments": 1, "installment_rate": 0},
                        {"installments": 3, "installment_rate": 0},
                        {"installments": 6, "installment_rate": 25.0},
                        {"installments": 9, "installment_rate": 40.0},
                        {"installments": 12, "installment_rate": 55.0},
                    ],
                },
                {
                    "payment_method_id": "visa",
                    "issuer": {"id": "2", "name": "Banco B"},
                    "payer_costs": [
                        {"installments": 1, "installment_rate": 0},
                        {"installments": 3, "installment_rate": 0},
                        {"installments": 6, "installment_rate": 0},
                        {"installments": 9, "installment_rate": 38.0},
                        {"installments": 12, "installment_rate": 52.0},
                    ],
                },
            ],
        }
        fake_sdk = MagicMock()
        fake_sdk.payment_methods.return_value = fake_pm

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r1 = client.get("/api/config/pagos")
            r2 = client.get("/api/config/pagos")

        assert r1.status_code == 200
        assert r1.json() == {
            "cuotas_disponibles": [1, 3, 6, 9, 12],
            "max_cuotas_sin_interes_cuenta": 3,
        }
        assert r2.status_code == 200
        assert r2.json() == r1.json()
        # Caché en memoria (TTL 30 min): solo 1 llamada a MP
        fake_pm._get.assert_called_once()

    def test_config_pagos_hace_fallback_seguro_si_mp_falla(self, client, monkeypatch):
        monkeypatch.setattr(main_module, "mp_access_token", "APP_USR-cuotas-fallback")
        monkeypatch.setenv("MERCADOPAGO_CUOTAS_SIN_INTERES", "6")
        get_settings.cache_clear()
        main_module._invalidar_cache_config_pagos_mp()

        fake_pm = MagicMock()
        fake_pm._get.side_effect = RuntimeError("MP unreachable")
        fake_sdk = MagicMock()
        fake_sdk.payment_methods.return_value = fake_pm

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r = client.get("/api/config/pagos")

        assert r.status_code == 200
        assert r.json() == {
            "cuotas_disponibles": [1, 3, 6, 9, 12],
            "max_cuotas_sin_interes_cuenta": 6,
        }
        get_settings.cache_clear()

    def test_max_cuotas_producto_valida_planes_mp_y_rechaza_18_si_no_soportado(
        self, client, monkeypatch
    ):
        monkeypatch.setattr(main_module, "mp_access_token", "APP_USR-cuotas-valid")
        main_module._invalidar_cache_config_pagos_mp()

        fake_pm = MagicMock()
        fake_pm._get.return_value = {
            "status": 200,
            "response": [
                {
                    "payment_method_id": "visa",
                    "payer_costs": [
                        {"installments": 1, "installment_rate": 0},
                        {"installments": 3, "installment_rate": 15.0},
                        {"installments": 6, "installment_rate": 30.0},
                        {"installments": 12, "installment_rate": 55.0},
                    ],
                }
            ],
        }
        fake_sdk = MagicMock()
        fake_sdk.payment_methods.return_value = fake_pm

        with patch.object(main_module, "mp_sdk", fake_sdk):
            r_ok_1 = client.post(
                "/api/productos",
                data={"nombre": "Solo 1 pago", "precio": "50000", "stock": "5", "max_cuotas": "1"},
                headers=ADMIN_HEADERS,
            )
            assert r_ok_1.status_code == 201
            assert r_ok_1.json()["max_cuotas"] == 1

            r_ok_6 = client.post(
                "/api/productos",
                data={"nombre": "Hasta 6c", "precio": "80000", "stock": "5", "max_cuotas": "6"},
                headers=ADMIN_HEADERS,
            )
            assert r_ok_6.status_code == 201
            assert r_ok_6.json()["max_cuotas"] == 6

            # 18 cuotas no está en cuotas_disponibles -> 422
            r_18 = client.post(
                "/api/productos",
                data={"nombre": "No soportado", "precio": "90000", "stock": "5", "max_cuotas": "18"},
                headers=ADMIN_HEADERS,
            )
            assert r_18.status_code == 422

    def test_preferencia_envia_installments_minimo_del_carrito_en_checkout_pro(
        self, client, db_session, monkeypatch
    ):
        prod_12 = Producto(
            nombre="Notebook 12c",
            precio=Decimal("300000.00"),
            stock=5,
            activo=True,
            max_cuotas=12,
        )
        prod_3 = Producto(
            nombre="Teclado 3c",
            precio=Decimal("40000.00"),
            stock=5,
            activo=True,
            max_cuotas=3,
        )
        prod_1 = Producto(
            nombre="Placa 1 pago",
            precio=Decimal("150000.00"),
            stock=5,
            activo=True,
            max_cuotas=1,
        )
        db_session.add_all([prod_12, prod_3, prod_1])
        db_session.commit()
        db_session.refresh(prod_12)
        db_session.refresh(prod_3)
        db_session.refresh(prod_1)

        monkeypatch.setattr(main_module, "mp_access_token", "TEST-token-installments")
        monkeypatch.setenv("PUBLIC_API_URL", "https://api.electrostore.com")
        get_settings.cache_clear()
        main_module._invalidar_cache_config_pagos_mp()

        captured: list[dict] = []

        def _capture_pref(pref_data, request_options=None):
            captured.append(dict(pref_data))
            return {
                "status": 201,
                "response": {
                    "id": f"PREF-INST-{len(captured)}",
                    "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=PREF-INST",
                },
            }

        fake_pref_api = MagicMock()
        fake_pref_api.create.side_effect = _capture_pref
        fake_pm = MagicMock()
        fake_pm._get.return_value = {
            "status": 200,
            "response": [
                {
                    "payment_method_id": "visa",
                    "payer_costs": [
                        {"installments": 1, "installment_rate": 0},
                        {"installments": 3, "installment_rate": 0},
                        {"installments": 6, "installment_rate": 25.0},
                        {"installments": 12, "installment_rate": 50.0},
                    ],
                }
            ],
        }
        fake_sdk = MagicMock()
        fake_sdk.preference.return_value = fake_pref_api
        fake_sdk.payment_methods.return_value = fake_pm

        with patch.object(main_module, "mp_sdk", fake_sdk):
            # Carrito mixto (12 y 3) -> min = 3
            r1 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-inst1-{uuid.uuid4()}"},
                json={
                    "items": [
                        {"producto_id": prod_12.id, "cantidad": 1},
                        {"producto_id": prod_3.id, "cantidad": 1},
                    ],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "inst1@ejemplo.com",
                },
            )
            assert r1.status_code == 201

            # Carrito mixto (12 y 1) -> min = 1
            r2 = client.post(
                "/api/ordenes",
                headers={"Idempotency-Key": f"idem-inst2-{uuid.uuid4()}"},
                json={
                    "items": [
                        {"producto_id": prod_12.id, "cantidad": 1},
                        {"producto_id": prod_1.id, "cantidad": 1},
                    ],
                    "tipo_envio": "retiro_local",
                    "cliente_email": "inst2@ejemplo.com",
                },
            )
            assert r2.status_code == 201

        assert captured[0]["payment_methods"]["installments"] == 3
        assert captured[0]["payment_methods"]["excluded_payment_types"] == [
            {"id": "ticket"},
            {"id": "atm"},
        ]
        assert captured[1]["payment_methods"]["installments"] == 1
        assert captured[1]["payment_methods"]["excluded_payment_types"] == [
            {"id": "ticket"},
            {"id": "atm"},
        ]
