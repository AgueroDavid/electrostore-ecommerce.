import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
import verificar_stock
from app.db.session import Base, get_db
from app.main import (
    Categoria,
    ItemOrden,
    Orden,
    Producto,
    Usuario,
    _procesar_pago_mercadopago,
    app,
    enviar_alerta_stock_agotado,
    enviar_alerta_stock_bajo,
    revision_diaria_stock,
)

ADMIN_TOKEN = "secret-admin-test-token"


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


def _make_excel_bytes(rows: list[dict]) -> bytes:
    df = pd.DataFrame(rows)
    buf = BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Protección con X-Admin-Token en endpoints administrativos
# ---------------------------------------------------------------------------
class TestProteccionAdminToken:
    def test_importar_productos_requiere_token(self, client):
        excel = _make_excel_bytes([{"nombre": "Teclado Mecánico", "precio": 45000, "stock": 8}])
        files = {
            "archivo": (
                "productos.xlsx",
                excel,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }

        res_sin_token = client.post("/api/productos/importar", files=files)
        assert res_sin_token.status_code == 401

        res_token_invalido = client.post(
            "/api/productos/importar",
            files=files,
            headers={"X-Admin-Token": "token-invalido"},
        )
        assert res_token_invalido.status_code == 401

        res_ok = client.post(
            "/api/productos/importar",
            files=files,
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_ok.status_code == 200
        assert res_ok.json()["creados"] == 1

    def test_categorias_escritura_requiere_token(self, client):
        # POST /api/categorias
        assert client.post("/api/categorias", json={"nombre": "Audio"}).status_code == 401

        res_create = client.post(
            "/api/categorias",
            json={"nombre": "Audio"},
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_create.status_code == 201
        cat_id = res_create.json()["id"]

        # PUT /api/categorias/reordenar
        payload_reorden = [{"id": cat_id, "orden": 5}]
        assert client.put("/api/categorias/reordenar", json=payload_reorden).status_code == 401

        res_reorden = client.put(
            "/api/categorias/reordenar",
            json=payload_reorden,
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_reorden.status_code == 200
        assert res_reorden.json()[0]["orden"] == 5

        # DELETE /api/categorias/{id}
        assert client.delete(f"/api/categorias/{cat_id}").status_code == 401

        res_del = client.delete(
            f"/api/categorias/{cat_id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_del.status_code == 204

    def test_metricas_requiere_token(self, client):
        assert client.get("/api/metricas").status_code == 401
        assert (
            client.get("/api/metricas", headers={"X-Admin-Token": "wrong"}).status_code
            == 401
        )

        res_ok = client.get("/api/metricas", headers={"X-Admin-Token": ADMIN_TOKEN})
        assert res_ok.status_code == 200
        data = res_ok.json()
        assert "ingresos_por_dia" in data
        assert "top_productos" in data


# ---------------------------------------------------------------------------
# 2. Bug de decorador PUT vs DELETE en productos
# ---------------------------------------------------------------------------
class TestProductosPutYDelete:
    def test_put_admin_productos_actualiza_y_no_borra_logicamente(self, client, db_session):
        prod = Producto(nombre="Monitor 24", precio=Decimal("150000.00"), stock=10, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        res = client.put(
            f"/api/admin/productos/{prod.id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
            data={"nombre": "Monitor 27 Pro", "precio": "210000", "stock": "7"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["nombre"] == "Monitor 27 Pro"
        assert body["precio"] == 210000.0
        assert body["stock"] == 7
        assert body["activo"] is True

        db_session.expire_all()
        prod_bd = db_session.get(Producto, prod.id)
        assert prod_bd is not None
        assert prod_bd.activo is True
        assert prod_bd.nombre == "Monitor 27 Pro"

    def test_put_productos_actualiza_y_delete_realiza_borrado_logico(self, client, db_session):
        prod = Producto(nombre="Mouse Gamer", precio=Decimal("35000.00"), stock=12, activo=True)
        db_session.add(prod)
        db_session.commit()
        db_session.refresh(prod)

        res_put = client.put(
            f"/api/productos/{prod.id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
            data={"nombre": "Mouse Gamer RGB", "stock": "9"},
        )
        assert res_put.status_code == 200
        assert res_put.json()["activo"] is True
        assert res_put.json()["nombre"] == "Mouse Gamer RGB"

        res_del = client.delete(
            f"/api/productos/{prod.id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_del.status_code == 200

        db_session.expire_all()
        prod_bd = db_session.get(Producto, prod.id)
        assert prod_bd is not None
        assert prod_bd.activo is False


# ---------------------------------------------------------------------------
# 3. GET /api/ordenes/{id}/estado-pago público con datos mínimos no sensibles
# ---------------------------------------------------------------------------
class TestEstadoPagoPublico:
    def test_estado_pago_accesible_sin_token_y_sin_datos_sensibles(self, client, db_session):
        cliente = Usuario(
            nombre="María López",
            email="maria@privado.test",
            telefono="1155559999",
        )
        db_session.add(cliente)
        db_session.flush()

        orden = Orden(
            total=Decimal("99000.00"),
            tipo_envio="envio_domicilio",
            costo_envio=Decimal("4500.00"),
            direccion_envio='{"calle":"Av Siempreviva","numero":"742","codigo_postal":"4000"}',
            estado="pagado",
            estado_envio="Preparando",
            id_pago="MP-999",
            usuario_id=cliente.id,
        )
        db_session.add(orden)
        db_session.commit()
        db_session.refresh(orden)

        res = client.get(f"/api/ordenes/{orden.id}/estado-pago")
        assert res.status_code == 200
        data = res.json()
        assert data == {
            "orden_id": orden.id,
            "estado": "pagado",
            "estado_envio": "Preparando",
        }
        assert set(data.keys()) == {"orden_id", "estado", "estado_envio"}

        assert client.get("/api/ordenes/999999/estado-pago").status_code == 404


# ---------------------------------------------------------------------------
# 4. Bug de estado en GET /api/metricas ("enviado" contabilizado)
# ---------------------------------------------------------------------------
class TestMetricasEstadoEnviado:
    def test_metricas_contabiliza_pagado_enviado_y_entregado(self, client, db_session):
        prod_enviado = Producto(nombre="Auriculares BT", precio=Decimal("50000.00"), stock=20, activo=True)
        prod_pagado = Producto(nombre="Cargador USB-C", precio=Decimal("10000.00"), stock=20, activo=True)
        prod_cancelado = Producto(nombre="Cable HDMI", precio=Decimal("5000.00"), stock=20, activo=True)
        db_session.add_all([prod_enviado, prod_pagado, prod_cancelado])
        db_session.flush()

        ahora = datetime.now(timezone.utc)

        orden_enviada = Orden(
            total=Decimal("150000.00"),
            fecha_creacion=ahora,
            estado="enviado",
            items=[ItemOrden(producto_id=prod_enviado.id, cantidad=3, precio_unitario=Decimal("50000.00"))],
        )
        orden_pagada = Orden(
            total=Decimal("20000.00"),
            fecha_creacion=ahora,
            estado="pagado",
            items=[ItemOrden(producto_id=prod_pagado.id, cantidad=2, precio_unitario=Decimal("10000.00"))],
        )
        orden_entregada = Orden(
            total=Decimal("50000.00"),
            fecha_creacion=ahora,
            estado="entregado",
            items=[ItemOrden(producto_id=prod_enviado.id, cantidad=1, precio_unitario=Decimal("50000.00"))],
        )
        # No deben contabilizarse
        orden_cancelada = Orden(
            total=Decimal("500000.00"),
            fecha_creacion=ahora,
            estado="cancelado",
            items=[ItemOrden(producto_id=prod_cancelado.id, cantidad=100, precio_unitario=Decimal("5000.00"))],
        )
        orden_pendiente = Orden(
            total=Decimal("300000.00"),
            fecha_creacion=ahora,
            estado="pendiente",
            items=[ItemOrden(producto_id=prod_cancelado.id, cantidad=60, precio_unitario=Decimal("5000.00"))],
        )

        db_session.add_all([orden_enviada, orden_pagada, orden_entregada, orden_cancelada, orden_pendiente])
        db_session.commit()

        res = client.get("/api/metricas", headers={"X-Admin-Token": ADMIN_TOKEN})
        assert res.status_code == 200
        body = res.json()

        total_ingresos = sum(item["total"] for item in body["ingresos_por_dia"])
        assert total_ingresos == pytest.approx(220000.0)

        top = {item["nombre"]: item["vendidos"] for item in body["top_productos"]}
        assert top["Auriculares BT"] == 4  # 3 de "enviado" + 1 de "entregado"
        assert top["Cargador USB-C"] == 2
        assert "Cable HDMI" not in top


# ---------------------------------------------------------------------------
# 5. Umbral de alertas de stock bajo (< 5) y agotado (== 0)
# ---------------------------------------------------------------------------
class TestAlertasStockUmbral:
    def _crear_orden_pendiente_para_producto(self, db_session, nombre: str, stock_actual: int) -> tuple[Orden, Producto]:
        prod = Producto(nombre=nombre, precio=Decimal("10000.00"), stock=stock_actual, activo=True)
        db_session.add(prod)
        db_session.flush()

        orden = Orden(
            total=Decimal("10000.00"),
            estado="pendiente",
            items=[ItemOrden(producto_id=prod.id, cantidad=1, precio_unitario=Decimal("10000.00"))],
        )
        db_session.add(orden)
        db_session.commit()
        db_session.refresh(orden)
        return orden, prod

    def test_webhook_dispara_alerta_con_stock_4_y_no_con_stock_5(self, db_session_factory, monkeypatch):
        monkeypatch.setattr(main_module, "LOW_STOCK_THRESHOLD", 5)

        with db_session_factory() as seed_db:
            orden_stock_5, _ = self._crear_orden_pendiente_para_producto(seed_db, "Prod Stock 5", 5)
            orden_stock_4, _ = self._crear_orden_pendiente_para_producto(seed_db, "Prod Stock 4", 4)
            orden_stock_0, prod_0 = self._crear_orden_pendiente_para_producto(seed_db, "Prod Stock 0", 0)
            orden_5_id, orden_4_id, orden_0_id, prod_0_id = (
                orden_stock_5.id,
                orden_stock_4.id,
                orden_stock_0.id,
                prod_0.id,
            )

        def _fake_payment_response(orden_id: int):
            return {
                "status": 200,
                "response": {
                    "external_reference": str(orden_id),
                    "status": "approved",
                    "transaction_amount": 10000.0,
                },
            }

        # Caso stock == 5: NO dispara alerta de stock bajo ni agotado
        bg_5 = BackgroundTasks()
        with db_session_factory() as db_5, patch.object(main_module.mp_sdk, "payment") as mock_pay:
            mock_pay.return_value.get.return_value = _fake_payment_response(orden_5_id)
            res_5 = _procesar_pago_mercadopago(db_5, "PAY-5", bg_5)
        assert res_5.resultado == "ok"
        funcs_5 = [t.func for t in bg_5.tasks]
        assert enviar_alerta_stock_bajo not in funcs_5
        assert enviar_alerta_stock_agotado not in funcs_5

        # Caso stock == 4: SÍ dispara alerta de stock bajo
        bg_4 = BackgroundTasks()
        with db_session_factory() as db_4, patch.object(main_module.mp_sdk, "payment") as mock_pay:
            mock_pay.return_value.get.return_value = _fake_payment_response(orden_4_id)
            res_4 = _procesar_pago_mercadopago(db_4, "PAY-4", bg_4)
        assert res_4.resultado == "ok"
        funcs_4 = [t.func for t in bg_4.tasks]
        assert enviar_alerta_stock_bajo in funcs_4
        assert enviar_alerta_stock_agotado not in funcs_4

        # Caso stock == 0: SÍ dispara alerta de agotado (sin desactivar producto)
        bg_0 = BackgroundTasks()
        with db_session_factory() as db_0, patch.object(main_module.mp_sdk, "payment") as mock_pay:
            mock_pay.return_value.get.return_value = _fake_payment_response(orden_0_id)
            res_0 = _procesar_pago_mercadopago(db_0, "PAY-0", bg_0)
        assert res_0.resultado == "ok"
        funcs_0 = [t.func for t in bg_0.tasks]
        assert enviar_alerta_stock_agotado in funcs_0
        assert enviar_alerta_stock_bajo not in funcs_0

        with db_session_factory() as verify_db:
            assert verify_db.get(Producto, prod_0_id).activo is True

    def test_revision_diaria_y_verificar_stock_usan_umbral_estricto_menor_a_5(
        self, db_session_factory, monkeypatch
    ):
        monkeypatch.setattr(main_module, "LOW_STOCK_THRESHOLD", 5)
        monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "admin@electrostore.com")
        monkeypatch.setattr(verificar_stock, "LOW_STOCK_THRESHOLD", 5)

        with db_session_factory() as db:
            db.add_all(
                [
                    Producto(nombre="Con 5 unidades", precio=Decimal("100.00"), stock=5, activo=True),
                    Producto(nombre="Con 4 unidades", precio=Decimal("100.00"), stock=4, activo=True),
                    Producto(nombre="Agotado", precio=Decimal("100.00"), stock=0, activo=True),
                    Producto(nombre="Inactivo bajo", precio=Decimal("100.00"), stock=1, activo=False),
                ]
            )
            db.commit()

        # 1) Verificar script verificar_stock.py
        with patch.object(verificar_stock, "SessionLocal", db_session_factory):
            productos_script = verificar_stock.obtener_productos_bajo_stock()
        nombres_script = [p.nombre for p in productos_script]
        assert "Con 4 unidades" in nombres_script
        assert "Agotado" in nombres_script
        assert "Con 5 unidades" not in nombres_script
        assert "Inactivo bajo" not in nombres_script

        # 2) Verificar job revision_diaria_stock en main.py
        def _fake_get_db():
            db = db_session_factory()
            try:
                yield db
            finally:
                db.close()

        mock_send = AsyncMock()
        with patch.object(main_module, "get_db", _fake_get_db), patch.object(
            main_module.fm, "send_message", mock_send
        ):
            asyncio.run(revision_diaria_stock())

        mock_send.assert_awaited_once()
        mensaje = mock_send.await_args.args[0]
        assert "Con 4 unidades" in mensaje.body
        assert "Agotado" in mensaje.body
        assert "Con 5 unidades" not in mensaje.body
        assert "Inactivo bajo" not in mensaje.body

    def test_correo_stock_agotado_refleja_ocultamiento_en_catalogo_sin_desactivar(self, monkeypatch):
        monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "admin@electrostore.com")
        mock_send = AsyncMock()

        with patch.object(main_module.fm, "send_message", mock_send):
            asyncio.run(enviar_alerta_stock_agotado(77, "Heladera Inverter"))

        mock_send.assert_awaited_once()
        mensaje = mock_send.await_args.args[0]
        assert "oculto en el catálogo público" in mensaje.body
        assert "desactivado el producto automáticamente" not in mensaje.body


# ---------------------------------------------------------------------------
# 6. Eliminación física de órdenes y restitución atómica de stock
# ---------------------------------------------------------------------------
class TestEliminarOrdenStock:
    def test_eliminar_orden_pendiente_borra_orden_y_restituye_stock(self, client, db_session):
        prod_a = Producto(nombre="Notebook Pro", precio=Decimal("800000.00"), stock=3, activo=True)
        prod_b = Producto(nombre="Funda 15", precio=Decimal("20000.00"), stock=5, activo=True)
        db_session.add_all([prod_a, prod_b])
        db_session.flush()

        orden = Orden(
            total=Decimal("1640000.00"),
            estado="pendiente",
            items=[
                ItemOrden(producto_id=prod_a.id, cantidad=2, precio_unitario=Decimal("800000.00")),
                ItemOrden(producto_id=prod_b.id, cantidad=2, precio_unitario=Decimal("20000.00")),
            ],
        )
        db_session.add(orden)
        db_session.commit()
        orden_id, prod_a_id, prod_b_id = orden.id, prod_a.id, prod_b.id

        res = client.delete(
            f"/api/admin/ordenes/{orden_id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res.status_code == 204

        db_session.expire_all()
        assert db_session.get(Orden, orden_id) is None
        assert db_session.get(Producto, prod_a_id).stock == 5
        assert db_session.get(Producto, prod_b_id).stock == 7

    def test_eliminar_orden_cancelada_borra_orden_sin_duplicar_stock(self, client, db_session):
        prod = Producto(nombre="SSD 1TB", precio=Decimal("90000.00"), stock=10, activo=True)
        db_session.add(prod)
        db_session.flush()

        orden = Orden(
            total=Decimal("270000.00"),
            estado="cancelado",
            items=[
                ItemOrden(producto_id=prod.id, cantidad=3, precio_unitario=Decimal("90000.00")),
            ],
        )
        db_session.add(orden)
        db_session.commit()
        orden_id, prod_id = orden.id, prod.id

        res = client.delete(
            f"/api/admin/ordenes/{orden_id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res.status_code == 204

        db_session.expire_all()
        assert db_session.get(Orden, orden_id) is None
        assert db_session.get(Producto, prod_id).stock == 10

    def test_eliminar_orden_pagada_es_rechazado_y_preserva_datos(self, client, db_session):
        prod = Producto(nombre="Placa de Video", precio=Decimal("600000.00"), stock=4, activo=True)
        db_session.add(prod)
        db_session.flush()

        orden = Orden(
            total=Decimal("600000.00"),
            estado="pagado",
            id_pago="MP-777",
            items=[
                ItemOrden(producto_id=prod.id, cantidad=1, precio_unitario=Decimal("600000.00")),
            ],
        )
        db_session.add(orden)
        db_session.commit()
        orden_id, prod_id = orden.id, prod.id

        res = client.delete(
            f"/api/admin/ordenes/{orden_id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res.status_code == 400

        db_session.expire_all()
        orden_bd = db_session.get(Orden, orden_id)
        assert orden_bd is not None
        assert orden_bd.estado == "pagado"
        assert db_session.get(Producto, prod_id).stock == 4
