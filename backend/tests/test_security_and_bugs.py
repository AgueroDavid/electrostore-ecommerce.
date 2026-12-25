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

        # PUT /api/categorias/{id} (renombrar)
        assert client.put(f"/api/categorias/{cat_id}", json={"nombre": "Audio Pro"}).status_code == 401
        res_rename = client.put(
            f"/api/categorias/{cat_id}",
            json={"nombre": "Audio Pro"},
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_rename.status_code == 200
        assert res_rename.json()["nombre"] == "Audio Pro"

        # DELETE /api/categorias/{id}
        assert client.delete(f"/api/categorias/{cat_id}").status_code == 401

        res_del = client.delete(
            f"/api/categorias/{cat_id}",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_del.status_code == 200
        assert res_del.json()["productos_desvinculados"] == 0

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
# 3. GET /api/ordenes/{id}/estado-pago protegido con X-Comprobante-Token o admin
# ---------------------------------------------------------------------------
class TestEstadoPagoPublico:
    def test_estado_pago_protegido_con_token_y_sin_datos_sensibles(self, client, db_session):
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

        # Sin credenciales rechaza 403 tanto en orden existente como inexistente (anti-enumeración)
        assert client.get(f"/api/ordenes/{orden.id}/estado-pago").status_code == 403
        assert client.get("/api/ordenes/999999/estado-pago").status_code == 403

        token_comprobante = main_module.generar_comprobante_token(orden.id)
        res = client.get(
            f"/api/ordenes/{orden.id}/estado-pago",
            headers={"X-Comprobante-Token": token_comprobante},
        )
        assert res.status_code == 200
        data = res.json()
        assert data == {
            "orden_id": orden.id,
            "estado": "pagado",
            "estado_envio": "Preparando",
        }
        assert set(data.keys()) == {"orden_id", "estado", "estado_envio"}

        # Admin también puede consultar y recibe 404 en orden inexistente
        res_admin = client.get(
            f"/api/ordenes/{orden.id}/estado-pago",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert res_admin.status_code == 200
        assert (
            client.get(
                "/api/ordenes/999999/estado-pago",
                headers={"X-Admin-Token": ADMIN_TOKEN},
            ).status_code
            == 404
        )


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
                    "currency_id": "ARS",
                    "live_mode": True,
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


# ---------------------------------------------------------------------------
# 7. Gestión de categorías: CO-08 (renombrar), CO-09 (eliminar) y RN-16
# ---------------------------------------------------------------------------
class TestCategoriasRenombrarYEliminar:
    def test_crear_categoria_unicidad_case_insensitive_y_reserva_general(self, client):
        headers = {"X-Admin-Token": ADMIN_TOKEN}

        res_ok = client.post("/api/categorias", json={"nombre": "  Audio  "}, headers=headers)
        assert res_ok.status_code == 201
        assert res_ok.json()["nombre"] == "Audio"

        # Duplicado ignorando mayúsculas/minúsculas y espacios
        assert client.post("/api/categorias", json={"nombre": "audio"}, headers=headers).status_code == 409
        assert client.post("/api/categorias", json={"nombre": "  AUDIO "}, headers=headers).status_code == 409

        # Nombre reservado "General" y nombre vacío
        assert client.post("/api/categorias", json={"nombre": "General"}, headers=headers).status_code == 400
        assert client.post("/api/categorias", json={"nombre": "  general "}, headers=headers).status_code == 400
        assert client.post("/api/categorias", json={"nombre": "   "}, headers=headers).status_code == 400

    def test_renombrar_categoria_preserva_orden_productos_y_valida_unicidad(self, client, db_session):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat_cables = Categoria(nombre="Cables", orden=3)
        cat_audio = Categoria(nombre="Audio", orden=4)
        db_session.add_all([cat_cables, cat_audio])
        db_session.flush()

        prod = Producto(
            nombre="Cable USB-C 2m",
            precio=Decimal("8500.00"),
            stock=12,
            activo=True,
            categoria_id=cat_cables.id,
        )
        db_session.add(prod)
        db_session.commit()
        cables_id, audio_id, prod_id = cat_cables.id, cat_audio.id, prod.id

        # Renombrar normalmente
        res = client.put(
            f"/api/categorias/{cables_id}",
            json={"nombre": "  Cables y Adaptadores  "},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["nombre"] == "Cables y Adaptadores"
        assert body["orden"] == 3

        # Cambiar solo capitalización sobre la misma categoría está permitido
        res_case = client.put(
            f"/api/categorias/{cables_id}",
            json={"nombre": "cables y adaptadores"},
            headers=headers,
        )
        assert res_case.status_code == 200
        assert res_case.json()["nombre"] == "cables y adaptadores"

        # Conflicto case-insensitive con otra categoría -> 409
        res_dup = client.put(
            f"/api/categorias/{audio_id}",
            json={"nombre": " CABLES Y ADAPTADORES "},
            headers=headers,
        )
        assert res_dup.status_code == 409

        # Nombre reservado "General" y categoría inexistente
        assert client.put(f"/api/categorias/{audio_id}", json={"nombre": "General"}, headers=headers).status_code == 400
        assert client.put("/api/categorias/999999", json={"nombre": "Nueva"}, headers=headers).status_code == 404

        db_session.expire_all()
        prod_bd = db_session.get(Producto, prod_id)
        assert prod_bd.categoria_id == cables_id
        assert prod_bd.categoria == "cables y adaptadores"
        assert db_session.get(Categoria, audio_id).nombre == "Audio"

    def test_eliminar_categoria_desvincula_productos_activos_e_inactivos_a_general(self, client, db_session):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat_borrar = Categoria(nombre="Periféricos", orden=1)
        cat_conservar = Categoria(nombre="Audio", orden=2)
        db_session.add_all([cat_borrar, cat_conservar])
        db_session.flush()

        p_activo_1 = Producto(
            nombre="Teclado Mecánico",
            precio=Decimal("75000.00"),
            stock=6,
            activo=True,
            categoria_id=cat_borrar.id,
        )
        p_activo_2 = Producto(
            nombre="Mouse Inalámbrico",
            precio=Decimal("32000.00"),
            stock=0,
            activo=True,
            categoria_id=cat_borrar.id,
        )
        p_inactivo = Producto(
            nombre="Webcam Discontinuada",
            precio=Decimal("40000.00"),
            stock=2,
            activo=False,
            categoria_id=cat_borrar.id,
        )
        p_otra_cat = Producto(
            nombre="Parlante BT",
            precio=Decimal("55000.00"),
            stock=8,
            activo=True,
            categoria_id=cat_conservar.id,
        )
        db_session.add_all([p_activo_1, p_activo_2, p_inactivo, p_otra_cat])
        db_session.commit()
        borrar_id, conservar_id = cat_borrar.id, cat_conservar.id
        ids_desvincular = [p_activo_1.id, p_activo_2.id, p_inactivo.id]
        otra_id = p_otra_cat.id

        res = client.delete(f"/api/categorias/{borrar_id}", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == borrar_id
        assert body["nombre"] == "Periféricos"
        assert body["orden"] == 1
        assert body["productos_desvinculados"] == 3
        assert body["productos_desvinculados_ids"] == sorted(ids_desvincular)

        assert client.delete("/api/categorias/999999", headers=headers).status_code == 404

        db_session.expire_all()
        assert db_session.get(Categoria, borrar_id) is None
        for pid in ids_desvincular:
            p = db_session.get(Producto, pid)
            assert p is not None
            assert p.categoria_id is None
            assert p.categoria == "General"

        # Verifica integridad de stock, precio y estado activo
        assert db_session.get(Producto, ids_desvincular[0]).stock == 6
        assert db_session.get(Producto, ids_desvincular[1]).stock == 0
        assert db_session.get(Producto, ids_desvincular[2]).activo is False

        # Producto de otra categoría permanece intacto
        p_other = db_session.get(Producto, otra_id)
        assert p_other.categoria_id == conservar_id
        assert p_other.categoria == "Audio"

    def test_restaurar_categoria_requiere_token_y_valida_rn16(self, client, db_session):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        db_session.add(Categoria(nombre="Audio", orden=1))
        db_session.commit()

        # Sin token -> 401
        assert (
            client.post(
                "/api/categorias/restaurar",
                json={"nombre": "Cables", "orden": 2, "producto_ids": []},
            ).status_code
            == 401
        )
        # Nombre duplicado case-insensitive -> 409
        assert (
            client.post(
                "/api/categorias/restaurar",
                json={"nombre": "  AUDIO ", "orden": 2, "producto_ids": []},
                headers=headers,
            ).status_code
            == 409
        )
        # Nombre reservado "General" y vacío -> 400
        assert (
            client.post(
                "/api/categorias/restaurar",
                json={"nombre": "General", "orden": 2, "producto_ids": []},
                headers=headers,
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/categorias/restaurar",
                json={"nombre": "   ", "orden": 2, "producto_ids": []},
                headers=headers,
            ).status_code
            == 400
        )

    def test_restaurar_categoria_reasocia_solo_null_omite_reasignados_y_permite_encadenar(
        self, client, db_session
    ):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat_borrar = Categoria(nombre="Periféricos", orden=5)
        cat_audio = Categoria(nombre="Audio", orden=2)
        db_session.add_all([cat_borrar, cat_audio])
        db_session.flush()

        p1 = Producto(
            nombre="Teclado Mecánico",
            precio=Decimal("75000.00"),
            stock=6,
            activo=True,
            categoria_id=cat_borrar.id,
        )
        p2_reasignado = Producto(
            nombre="Auriculares Gamer",
            precio=Decimal("50000.00"),
            stock=4,
            activo=True,
            categoria_id=cat_borrar.id,
        )
        p3_inactivo = Producto(
            nombre="Mouse Viejo",
            precio=Decimal("15000.00"),
            stock=1,
            activo=False,
            categoria_id=cat_borrar.id,
        )
        db_session.add_all([p1, p2_reasignado, p3_inactivo])
        db_session.commit()
        borrar_id, audio_id = cat_borrar.id, cat_audio.id
        p1_id, p2_id, p3_id = p1.id, p2_reasignado.id, p3_inactivo.id

        # 1. Eliminar categoría y capturar snapshot de compensación
        res_del = client.delete(f"/api/categorias/{borrar_id}", headers=headers)
        assert res_del.status_code == 200
        snap = res_del.json()
        assert snap["orden"] == 5
        assert snap["productos_desvinculados_ids"] == sorted([p1_id, p2_id, p3_id])

        # 2. Simular que p2 fue reasignado manualmente a "Audio" antes del Ctrl+Z
        db_session.expire_all()
        p2_bd = db_session.get(Producto, p2_id)
        p2_bd.categoria_id = audio_id
        db_session.commit()

        # 3. Restaurar categoría (incluyendo un ID inexistente 999999 para verificar omisión)
        res_restore = client.post(
            "/api/categorias/restaurar",
            json={
                "nombre": snap["nombre"],
                "orden": snap["orden"],
                "producto_ids": snap["productos_desvinculados_ids"] + [999999],
            },
            headers=headers,
        )
        assert res_restore.status_code == 201
        body = res_restore.json()
        nuevo_id = body["categoria"]["id"]
        assert body["categoria"]["nombre"] == "Periféricos"
        assert body["categoria"]["orden"] == 5
        assert body["productos_restaurados"] == 2
        assert body["productos_omitidos"] == 2

        db_session.expire_all()
        assert db_session.get(Producto, p1_id).categoria_id == nuevo_id
        assert db_session.get(Producto, p3_id).categoria_id == nuevo_id
        assert db_session.get(Producto, p3_id).activo is False
        # Reasociación no destructiva: p2 conserva "Audio"
        assert db_session.get(Producto, p2_id).categoria_id == audio_id

        # 4. Encadenar undo de renombrado sobre el nuevo ID restaurado
        res_ren = client.put(
            f"/api/categorias/{nuevo_id}",
            json={"nombre": "Accesorios PC"},
            headers=headers,
        )
        assert res_ren.status_code == 200
        assert res_ren.json()["nombre"] == "Accesorios PC"

    def test_filtrar_productos_categoria_virtual_general_y_todas(self, client, db_session):
        cat_audio = Categoria(nombre="Audio", orden=1)
        db_session.add(cat_audio)
        db_session.flush()

        p_general = Producto(
            nombre="Cable USB-C",
            precio=Decimal("8000.00"),
            stock=5,
            activo=True,
            categoria_id=None,
        )
        p_general_sin_stock = Producto(
            nombre="Adaptador Agotado",
            precio=Decimal("6000.00"),
            stock=0,
            activo=True,
            categoria_id=None,
        )
        p_general_inactivo = Producto(
            nombre="Adaptador Inactivo",
            precio=Decimal("6000.00"),
            stock=5,
            activo=False,
            categoria_id=None,
        )
        p_audio = Producto(
            nombre="Parlante BT",
            precio=Decimal("32000.00"),
            stock=4,
            activo=True,
            categoria_id=cat_audio.id,
        )
        db_session.add_all([p_general, p_general_sin_stock, p_general_inactivo, p_audio])
        db_session.commit()

        # categoria=general devuelve estrictamente activos con stock > 0 y categoria_id IS NULL
        r_general = client.get("/api/productos", params={"categoria": "general"})
        assert r_general.status_code == 200
        nombres_general = [p["nombre"] for p in r_general.json()]
        assert nombres_general == ["Cable USB-C"]
        assert r_general.json()[0]["categoria"] == "General"
        assert r_general.json()[0]["categoria_id"] is None

        # Insensible a mayúsculas/espacios
        r_general_upper = client.get("/api/productos", params={"categoria": " General "})
        assert r_general_upper.status_code == 200
        assert [p["nombre"] for p in r_general_upper.json()] == ["Cable USB-C"]

        # Sin filtro ("Todas") devuelve tanto categorizados como General (activos con stock > 0)
        r_todas = client.get("/api/productos")
        assert r_todas.status_code == 200
        assert {p["nombre"] for p in r_todas.json()} == {"Cable USB-C", "Parlante BT"}

        # RN-16: no existe ninguna fila "General" en la tabla categorias
        r_cats = client.get("/api/categorias")
        assert r_cats.status_code == 200
        assert all(c["nombre"].lower() != "general" for c in r_cats.json())

    def test_orden_correlativo_en_creacion_importacion_y_normalizacion_duplicados(
        self, client, db_session
    ):
        headers = {"X-Admin-Token": ADMIN_TOKEN}

        # 1. Crear categorías consecutivamente -> orden correlativo único (0, 1, 2)
        c1 = client.post("/api/categorias", json={"nombre": "Componentes"}, headers=headers)
        c2 = client.post("/api/categorias", json={"nombre": "Periféricos"}, headers=headers)
        c3 = client.post("/api/categorias", json={"nombre": "Audio"}, headers=headers)
        assert c1.status_code == 201 and c2.status_code == 201 and c3.status_code == 201
        ordenes_creadas = [c1.json()["orden"], c2.json()["orden"], c3.json()["orden"]]
        assert ordenes_creadas == [0, 1, 2]
        assert len(set(ordenes_creadas)) == 3

        # 2. Importar productos con categorías nuevas vía Excel -> continúan correlativamente (3, 4)
        excel = _make_excel_bytes(
            [
                {"nombre": "Monitor 27", "precio": 250000, "stock": 5, "categoria": "Monitores"},
                {"nombre": "Router WiFi", "precio": 90000, "stock": 8, "categoria": "Redes"},
            ]
        )
        r_imp = client.post(
            "/api/productos/importar",
            files={
                "archivo": (
                    "catalogo.xlsx",
                    excel,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            headers=headers,
        )
        assert r_imp.status_code == 200
        cats_post_imp = client.get("/api/categorias").json()
        assert [c["orden"] for c in cats_post_imp] == [0, 1, 2, 3, 4]

        # 3. Normalización de duplicados heredados en BD preservando (orden, id)
        db_session.expire_all()
        todas = list(db_session.query(Categoria).order_by(Categoria.id.asc()).all())
        todas[0].orden = 0
        todas[1].orden = 0
        todas[2].orden = 2
        todas[3].orden = 2
        todas[4].orden = 5
        db_session.commit()

        r_norm = client.get("/api/categorias")
        assert r_norm.status_code == 200
        cats_norm = r_norm.json()
        assert [c["orden"] for c in cats_norm] == [0, 1, 2, 3, 4]
        assert [c["id"] for c in cats_norm] == [c.id for c in todas]

    def test_editar_producto_a_general_desvincula_categoria_y_co11_revierte(
        self, client, db_session
    ):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat_audio = Categoria(nombre="Audio", orden=0)
        db_session.add(cat_audio)
        db_session.flush()

        prod = Producto(
            nombre="Parlante Studio",
            precio=Decimal("65000.00"),
            stock=7,
            activo=True,
            categoria_id=cat_audio.id,
        )
        db_session.add(prod)
        db_session.commit()
        cat_id = cat_audio.id
        prod_id = prod.id

        # 1. Categoría inexistente en PUT -> 404
        r_404 = client.put(
            f"/api/admin/productos/{prod_id}",
            data={"categoria_id": "999999"},
            headers=headers,
        )
        assert r_404.status_code == 404

        # 2. Omitir categoria_id en PUT -> conserva categoría actual
        r_omit = client.put(
            f"/api/admin/productos/{prod_id}",
            data={"nombre": "Parlante Studio v2"},
            headers=headers,
        )
        assert r_omit.status_code == 200
        assert r_omit.json()["categoria_id"] == cat_id
        assert r_omit.json()["categoria"] == "Audio"

        # 3. Enviar categoria_id="" explícitamente -> desvincula a General (NULL)
        r_general = client.put(
            f"/api/admin/productos/{prod_id}",
            data={"nombre": "Parlante Studio v2", "categoria_id": ""},
            headers=headers,
        )
        assert r_general.status_code == 200
        body_general = r_general.json()
        assert body_general["categoria_id"] is None
        assert body_general["categoria"] == "General"

        db_session.expire_all()
        assert db_session.get(Producto, prod_id).categoria_id is None

        # 4. CO-11 (Ctrl+Z): revertir devuelve el producto a su categoría anterior ("Audio")
        r_undo = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"categoria_id": cat_id},
            headers=headers,
        )
        assert r_undo.status_code == 200
        assert r_undo.json()["producto"]["categoria_id"] == cat_id
        assert r_undo.json()["producto"]["categoria"] == "Audio"

        db_session.expire_all()
        assert db_session.get(Producto, prod_id).categoria_id == cat_id

        # 5. Enviar categoria_id="null" también desvincula a General
        r_null = client.put(
            f"/api/productos/{prod_id}",
            data={"categoria_id": "null"},
            headers=headers,
        )
        assert r_null.status_code == 200
        assert r_null.json()["categoria_id"] is None
        assert r_null.json()["categoria"] == "General"


# ---------------------------------------------------------------------------
# 8. Undo de Productos (CO-11) y Estado de Envío (CO-12) — RN-17
# ---------------------------------------------------------------------------
class TestUndoProductosCO11:
    def test_revertir_producto_requiere_token_y_valida_existencia(self, client):
        assert client.post("/api/admin/productos/1/revertir", json={"activo": True}).status_code == 401
        assert (
            client.post(
                "/api/admin/productos/999999/revertir",
                json={"activo": True},
                headers={"X-Admin-Token": ADMIN_TOKEN},
            ).status_code
            == 404
        )

    def test_revertir_producto_stock_delta_con_ventas_concurrentes_y_conflicto_409(
        self, client, db_session
    ):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat = Categoria(nombre="Audio", orden=1)
        db_session.add(cat)
        db_session.flush()

        # Escenario: stock era 10, admin subió a 15 (stock_delta = 10 - 15 = -5),
        # y mientras tanto un cliente compró 2 unidades -> stock actual = 13.
        prod = Producto(
            nombre="Parlante Nuevo",
            precio=Decimal("45000.00"),
            stock=13,
            activo=True,
            categoria_id=cat.id,
        )
        db_session.add(prod)
        db_session.commit()
        prod_id, cat_id = prod.id, cat.id

        # 1. Revertir con delta -5 sin enviar categoria_id -> stock = 8 y categoria_id intacta
        res_ok = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"nombre": "Parlante Original", "stock_delta": -5},
            headers=headers,
        )
        assert res_ok.status_code == 200
        body = res_ok.json()
        assert body["producto"]["nombre"] == "Parlante Original"
        assert body["producto"]["stock"] == 8
        assert body["producto"]["categoria_id"] == cat_id
        assert body["categoria_omitida"] is False

        # 2. Venta concurrente deja stock en 3; intentar aplicar stock_delta = -5 -> 409 con rollback íntegro
        db_session.expire_all()
        p_bd = db_session.get(Producto, prod_id)
        p_bd.stock = 3
        db_session.commit()

        res_409 = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"nombre": "No Debe Guardarse", "stock_delta": -5},
            headers=headers,
        )
        assert res_409.status_code == 409

        db_session.expire_all()
        p_check = db_session.get(Producto, prod_id)
        assert p_check.stock == 3
        assert p_check.nombre == "Parlante Original"

        # 3. Concurrencia límite: stock era 2, admin subió a 5 (stock_delta = -3),
        # se venden 4 (queda en 1), Undo -> rechaza con 409 sin dejar stock negativo
        db_session.expire_all()
        p_bd = db_session.get(Producto, prod_id)
        p_bd.stock = 1
        db_session.commit()

        res_limite = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"stock_delta": -3},
            headers=headers,
        )
        assert res_limite.status_code == 409
        db_session.expire_all()
        assert db_session.get(Producto, prod_id).stock == 1

        # 4. Delta positivo (ej. admin había bajado 10 -> 6, stock_delta = +4): 1 + 4 = 5
        res_pos = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"stock_delta": 4},
            headers=headers,
        )
        assert res_pos.status_code == 200
        assert res_pos.json()["producto"]["stock"] == 5

    def test_revertir_producto_model_fields_set_categoria_null_omitida_y_reactivacion(
        self, client, db_session
    ):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        cat = Categoria(nombre="Cables", orden=1)
        db_session.add(cat)
        db_session.flush()

        prod = Producto(
            nombre="Cable HDMI",
            precio=Decimal("9500.00"),
            stock=10,
            activo=True,
            categoria_id=cat.id,
            descripcion="2 metros",
        )
        db_session.add(prod)
        db_session.commit()
        prod_id, cat_id = prod.id, cat.id

        # Baja lógica y reactivación enviando únicamente {"activo": true}
        assert client.delete(f"/api/productos/{prod_id}", headers=headers).status_code == 200
        res_react = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"activo": True},
            headers=headers,
        )
        assert res_react.status_code == 200
        assert res_react.json()["producto"]["activo"] is True
        assert res_react.json()["producto"]["categoria_id"] == cat_id
        assert res_react.json()["producto"]["stock"] == 10

        # Enviar explícitamente {"categoria_id": null} desvincula a "General"
        res_null = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={"categoria_id": None},
            headers=headers,
        )
        assert res_null.status_code == 200
        assert res_null.json()["producto"]["categoria_id"] is None
        assert res_null.json()["producto"]["categoria"] == "General"
        assert res_null.json()["categoria_omitida"] is False

        # Enviar categoria_id que ya no existe -> mantiene "General" y marca categoria_omitida=True
        res_omit = client.post(
            f"/api/admin/productos/{prod_id}/revertir",
            json={
                "nombre": "Cable HDMI 2.1",
                "precio": "12000.00",
                "descripcion": "3 metros",
                "categoria_id": 999999,
            },
            headers=headers,
        )
        assert res_omit.status_code == 200
        body = res_omit.json()
        assert body["categoria_omitida"] is True
        assert body["producto"]["nombre"] == "Cable HDMI 2.1"
        assert body["producto"]["precio"] == 12000.0
        assert body["producto"]["categoria_id"] is None
        assert body["producto"]["categoria"] == "General"


class TestUndoEstadoEnvioCO12:
    def test_revertir_estado_envio_requiere_token_y_no_dispara_smtp(self, client, db_session):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        orden = Orden(
            total=Decimal("50000.00"),
            estado="pagado",
            estado_envio="Enviado",
        )
        db_session.add(orden)
        db_session.commit()
        orden_id = orden.id

        # Sin token -> 401; inexistente -> 404
        assert (
            client.post(
                f"/api/admin/ordenes/{orden_id}/revertir-estado-envio",
                json={"estado_envio_anterior": "Preparando"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/admin/ordenes/999999/revertir-estado-envio",
                json={"estado_envio_anterior": "Preparando"},
                headers=headers,
            ).status_code
            == 404
        )

        # Reversión válida sin disparar alertas SMTP
        with patch.object(main_module.fm, "send_message", new_callable=AsyncMock) as mock_mail:
            res = client.post(
                f"/api/admin/ordenes/{orden_id}/revertir-estado-envio",
                json={
                    "estado_envio_anterior": "Preparando",
                    "estado_envio_esperado": "Enviado",
                },
                headers=headers,
            )
            assert res.status_code == 200
            body = res.json()
            assert body["orden_id"] == orden_id
            assert body["estado_envio"] == "Preparando"
            mock_mail.assert_not_called()

        # Revertir a null (sin estado logístico) también permitido
        res_null = client.post(
            f"/api/admin/ordenes/{orden_id}/revertir-estado-envio",
            json={"estado_envio_anterior": None, "estado_envio_esperado": "Preparando"},
            headers=headers,
        )
        assert res_null.status_code == 200
        assert res_null.json()["estado_envio"] is None

        db_session.expire_all()
        orden_bd = db_session.get(Orden, orden_id)
        assert orden_bd.estado == "pagado"
        assert orden_bd.estado_envio is None

    def test_revertir_estado_envio_rechaza_409_concurrente_o_no_elegible(self, client, db_session):
        headers = {"X-Admin-Token": ADMIN_TOKEN}
        orden_pagada = Orden(total=Decimal("30000.00"), estado="pagado", estado_envio="Entregado")
        orden_entregada = Orden(total=Decimal("30000.00"), estado="entregado", estado_envio="Entregado")
        orden_reembolsada = Orden(total=Decimal("30000.00"), estado="reembolsado", estado_envio=None)
        orden_cancelada = Orden(total=Decimal("30000.00"), estado="cancelado", estado_envio=None)
        db_session.add_all([orden_pagada, orden_entregada, orden_reembolsada, orden_cancelada])
        db_session.commit()

        # Cambio concurrente (esperado "Enviado", pero en BD ya es "Entregado") -> 409
        res_conc = client.post(
            f"/api/admin/ordenes/{orden_pagada.id}/revertir-estado-envio",
            json={"estado_envio_anterior": "Preparando", "estado_envio_esperado": "Enviado"},
            headers=headers,
        )
        assert res_conc.status_code == 409

        # Estado comercial ya no elegible ("entregado", "reembolsado" y "cancelado") -> 409
        for orden_no_elegible in (orden_entregada, orden_reembolsada, orden_cancelada):
            assert (
                client.post(
                    f"/api/admin/ordenes/{orden_no_elegible.id}/revertir-estado-envio",
                    json={"estado_envio_anterior": "Preparando"},
                    headers=headers,
                ).status_code
                == 409
            )

        # Estado anterior inválido -> 400
        assert (
            client.post(
                f"/api/admin/ordenes/{orden_pagada.id}/revertir-estado-envio",
                json={"estado_envio_anterior": "Invalido"},
                headers=headers,
            ).status_code
            == 400
        )
