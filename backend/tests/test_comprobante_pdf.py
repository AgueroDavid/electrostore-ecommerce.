from datetime import datetime, timezone
from decimal import Decimal
import re
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.comprobante_pdf import generar_comprobante_token
from app.db.session import Base, get_db
from app.main import ItemOrden, Orden, Producto, Usuario, app

ADMIN_TOKEN = "secret-admin-test-token"
COMPROBANTE_SECRET = "test-comprobante-hmac-secret"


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


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extrae texto legible de streams FlateDecode de un PDF generado por fpdf2.

    Usa el encabezado `/Length N` exacto del diccionario PDF para evitar que un
    byte `0x0D` (`\\r`) al final del checksum Adler-32 sea consumido por `\\r?\\nendstream`.
    """
    chunks: list[str] = []
    # 1) Extracción exacta respetando `/Length N` según la especificación PDF
    for match in re.finditer(rb"/Length\s+(\d+)\s*>>\s*stream(?:\r\n|\n)", pdf_bytes):
        length = int(match.group(1))
        raw_stream = pdf_bytes[match.end() : match.end() + length]
        try:
            decoded = zlib.decompress(raw_stream).decode("latin-1", errors="ignore")
        except zlib.error:
            decoded = raw_stream.decode("latin-1", errors="ignore")
        chunks.append(decoded)

    if chunks:
        return "\n".join(chunks)

    # 2) Fallback seguro si un PDF no declara `/Length` inline
    for match in re.finditer(rb"stream(?:\r\n|\n)(.*?)\nendstream", pdf_bytes, re.DOTALL):
        raw_stream = match.group(1)
        for candidato in (raw_stream, raw_stream[:-1] if raw_stream.endswith(b"\r") else raw_stream):
            try:
                decoded = zlib.decompress(candidato).decode("latin-1", errors="ignore")
                break
            except zlib.error:
                decoded = raw_stream.decode("latin-1", errors="ignore")
        chunks.append(decoded)
    return "\n".join(chunks)


def _crear_orden_demo(
    db_session,
    *,
    estado: str = "pagado",
    precio_producto: Decimal = Decimal("12500.00"),
    precio_item: Decimal = Decimal("12500.00"),
    cantidad: int = 2,
    costo_envio: Decimal = Decimal("3500.00"),
    tipo_envio: str = "envio_domicilio",
    id_pago: str | None = "__auto__",
) -> tuple[Orden, Producto]:
    if id_pago == "__auto__":
        id_pago = f"MP-{uuid.uuid4().hex[:10]}"
    cliente = Usuario(
        nombre="Lucia Perez",
        email=f"lucia_{estado}_{datetime.now(timezone.utc).timestamp()}@example.com",
        telefono="1155551234",
    )
    producto = Producto(
        nombre="Auriculares Pro Studio",
        precio=precio_producto,
        stock=10,
        activo=True,
    )
    db_session.add_all([cliente, producto])
    db_session.flush()

    total = precio_item * cantidad + costo_envio
    orden = Orden(
        usuario_id=cliente.id,
        total=total,
        costo_envio=costo_envio,
        estado=estado,
        tipo_envio=tipo_envio,
        direccion_envio=(
            '{"calle":"Av. Corrientes","numero":"1234","localidad":"CABA",'
            '"provincia":"Buenos Aires","codigo_postal":"1043"}'
            if tipo_envio == "envio_domicilio"
            else None
        ),
        id_pago=id_pago,
    )
    db_session.add(orden)
    db_session.flush()

    item = ItemOrden(
        orden_id=orden.id,
        producto_id=producto.id,
        cantidad=cantidad,
        precio_unitario=precio_item,
    )
    db_session.add(item)
    db_session.commit()
    db_session.refresh(orden)
    db_session.refresh(producto)
    return orden, producto


def test_comprobante_admin_requiere_token_y_retorna_404_si_no_existe(client, db_session):
    orden, _ = _crear_orden_demo(db_session, estado="pagado")

    r_sin_token = client.get(f"/api/admin/ordenes/{orden.id}/comprobante.pdf")
    assert r_sin_token.status_code == 401

    r_token_invalido = client.get(
        f"/api/admin/ordenes/{orden.id}/comprobante.pdf",
        headers={"X-Admin-Token": "incorrecto"},
    )
    assert r_token_invalido.status_code == 401

    r_inexistente = client.get(
        "/api/admin/ordenes/999999/comprobante.pdf",
        headers={"X-Admin-Token": ADMIN_TOKEN},
    )
    assert r_inexistente.status_code == 404


@pytest.mark.parametrize("estado", ["pagado", "enviado", "entregado"])
def test_comprobante_admin_y_cliente_descargan_pdf_valido_en_estados_habilitados(
    client, db_session, estado
):
    orden, _ = _crear_orden_demo(db_session, estado=estado)
    token = generar_comprobante_token(orden.id)

    # Canal administrador
    r_admin = client.get(
        f"/api/admin/ordenes/{orden.id}/comprobante.pdf",
        headers={"X-Admin-Token": ADMIN_TOKEN},
    )
    assert r_admin.status_code == 200
    assert r_admin.headers["content-type"] == "application/pdf"
    assert (
        r_admin.headers["content-disposition"]
        == f'attachment; filename="comprobante_orden_{orden.id}.pdf"'
    )
    assert r_admin.headers.get("cache-control") == "no-store"
    assert r_admin.content.startswith(b"%PDF")

    texto_admin = _extract_pdf_text(r_admin.content)
    assert f"CMP-{orden.id:06d}" in texto_admin
    assert "Documento interno no v" in texto_admin
    assert "factura fiscal" in texto_admin
    assert "ANULADO - REEMBOLSADO" not in texto_admin

    # Canal cliente con token HMAC válido
    r_cliente = client.get(
        f"/api/ordenes/{orden.id}/comprobante.pdf",
        params={"token": token},
    )
    assert r_cliente.status_code == 200
    assert r_cliente.headers["content-type"] == "application/pdf"
    assert r_cliente.content.startswith(b"%PDF")


def test_comprobante_cliente_rechaza_token_faltante_invalido_o_de_otra_orden(
    client, db_session
):
    orden1, _ = _crear_orden_demo(db_session, estado="pagado")
    orden2, _ = _crear_orden_demo(db_session, estado="pagado")

    token_orden2 = generar_comprobante_token(orden2.id)

    # Sin token
    r_sin = client.get(f"/api/ordenes/{orden1.id}/comprobante.pdf")
    assert r_sin.status_code == 403

    # Token malformado / alterado
    r_malo = client.get(
        f"/api/ordenes/{orden1.id}/comprobante.pdf",
        params={"token": "token-falso-123"},
    )
    assert r_malo.status_code == 403

    # Token válido perteneciente a OTRA orden
    r_otra = client.get(
        f"/api/ordenes/{orden1.id}/comprobante.pdf",
        params={"token": token_orden2},
    )
    assert r_otra.status_code == 403

    # Orden inexistente con token inválido -> 403 antes de tocar BD (no filtra existencia)
    r_no_existe = client.get(
        "/api/ordenes/999999/comprobante.pdf",
        params={"token": "token-falso-999"},
    )
    assert r_no_existe.status_code == 403


@pytest.mark.parametrize("estado", ["pendiente", "cancelado"])
def test_comprobante_rechaza_409_en_ordenes_pendiente_o_cancelado(
    client, db_session, estado
):
    orden, _ = _crear_orden_demo(db_session, estado=estado, id_pago=None)
    token = generar_comprobante_token(orden.id)

    r_admin = client.get(
        f"/api/admin/ordenes/{orden.id}/comprobante.pdf",
        headers={"X-Admin-Token": ADMIN_TOKEN},
    )
    assert r_admin.status_code == 409

    r_cliente = client.get(
        f"/api/ordenes/{orden.id}/comprobante.pdf",
        params={"token": token},
    )
    assert r_cliente.status_code == 409


def test_comprobante_orden_reembolsada_incluye_sello_anulacion(client, db_session):
    orden, _ = _crear_orden_demo(db_session, estado="reembolsado")
    token = generar_comprobante_token(orden.id)

    for respuesta in (
        client.get(
            f"/api/admin/ordenes/{orden.id}/comprobante.pdf",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        ),
        client.get(
            f"/api/ordenes/{orden.id}/comprobante.pdf",
            params={"token": token},
        ),
    ):
        assert respuesta.status_code == 200
        assert respuesta.headers["content-type"] == "application/pdf"
        assert respuesta.content.startswith(b"%PDF")
        texto = _extract_pdf_text(respuesta.content)
        assert "ANULADO - REEMBOLSADO" in texto
        assert "Documento interno no v" in texto


def test_comprobante_preserva_precio_historico_tras_cambio_de_catalogo(client, db_session):
    orden, producto = _crear_orden_demo(
        db_session,
        estado="pagado",
        precio_producto=Decimal("12500.00"),
        precio_item=Decimal("12500.00"),
        cantidad=2,
        costo_envio=Decimal("3500.00"),
    )

    # Cambiar el precio actual en catálogo NO debe alterar el comprobante emitido
    producto.precio = Decimal("99999.00")
    db_session.commit()

    r = client.get(
        f"/api/admin/ordenes/{orden.id}/comprobante.pdf",
        headers={"X-Admin-Token": ADMIN_TOKEN},
    )
    assert r.status_code == 200
    texto = _extract_pdf_text(r.content)
    assert "12.500,00" in texto
    assert "28.500,00" in texto
    assert "99,999.00" not in texto


def test_crear_orden_emite_comprobante_token_y_back_urls_y_retorno_lo_propaga(
    client, db_session
):
    producto = Producto(
        nombre="Teclado Mecanico",
        precio=Decimal("45000.00"),
        stock=5,
        activo=True,
    )
    db_session.add(producto)
    db_session.commit()
    db_session.refresh(producto)

    preferencia_capturada: dict = {}

    def _fake_pref_create(preference_data, request_options=None):
        preferencia_capturada.update(preference_data)
        return {
            "status": 201,
            "response": {
                "id": "pref-test-123",
                "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=pref-test-123",
            },
        }

    fake_pref = MagicMock()
    fake_pref.create.side_effect = _fake_pref_create
    fake_sdk = MagicMock()
    fake_sdk.preference.return_value = fake_pref

    with patch.object(main_module, "mp_sdk", fake_sdk):
        res = client.post(
            "/api/ordenes",
            headers={"Idempotency-Key": "idem-pdf-test-001"},
            json={
                "items": [{"producto_id": producto.id, "cantidad": 1}],
                "tipo_envio": "retiro_local",
                "cliente_nombre": "Carlos",
                "cliente_apellido": "Gomez",
                "cliente_email": "carlos@example.com",
                "cliente_telefono": "1144445555",
            },
        )

    assert res.status_code == 201
    body = res.json()
    orden_id = body["id"]
    token_emitido = body["comprobante_token"]
    assert token_emitido == generar_comprobante_token(orden_id)

    back_urls = preferencia_capturada["back_urls"]
    # B-4: back_urls usa token efímero 'rt=' y NO expone el comprobante_token permanente a Mercado Pago
    assert "rt=ret." in back_urls["success"]
    assert "rt=ret." in back_urls["pending"]
    assert token_emitido not in back_urls["success"]
    assert token_emitido not in back_urls["pending"]

    # Verificar propagación de rt en GET /api/mp/retorno/success
    from urllib.parse import parse_qs, urlparse

    rt_emitido = parse_qs(urlparse(back_urls["success"]).query)["rt"][0]
    r_ret = client.get(
        "/api/mp/retorno/success",
        params={"external_reference": str(orden_id), "rt": rt_emitido},
        follow_redirects=False,
    )
    assert r_ret.status_code == 302
    location = r_ret.headers["location"]
    assert f"/pago-exitoso?orden={orden_id}&rt={rt_emitido}" in location


def _extraer_mensajes_cliente(send_mock: AsyncMock, email_cliente: str) -> list:
    """Filtra los MessageSchema despachados al correo del cliente."""
    resultado = []
    for call in send_mock.call_args_list:
        msg = call.args[0]
        destinatarios = [str(r) for r in msg.recipients]
        if any(email_cliente in d for d in destinatarios):
            resultado.append(msg)
    return resultado


def _leer_pdf_adjunto(msg) -> tuple[str, str, bytes]:
    assert msg.attachments, "Se esperaba un PDF adjunto en el correo"
    upload_file, _meta = msg.attachments[0]
    upload_file.file.seek(0)
    raw = upload_file.file.read()
    content_type = upload_file.headers.get("content-type") if upload_file.headers else ""
    return upload_file.filename, content_type, raw


def test_webhook_pago_aprobado_envia_pdf_una_sola_vez_e_ignora_duplicado(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "")
    orden, _ = _crear_orden_demo(db_session, estado="pendiente", id_pago=None)
    email_cliente = orden.cliente.email

    fake_payment_api = MagicMock()
    fake_payment_api.get.return_value = {
        "status": 200,
        "response": {
            "id": 777111,
            "status": "approved",
            "currency_id": "ARS",
            "live_mode": True,
            "external_reference": str(orden.id),
            "transaction_amount": float(orden.total),
        },
    }
    fake_sdk = MagicMock()
    fake_sdk.payment.return_value = fake_payment_api
    send_mock = AsyncMock()

    with (
        patch.object(main_module, "mp_sdk", fake_sdk),
        patch.object(main_module, "_validar_firma_webhook", return_value="777111"),
        patch.object(main_module.fm, "send_message", send_mock),
    ):
        payload = {"type": "payment", "data": {"id": "777111"}}
        r1 = client.post("/webhook/mercadopago", json=payload)
        assert r1.status_code == 200

        # Webhook duplicado -> idempotente, NO reenvía correo
        r2 = client.post("/webhook/mercadopago", json=payload)
        assert r2.status_code == 200

    db_session.expire_all()
    orden_db = db_session.get(Orden, orden.id)
    assert orden_db.estado == "pagado"

    msgs_cliente = _extraer_mensajes_cliente(send_mock, email_cliente)
    assert len(msgs_cliente) == 1

    msg = msgs_cliente[0]
    assert f"Orden #{orden.id}" in msg.subject
    assert "ANULADO - REEMBOLSADO" not in msg.subject
    assert f"/api/ordenes/{orden.id}/comprobante.pdf?token=" in msg.body

    filename, content_type, pdf_bytes = _leer_pdf_adjunto(msg)
    assert filename == f"comprobante_orden_{orden.id}.pdf"
    assert content_type == "application/pdf"
    assert pdf_bytes.startswith(b"%PDF")
    texto = _extract_pdf_text(pdf_bytes)
    assert f"CMP-{orden.id:06d}" in texto
    assert "ANULADO - REEMBOLSADO" not in texto


def test_webhook_reembolso_envia_pdf_con_sello_anulado_una_sola_vez(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "")
    orden, producto = _crear_orden_demo(
        db_session, estado="pagado", id_pago="888222", cantidad=2
    )
    stock_inicial = producto.stock
    email_cliente = orden.cliente.email

    fake_payment_api = MagicMock()
    fake_payment_api.get.return_value = {
        "status": 200,
        "response": {
            "id": 888222,
            "status": "refunded",
            "currency_id": "ARS",
            "live_mode": True,
            "external_reference": str(orden.id),
            "transaction_amount": float(orden.total),
        },
    }
    fake_sdk = MagicMock()
    fake_sdk.payment.return_value = fake_payment_api
    send_mock = AsyncMock()

    with (
        patch.object(main_module, "mp_sdk", fake_sdk),
        patch.object(main_module, "_validar_firma_webhook", return_value="888222"),
        patch.object(main_module.fm, "send_message", send_mock),
    ):
        payload = {"type": "payment", "data": {"id": "888222"}}
        r1 = client.post("/webhook/mercadopago", json=payload)
        assert r1.status_code == 200

        # Webhook refunded duplicado -> NO reenvía correo ni duplica stock
        r2 = client.post("/webhook/mercadopago", json=payload)
        assert r2.status_code == 200

    db_session.expire_all()
    assert db_session.get(Orden, orden.id).estado == "reembolsado"
    assert db_session.get(Producto, producto.id).stock == stock_inicial + 2

    msgs_cliente = _extraer_mensajes_cliente(send_mock, email_cliente)
    assert len(msgs_cliente) == 1
    msg = msgs_cliente[0]
    assert "ANULADO - REEMBOLSADO" in msg.subject
    assert "ANULADO - REEMBOLSADO" in msg.body

    filename, content_type, pdf_bytes = _leer_pdf_adjunto(msg)
    assert filename == f"comprobante_orden_{orden.id}.pdf"
    assert content_type == "application/pdf"
    assert "ANULADO - REEMBOLSADO" in _extract_pdf_text(pdf_bytes)


def test_webhook_es_resiliente_si_smtp_lanza_excepcion(client, db_session, monkeypatch):
    monkeypatch.setattr(main_module, "ALERT_EMAIL_RECEIVER", "admin@example.com")
    orden, _ = _crear_orden_demo(db_session, estado="pendiente", id_pago=None)

    fake_payment_api = MagicMock()
    fake_payment_api.get.return_value = {
        "status": 200,
        "response": {
            "id": 999333,
            "status": "approved",
            "currency_id": "ARS",
            "live_mode": True,
            "external_reference": str(orden.id),
            "transaction_amount": float(orden.total),
        },
    }
    fake_sdk = MagicMock()
    fake_sdk.payment.return_value = fake_payment_api
    send_mock = AsyncMock(side_effect=RuntimeError("SMTP connection refused"))

    with (
        patch.object(main_module, "mp_sdk", fake_sdk),
        patch.object(main_module, "_validar_firma_webhook", return_value="999333"),
        patch.object(main_module.fm, "send_message", send_mock),
    ):
        r = client.post("/webhook/mercadopago", json={"type": "payment", "data": {"id": "999333"}})
        assert r.status_code == 200

    db_session.expire_all()
    assert db_session.get(Orden, orden.id).estado == "pagado"
    assert send_mock.call_count >= 1


def test_reembolso_admin_envia_pdf_anulado_y_es_idempotente(client, db_session):
    orden, producto = _crear_orden_demo(
        db_session, estado="pagado", id_pago="123456789", cantidad=3
    )
    stock_inicial = producto.stock
    email_cliente = orden.cliente.email

    fake_refund_api = MagicMock()
    fake_refund_api.create.return_value = {"status": 201, "response": {"id": 55}}
    fake_sdk = MagicMock()
    fake_sdk.refund.return_value = fake_refund_api
    send_mock = AsyncMock()

    with (
        patch.object(main_module, "mp_sdk", fake_sdk),
        patch.object(main_module.fm, "send_message", send_mock),
    ):
        r1 = client.post(
            f"/api/ordenes/{orden.id}/reembolso",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r1.status_code == 200
        data1 = r1.json()
        assert data1["status"] == "success"
        assert data1["comprobante_enviado"] is True

        # Reintento idempotente: no vuelve a enviar correo ni sumar stock
        r2 = client.post(
            f"/api/ordenes/{orden.id}/reembolso",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r2.status_code == 200
        assert r2.json()["comprobante_enviado"] is False

    db_session.expire_all()
    orden_db = db_session.get(Orden, orden.id)
    assert orden_db.estado == "reembolsado"
    assert orden_db.estado_envio is None
    assert db_session.get(Producto, producto.id).stock == stock_inicial + 3

    msgs_cliente = _extraer_mensajes_cliente(send_mock, email_cliente)
    assert len(msgs_cliente) == 1
    filename, content_type, pdf_bytes = _leer_pdf_adjunto(msgs_cliente[0])
    assert filename == f"comprobante_orden_{orden.id}.pdf"
    assert content_type == "application/pdf"
    assert "ANULADO - REEMBOLSADO" in _extract_pdf_text(pdf_bytes)


def test_reembolso_admin_resiliente_a_fallo_smtp_no_revierte_ni_falla_500(
    client, db_session
):
    orden, producto = _crear_orden_demo(
        db_session, estado="pagado", id_pago="555444333", cantidad=2
    )
    stock_inicial = producto.stock

    fake_refund_api = MagicMock()
    fake_refund_api.create.return_value = {"status": 201, "response": {"id": 99}}
    fake_sdk = MagicMock()
    fake_sdk.refund.return_value = fake_refund_api
    send_mock = AsyncMock(side_effect=RuntimeError("SMTP timeout"))

    with (
        patch.object(main_module, "mp_sdk", fake_sdk),
        patch.object(main_module.fm, "send_message", send_mock),
    ):
        r = client.post(
            f"/api/ordenes/{orden.id}/reembolso",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )

    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "success"
    assert body["comprobante_enviado"] is False

    db_session.expire_all()
    assert db_session.get(Orden, orden.id).estado == "reembolsado"
    assert db_session.get(Producto, producto.id).stock == stock_inicial + 2


def test_reenviar_comprobante_admin_permisos_estados_y_envio(client, db_session):
    orden_pendiente, _ = _crear_orden_demo(db_session, estado="pendiente", id_pago=None)
    orden_cancelada, _ = _crear_orden_demo(db_session, estado="cancelado", id_pago=None)
    orden_pagada, _ = _crear_orden_demo(db_session, estado="pagado")
    orden_reembolsada, _ = _crear_orden_demo(db_session, estado="reembolsado")

    # Requiere X-Admin-Token
    assert (
        client.post(f"/api/admin/ordenes/{orden_pagada.id}/reenviar-comprobante").status_code
        == 401
    )
    assert (
        client.post(
            "/api/admin/ordenes/999999/reenviar-comprobante",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        ).status_code
        == 404
    )

    # 409 en pendiente y cancelado
    for orden_no_elegible in (orden_pendiente, orden_cancelada):
        r = client.post(
            f"/api/admin/ordenes/{orden_no_elegible.id}/reenviar-comprobante",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r.status_code == 409

    # Éxito en pagado y reembolsado
    send_mock = AsyncMock()
    with patch.object(main_module.fm, "send_message", send_mock):
        r_pag = client.post(
            f"/api/admin/ordenes/{orden_pagada.id}/reenviar-comprobante",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r_pag.status_code == 200
        body_pag = r_pag.json()
        assert body_pag["comprobante_enviado"] is True
        assert body_pag["anulado"] is False
        assert body_pag["destinatario"] == orden_pagada.cliente.email

        r_reemb = client.post(
            f"/api/admin/ordenes/{orden_reembolsada.id}/reenviar-comprobante",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r_reemb.status_code == 200
        body_reemb = r_reemb.json()
        assert body_reemb["comprobante_enviado"] is True
        assert body_reemb["anulado"] is True

    assert send_mock.call_count == 2
    _, _, pdf_pag = _leer_pdf_adjunto(send_mock.call_args_list[0].args[0])
    _, _, pdf_reemb = _leer_pdf_adjunto(send_mock.call_args_list[1].args[0])
    assert "ANULADO - REEMBOLSADO" not in _extract_pdf_text(pdf_pag)
    assert "ANULADO - REEMBOLSADO" in _extract_pdf_text(pdf_reemb)

    # Error explícito 502 si falla SMTP en reenvío manual
    with patch.object(
        main_module.fm, "send_message", AsyncMock(side_effect=RuntimeError("SMTP error"))
    ):
        r_fail = client.post(
            f"/api/admin/ordenes/{orden_pagada.id}/reenviar-comprobante",
            headers={"X-Admin-Token": ADMIN_TOKEN},
        )
        assert r_fail.status_code == 502
