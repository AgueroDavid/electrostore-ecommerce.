"""Tests de integración reales contra PostgreSQL 15 (L-3).

Se ejecutan automáticamente en GitHub Actions cuando POSTGRES_INTEGRATION_URL está definida,
y se omiten limpiamente en entornos locales sin PostgreSQL activo.
"""

from decimal import Decimal
import os
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import app.main as main_module
from app.core.config import get_settings
from app.db.session import Base, _sqlalchemy_database_url, get_db
from app.main import ItemOrden, Orden, Producto, Usuario, WebhookEvento, app

POSTGRES_URL = (os.getenv("POSTGRES_INTEGRATION_URL") or "").strip()

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="POSTGRES_INTEGRATION_URL no configurada (se ejecuta en CI con postgres:15-alpine)",
)

ADMIN_TOKEN = "pg-integration-admin-token-32chars"
COMPROBANTE_SECRET = "pg-integration-comprobante-32chars"


@pytest.fixture()
def pg_session_factory():
    engine = create_engine(_sqlalchemy_database_url(POSTGRES_URL), pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    PGSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield PGSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_postgres_reembolso_for_update_constraints_y_webhook_eventos(
    pg_session_factory, monkeypatch
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("COMPROBANTE_TOKEN_SECRET", COMPROBANTE_SECRET)
    get_settings.cache_clear()

    # 1) CHECK (stock >= 0) en PostgreSQL real
    with pg_session_factory() as db:
        db.add(Producto(nombre="Negativo PG", precio=Decimal("100.00"), stock=-1, activo=True))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 2) Índice único parcial uq_ordenes_id_pago en PostgreSQL real
    with pg_session_factory() as db:
        db.add_all([
            Orden(total=Decimal("100.00"), estado="pendiente", id_pago=None),
            Orden(total=Decimal("200.00"), estado="pendiente", id_pago=None),
        ])
        db.commit()

        db.add_all([
            Orden(total=Decimal("300.00"), estado="pagado", id_pago="PG-PAY-DUP"),
            Orden(total=Decimal("400.00"), estado="pagado", id_pago="PG-PAY-DUP"),
        ])
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 3) Tabla webhook_eventos con request_id único en PostgreSQL real
    with pg_session_factory() as db:
        db.add(WebhookEvento(request_id="pg-req-1", payment_id="100", resultado="ok"))
        db.commit()
        db.add(WebhookEvento(request_id="pg-req-1", payment_id="100", resultado="ok"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 4) Endpoint POST /api/ordenes/{id}/reembolso con FOR UPDATE OF ordenes en PostgreSQL real
    with pg_session_factory() as db:
        prod = Producto(nombre="Monitor PG", precio=Decimal("50000.00"), stock=4, activo=True)
        cli = Usuario(nombre="Test PG", email=f"pg-{uuid.uuid4().hex[:8]}@ejemplo.com")
        db.add_all([prod, cli])
        db.flush()
        orden = Orden(
            total=Decimal("50000.00"),
            estado="pagado",
            id_pago="99112233",
            usuario_id=cli.id,
            items=[ItemOrden(producto_id=prod.id, cantidad=2, precio_unitario=Decimal("50000.00"))],
        )
        db.add(orden)
        db.commit()
        orden_id, prod_id = orden.id, prod.id

    def _override_get_db():
        db = pg_session_factory()
        try:
            yield db
        finally:
            db.close()

    fake_refund_api = MagicMock()
    fake_refund_api.create.return_value = {"status": 201, "response": {"id": 501}}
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
            res = tc.post(
                f"/api/ordenes/{orden_id}/reembolso",
                headers={"X-Admin-Token": ADMIN_TOKEN},
            )
    finally:
        if prev is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = prev

    assert res.status_code == 200
    with pg_session_factory() as db:
        assert db.get(Orden, orden_id).estado == "reembolsado"
        assert db.get(Producto, prod_id).stock == 6
        assert db.scalars(select(WebhookEvento)).all()
