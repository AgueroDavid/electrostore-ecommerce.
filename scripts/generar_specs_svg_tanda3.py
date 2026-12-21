#!/usr/bin/env python3
"""
Tanda 3 — Generador de diagramas de Arquitectura/Despliegue (SAD) y
Diagramas de Secuencia de Diseño (DSD — Caja Blanca) en SVG UML 2.0 puro:

  Arquitectura y Despliegue (06-arquitectura-y-despliegue.md):
    1. docs/specs-svg/diagramas/06a-vista-logica.svg
    2. docs/specs-svg/diagramas/06b-vista-procesos.svg
    3. docs/specs-svg/diagramas/06c-vista-despliegue.svg

  Diseño de Interacciones — Caja Blanca (07-diseno-interacciones-y-grasp.md):
    4. docs/specs-svg/diagramas/07a-dsd-crear-orden.svg
    5. docs/specs-svg/diagramas/07b-dsd-webhook-pago.svg
    6. docs/specs-svg/diagramas/07c-dsd-reembolso.svg
    7. docs/specs-svg/diagramas/07d-dsd-eliminar-orden.svg

Lee en modo solo-lectura `docs/specs/06-arquitectura-y-despliegue.md` y
`docs/specs/07-diseno-interacciones-y-grasp.md` sin modificar `docs/specs/`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from uml_larman_svg import COLOR_HEADER_FILL, COLOR_SURFACE, LarmanDiagram  # noqa: E402

SPECS_DIR = REPO_ROOT / "docs" / "specs"
OUT_DIR = REPO_ROOT / "docs" / "specs-svg" / "diagramas"


def _verificar_fuentes() -> None:
    md06 = (SPECS_DIR / "06-arquitectura-y-despliegue.md").read_text(encoding="utf-8")
    for token in ("ADR-06", "Reverse Proxy", "AsyncIOScheduler", "uq_ordenes_idempotency_key"):
        assert token in md06, f"Falta {token} en 06-arquitectura-y-despliegue.md"

    md07 = (SPECS_DIR / "07-diseno-interacciones-y-grasp.md").read_text(encoding="utf-8")
    for token in ("Polymorphism", "ClienteRepository", "DSD-03a", "DSD-03b"):
        assert token in md07, f"Falta {token} en 07-diseno-interacciones-y-grasp.md"


# ======================================================================
# 06a — Vista Lógica (Paquetes y Componentes UML)
# ======================================================================
def generar_06a_vista_logica() -> Path:
    d = LarmanDiagram(
        title="ElectroStore — Vista Lógica: Capas y Componentes (UML 2.0)",
        subtitle="Arquitectura actual: Next.js 16.5.3 standalone (CSP/HSTS) + FastAPI (admin_auth CSRF, file_validation 25 MB, fail-fast) + PostgreSQL 15",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Paquete 1: Presentación (arriba)
    p_pres = d.uml_package(0, 82, 1360, 148, "Capa de Presentación (frontend/src/ + next.config.ts)", fill="#F8FAFC")
    fe_cat = d.uml_component(28, 124, "Tienda Pública y PDP Modular", subtitle_lines=["Next.js 16.5.3 + CSP/HSTS + SSR OG", "Banners sin // ni ctrl chars"], min_width=325)
    fe_chk = d.uml_component(450, 124, "Checkout y Mis Compras", subtitle_lines=["init_point TLDs MP (sin user/port)", "Consulta puntual orden_id + email"], min_width=330)
    fe_adm = d.uml_component(885, 124, "Panel de Administración (/admin)", subtitle_lines=["Cookie HttpOnly + Origin CSRF", "Inventario, TechSpecs, Banners, Undo"], min_width=375)

    # Paquete 2: Capa API y Seguridad
    p_api = d.uml_package(0, 266, 1360, 146, "Capa API y Seguridad (backend/app/main.py + security/)", fill="#F8FAFC")
    c_cors = d.uml_component(28, 312, "CORS + TrustedHost", subtitle_lines=["Proxy Headers + Security Headers"], min_width=220)
    c_rl = d.uml_component(295, 312, "SlowAPIMiddleware", subtitle_lines=["Global 200/min + límites ruta"], min_width=235)
    c_rts = d.uml_component(575, 312, "Endpoints REST FastAPI", subtitle_lines=["47 rutas + fail-fast + logs sin PII"], min_width=265)
    c_auth = d.uml_component(885, 312, "admin_auth.py", subtitle_lines=["Cookie HttpOnly + CSRF Origin 403"], min_width=185)
    c_hmac = d.uml_component(1095, 312, "Seguridad y Archivos", subtitle_lines=["Webhook 300s + file_validation 25MB"], min_width=245)

    # Paquete 3: Lógica de Negocio (Monolito actual + comprobante_pdf.py)
    p_biz = d.uml_package(0, 452, 1360, 154, "Lógica de Negocio y Automatización (backend/app/main.py + comprobante_pdf.py)", fill="#FFFBEB")
    b_ord = d.uml_component(24, 498, "Checkout y Reservas", subtitle_lines=["Sin producto_id dup + Idem >= 16", "FOR UPDATE + compensación"], min_width=240)
    b_pay = d.uml_component(288, 498, "Pagos y Reembolsos", subtitle_lines=["confirmar_orden_pagada", "reembolsar_orden + SMTP PDF"], min_width=240)
    b_cat = d.uml_component(552, 498, "Catálogo, Banners y Excel", subtitle_lines=["Imágenes post-commit + Specs 32KB", "openpyxl read_only (5MB / 5000)"], min_width=235)
    b_pdf = d.uml_component(812, 498, "Documentos PDF (fpdf2)", subtitle_lines=["comprobante_pdf.py (A4 + HMAC)", "+ Etiqueta térmica 100x150 mm"], min_width=255)
    b_sch = d.uml_component(1090, 498, "Scheduler y Cron", subtitle_lines=["AsyncIOScheduler (TTL / 08:00)", "+ backend/verificar_stock.py"], min_width=248)

    # Paquete 4 (abajo izquierda): Persistencia
    p_data = d.uml_package(0, 656, 620, 260, "Capa de Persistencia (backend/app/db/session.py)", fill="#F8FAFC")
    d_orm = d.uml_component(28, 702, "SQLAlchemy 2.0 ORM", subtitle_lines=["7 modelos + Pool (psycopg2-binary)", "psycopg2 directo en mis-pedidos"], min_width=265)
    d_pg = d.uml_database(360, 700, "PostgreSQL 15", subtitle_lines=["ecommerce_db (127.0.0.1:5433)", "FOR UPDATE / no-new-privileges"], min_width=225)
    d_fs = d.uml_database(28, 810, "Disco Local", subtitle_lines=["backend/static/images/ (no symlink)"], min_width=240, fill="#F1F5F9")

    # Paquete 5 (abajo derecha): Integraciones Externas
    p_ext = d.uml_package(670, 656, 690, 260, "Integraciones Externas (HTTPS / TLS)", fill="#F8FAFC")
    e_mp = d.uml_component(700, 702, "Mercado Pago SDK", stereotype="«external»", subtitle_lines=["Preferencias, Pago, Reembolso"], min_width=290, fill="#EFF6FF")
    e_and = d.uml_component(1035, 702, "Andreani (andreani.py)", stereotype="«external»", subtitle_lines=["httpx async timeout 10s (config)"], min_width=295, fill="#EFF6FF")
    e_smtp = d.uml_component(700, 810, "Servicio SMTP", stereotype="«external»", subtitle_lines=["FastMail / smtplib (html.escape + PDF)"], min_width=290, fill="#EFF6FF")
    e_geo = d.uml_component(1035, 810, "API Georef", stereotype="«external»", subtitle_lines=["datos.gob.ar (desde Checkout)"], min_width=295, fill="#EFF6FF")

    # ---- Conectores limpios ----
    # Presentación -> API
    d.uml_connector([(fe_cat.cx, fe_cat.bottom), (fe_cat.cx, p_api.top + 26)], label="REST / /static", label_pos=(fe_cat.cx + 52, 248))
    d.uml_connector([(fe_chk.cx, fe_chk.bottom), (fe_chk.cx, p_api.top + 26)], label="REST + Idempotency-Key", label_pos=(fe_chk.cx + 84, 248))
    d.uml_connector([(fe_adm.cx, fe_adm.bottom), (fe_adm.cx, p_api.top + 26)], label="REST + Cookie HttpOnly", label_pos=(fe_adm.cx + 80, 248))

    # Checkout -> Georef (corredor derecho limpio)
    d.uml_connector(
        [(fe_chk.right, fe_chk.cy), (1395, fe_chk.cy), (1395, e_geo.cy), (e_geo.right + 2, e_geo.cy)],
        label="HTTPS directo (localidades)",
        label_pos=(1395, 430),
        label_anchor="end",
        dashed=True,
    )

    # Flujo interno API
    d.uml_connector([(c_cors.right, c_cors.cy), (c_rl.left - 2, c_rl.cy)])
    d.uml_connector([(c_rl.right, c_rl.cy), (c_rts.left - 2, c_rts.cy)])
    d.uml_connector([(c_rts.right, c_rts.cy), (c_auth.left - 2, c_auth.cy)], dashed=True)
    d.uml_connector([(c_auth.right, c_auth.cy), (c_hmac.left - 2, c_hmac.cy)], dashed=True)

    # StaticFiles -> Disco Local (lectura /static/images/* por corredor izquierdo)
    d.uml_connector(
        [(c_cors.left, c_cors.cy), (-28, c_cors.cy), (-28, d_fs.cy), (d_fs.left - 2, d_fs.cy)],
        label="Lectura /static/images/*",
        label_pos=(-28, 624),
        label_anchor="start",
    )

    # API -> Lógica de Negocio
    d.uml_connector([(c_rts.cx, c_rts.bottom), (c_rts.cx, p_biz.top + 26)])

    # Lógica de Negocio -> Persistencia y Externos
    d.uml_connector([(b_ord.cx, b_ord.bottom), (b_ord.cx, p_data.top + 26)], label="TX ACID / FOR UPDATE", label_pos=(b_ord.cx + 76, 632))
    d.uml_connector([(b_cat.cx, b_cat.bottom), (b_cat.cx, 622), (d_fs.cx + 40, 622), (d_fs.cx + 40, d_fs.top - 2)], dashed=True)
    d.uml_connector([(d_orm.right, d_orm.cy), (d_pg.left - 2, d_pg.cy)], label="TCP 5433", label_pos=((d_orm.right + d_pg.left) / 2.0, d_orm.cy - 10))
    d.uml_connector([(b_pay.cx, b_pay.bottom), (b_pay.cx, 625), (e_mp.cx - 40, 625), (e_mp.cx - 40, e_mp.top - 2)], label="MP / SMTP", label_pos=(665, 616))
    d.uml_connector([(b_sch.cx, b_sch.bottom), (b_sch.cx, 625), (e_and.cx, 625), (e_and.cx, e_and.top - 2)], dashed=True)

    out_path = OUT_DIR / "06a-vista-logica.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 06b — Vista de Procesos y Concurrencia
# ======================================================================
def generar_06b_vista_procesos() -> Path:
    d = LarmanDiagram(
        title="ElectroStore — Vista de Procesos y Concurrencia (UML 2.0)",
        subtitle="Convivencia de Uvicorn asyncio, Threadpool, BackgroundTasks, AsyncIOScheduler y bloqueos FOR UPDATE en PostgreSQL 15",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Paquete 1: Proceso Uvicorn (izquierda)
    d.uml_package(0, 86, 470, 560, "Proceso Uvicorn (Single-Worker — Event Loop asyncio)", fill="#F8FAFC")
    u_async = d.uml_component(28, 132, "Rutas Asíncronas (async def)", subtitle_lines=["POST /api/ordenes, Webhook, Cotizar"], min_width=410)
    u_sync = d.uml_component(28, 224, "Rutas Síncronas (Threadpool Starlette)", subtitle_lines=["Catálogo, PDFs, Reembolso, Admin"], min_width=410)
    u_bg = d.uml_component(28, 316, "FastAPI BackgroundTasks", subtitle_lines=["Alertas SMTP post-COMMIT sin bloquear HTTP"], min_width=410, fill="#EFF6FF")
    u_aps = d.uml_component(28, 412, "AsyncIOScheduler", subtitle_lines=["max_instances=1, coalesce=True"], min_width=190, fill="#FFFBEB")
    u_thr = d.uml_component(244, 412, "asyncio.to_thread()", subtitle_lines=["liberar_ordenes_expiradas (5 min)"], min_width=195, fill="#FFFBEB")
    u_stk = d.uml_component(28, 520, "revision_diaria_stock (Diario 08:00)", subtitle_lines=["1. Consulta stock < 5  →  2. Envía reporte SMTP"], min_width=410, fill="#FFFBEB")

    # Paquete 2: PostgreSQL 15 (centro-arriba)
    d.uml_package(640, 86, 410, 290, "PostgreSQL 15 (Control ACID)", fill="#F8FAFC")
    p_tx = d.uml_database(672, 134, "Transacciones FOR UPDATE", subtitle_lines=["Bloqueo Orden + Productos", "ORDER BY Producto.id (sin deadlocks)"], min_width=346)
    p_uq = d.uml_component(672, 272, "Índice Único Parcial", stereotype="«constraint»", subtitle_lines=["uq_ordenes_idempotency_key"], min_width=346, fill="#EFF6FF")

    # Paquete 3: Servicios Externos (centro-abajo)
    d.uml_package(640, 426, 410, 220, "Servicios Externos (Red I/O)", fill="#F8FAFC")
    e_mp = d.uml_component(672, 474, "Mercado Pago / Andreani", stereotype="«external»", subtitle_lines=["Checkout Pro, Pagos, Reembolsos, Tarifas"], min_width=346, fill="#EFF6FF")
    e_sm = d.uml_component(672, 558, "Servidor SMTP (TLS 587 / SSL)", stereotype="«external»", subtitle_lines=["Alertas venta, stock bajo/agotado, diario"], min_width=346, fill="#EFF6FF")

    # ---- Conectores ----
    # Async -> PG y Async -> Externos (fuera de TX de stock)
    d.uml_connector([(u_async.right, u_async.cy - 10), (p_tx.left - 2, p_tx.cy - 22)], label="TX breve de reserva", label_pos=(555, 148))
    d.uml_connector([(u_async.right, u_async.cy + 14), (565, u_async.cy + 14), (565, e_mp.cy - 16), (e_mp.left - 2, e_mp.cy - 16)], label="Red fuera de TX de stock", label_pos=(565, 294))

    # Async -> BackgroundTasks -> SMTP
    d.uml_connector([(u_async.cx - 120, u_async.bottom), (u_async.cx - 120, u_bg.top - 2)], dashed=True)
    d.uml_connector([(u_bg.right, u_bg.cy), (528, u_bg.cy), (528, e_sm.cy - 12), (e_sm.left - 2, e_sm.cy - 12)], label="Post-COMMIT", label_pos=(528, 495))

    # Sync -> PG y Excepción controlada procesarReembolso -> MP
    d.uml_connector([(u_sync.right, u_sync.cy - 10), (p_tx.left - 2, p_tx.cy + 10)])
    d.uml_connector(
        [(u_sync.right, u_sync.cy + 14), (602, u_sync.cy + 14), (602, e_mp.cy + 12), (e_mp.left - 2, e_mp.cy + 12)],
        label=["Excepción (ADR-02):", "reembolso retiene", "FOR UPDATE en Orden"],
        label_pos=(595, 365),
        dashed=True,
    )

    # APS -> to_thread -> PG
    d.uml_connector([(u_aps.right, u_aps.cy), (u_thr.left - 2, u_thr.cy)])
    d.uml_connector([(u_thr.right, u_thr.cy), (502, u_thr.cy), (502, p_tx.cy + 36), (p_tx.left - 2, p_tx.cy + 36)], label="TTL 30 min", label_pos=(502, 232))

    # APS -> revision_diaria_stock -> 1) PG, 2) SMTP
    d.uml_connector([(u_aps.cx, u_aps.bottom), (u_aps.cx, u_stk.top - 2)])
    d.uml_connector(
        [(u_stk.right, u_stk.cy - 12), (486, u_stk.cy - 12), (486, p_uq.bottom + 24), (p_tx.cx + 120, p_uq.bottom + 24), (p_tx.cx + 120, p_tx.bottom + 2)],
        label="1. SELECT stock < 5",
        label_pos=(580, 412),
    )
    d.uml_connector(
        [(u_stk.right, u_stk.cy + 14), (e_sm.left - 2, e_sm.cy + 14)],
        label="2. Si hay críticos: SMTP",
        label_pos=(555, 610),
    )

    # Nota de regla ADR-06
    d.uml_note(
        0,
        674,
        [
            "Invariante de concurrencia (ADR-02 / ADR-06):",
            "• En v1 single-worker, AsyncIOScheduler y slowapi operan dentro del único proceso Uvicorn; PostgreSQL serializa transacciones vía FOR UPDATE ordenado por Producto.id.",
        ],
        min_width=1050,
    )

    out_path = OUT_DIR / "06b-vista-procesos.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 06c — Vista de Despliegue (Nodos 3D UML reales)
# ======================================================================
def generar_06c_vista_despliegue() -> Path:
    d = LarmanDiagram(
        title="ElectroStore — Vista de Despliegue (UML 2.0 — Nodos 3D)",
        subtitle="Topología física real: Navegadores, Reverse Proxy TLS (PUBLIC_API_URL), Host v1, Docker PostgreSQL 15 y Servicios Externos",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Columna 1: Dispositivos de Usuarios
    n_cli = d.uml_node_3d(0, 100, 225, 110, "Navegador Cliente", stereotype="«device»")
    d.text_label(n_cli.cx, n_cli.top + 66, "Tienda / PDP+OG / Favoritos", size=10.8, anchor="middle", fill="#475569")
    d.text_label(n_cli.cx, n_cli.top + 84, "Checkout / Mis Compras", size=10.8, anchor="middle", fill="#475569")

    n_adm = d.uml_node_3d(0, 260, 225, 110, "Navegador Admin", stereotype="«device»")
    d.text_label(n_adm.cx, n_adm.top + 66, "Cookie HttpOnly + Origin CSRF", size=10.5, anchor="middle", fill="#475569")

    # Columna 2: Borde / Terminación TLS
    n_px = d.uml_node_3d(325, 165, 250, 145, "Reverse Proxy / Túnel", stereotype="«edge / TLS»", fill="#EFF6FF")
    d.text_label(n_px.cx, n_px.top + 68, "Nginx / Caddy / Cloudflare Tunnel", size=11.0, anchor="middle", fill="#334155")
    d.text_label(n_px.cx, n_px.top + 88, "Terminación HTTPS (HSTS)", size=11.0, bold=True, anchor="middle", fill="#1D4ED8")
    d.text_label(n_px.cx, n_px.top + 106, "FORWARDED_ALLOW_IPS acotado", size=10.5, anchor="middle", fill="#475569")

    # Columna 3: Host de Aplicación (Single-Worker v1 · non-root · RO)
    n_host = d.uml_node_3d(685, 86, 330, 395, "Contenedores App (non-root RO)", stereotype="«executionEnvironment»", fill="#F8FAFC")
    c_next = d.uml_component(715, 152, "Next.js 16.5.3 standalone (nextjs)", subtitle_lines=[":3000 · CSP/HSTS · sin devDeps"], min_width=270)
    c_fast = d.uml_component(715, 240, "FastAPI / Uvicorn (appuser)", subtitle_lines=[":8000 · --proxy-headers · fail-fast"], min_width=270, fill="#EFF6FF")
    c_vol = d.uml_database(715, 332, "Volumen Local", subtitle_lines=["static/images/ (RW)"], min_width=130, fill="#F1F5F9")
    c_cron = d.uml_component(860, 336, "Cron Externo", stereotype="«opcional»", subtitle_lines=["verificar_stock.py"], min_width=125)

    # Contenedor Docker PostgreSQL (debajo del Host)
    n_dock = d.uml_node_3d(685, 545, 330, 145, "Docker: ecommerce_db", stereotype="«container»", fill="#EFF6FF")
    d.text_label(n_dock.cx, n_dock.top + 68, "PostgreSQL 15 (no-new-privileges)", size=11.2, bold=True, anchor="middle", fill="#0F172A")
    d.text_label(n_dock.cx, n_dock.top + 88, "Solo 127.0.0.1:5433 → 5432 (.env)", size=10.8, anchor="middle", fill="#334155")
    d.text_label(n_dock.cx, n_dock.top + 108, "Volumen persistente: postgres_data", size=11.0, anchor="middle", fill="#475569")

    # Columna 4: Servicios Externos (HTTPS / TLS)
    n_cloud = d.uml_node_3d(1130, 86, 295, 625, "Servicios Externos", stereotype="«cloud / HTTPS»", fill="#F8FAFC")
    x_mp = d.uml_component(1156, 146, "Mercado Pago", stereotype="«external»", subtitle_lines=["Checkout Pro + Webhooks HMAC"], min_width=242, fill="#EFF6FF")
    x_and = d.uml_component(1156, 238, "Andreani API", stereotype="«external»", subtitle_lines=["Tarifas QA / Producción"], min_width=242, fill="#EFF6FF")
    x_sm = d.uml_component(1156, 330, "Servidor SMTP", stereotype="«external»", subtitle_lines=["STARTTLS 587 / PDF adjunto"], min_width=242, fill="#EFF6FF")
    x_geo = d.uml_component(1156, 422, "API Georef", stereotype="«external»", subtitle_lines=["apis.datos.gob.ar"], min_width=242, fill="#EFF6FF")
    x_cdn = d.uml_component(1156, 514, "CDNs Externos", stereotype="«external»", subtitle_lines=["URLs https:// (resolveImageUrl)"], min_width=242, fill="#EFF6FF")
    x_bot = d.uml_component(1156, 606, "Bots Open Graph", stereotype="«external»", subtitle_lines=["WhatsApp / Telegram (SSR OG)"], min_width=242, fill="#EFF6FF")

    # ---- Conectores físicos ----
    d.uml_connector([(n_cli.right, n_cli.cy), (n_px.left - 2, n_px.cy - 20)], label="HTTPS", label_pos=(278, 178))
    d.uml_connector([(n_adm.right, n_adm.cy), (n_px.left - 2, n_px.cy + 24)], label="HTTPS + Cookie", label_pos=(278, 294))

    d.uml_connector([(n_px.right, n_px.cy - 26), (c_next.left - 2, c_next.cy)], label=":3000", label_pos=(632, 198))
    d.uml_connector([(n_px.right, n_px.cy + 26), (c_fast.left - 2, c_fast.cy)], label=":8000", label_pos=(632, 266))

    d.uml_connector([(c_next.cx, c_next.bottom), (c_fast.cx, c_fast.top - 2)], label="SSR / generateMetadata", label_pos=(c_next.cx + 76, 226), dashed=True)
    d.uml_connector([(c_fast.cx - 50, c_fast.bottom), (c_vol.cx, c_vol.top - 2)])

    # Host -> Docker PostgreSQL
    d.uml_connector([(n_host.cx, n_host.bottom), (n_dock.cx, n_dock.top - 16)], label="TCP 5433 (SQLAlchemy / psycopg2)", label_pos=(n_host.cx + 108, 522))

    # Backend -> Externos y Webhooks MP -> Reverse Proxy
    d.uml_connector([(c_fast.right, c_fast.cy - 12), (x_mp.left - 2, x_mp.cy + 10)], label="HTTPS", label_pos=(1075, 214))
    d.uml_connector([(c_fast.right, c_fast.cy + 4), (x_and.left - 2, x_and.cy)], label="HTTPS", label_pos=(1075, 272))
    d.uml_connector([(c_fast.right, c_fast.cy + 20), (1065, c_fast.cy + 20), (1065, x_sm.cy), (x_sm.left - 2, x_sm.cy)], label="TLS 587", label_pos=(1078, 352))

    # Bots Open Graph -> Reverse Proxy (por abajo)
    d.uml_connector(
        [(x_bot.cx, x_bot.bottom), (x_bot.cx, 738), (n_px.cx, 738), (n_px.cx, n_px.bottom + 2)],
        label="GET /productos/{id} (Open Graph SSR)",
        label_pos=((x_bot.cx + n_px.cx) / 2.0, 728),
        dashed=True,
    )

    # Webhook entrante MP -> Reverse Proxy (por arriba)
    d.uml_connector(
        [(x_mp.cx, x_mp.top), (x_mp.cx, 66), (n_px.cx, 66), (n_px.cx, n_px.top - 16)],
        label="Webhook HTTPS + HMAC (PUBLIC_API_URL)",
        label_pos=((x_mp.cx + n_px.cx) / 2.0, 56),
        dashed=True,
    )

    # Nota de escalabilidad ADR-06
    d.uml_note(
        0,
        565,
        [
            "Nota de despliegue (ADR-06 — Single-Worker v1):",
            "• Para escalar a múltiples workers se requiere: Redis para slowapi,",
            "  cron/worker dedicado fuera de Uvicorn y Object Storage para imágenes.",
        ],
        min_width=590,
    )

    out_path = OUT_DIR / "06c-vista-despliegue.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 07a — DSD-01: crearOrden (Caja Blanca)
# ======================================================================
def generar_07a_dsd_crear_orden() -> Path:
    d = LarmanDiagram(
        title="DSD-01 — crearOrden (CO-01 — Diseño Caja Blanca)",
        subtitle="Colaboración GRASP/GoF: Controller → OrdenService → LogisticaPort → InventarioService → ClienteRepository → OrdenRepository → PasarelaPagoPort",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_r, x_os, x_lp, x_is, x_cr, x_or, x_pp = 95.0, 315.0, 565.0, 815.0, 1045.0, 1275.0, 1525.0
    top_y = 92.0

    m_req = 204.0
    m_bus_req = m_req + 42.0       # 246
    m_bus_res = m_bus_req + 40.0   # 286

    alt1_y = m_bus_res + 22.0      # 308
    m_id1 = alt1_y + 56.0          # 364
    div_409 = m_id1 + 24.0         # 388
    m_409 = div_409 + 56.0         # 444
    div_new = m_409 + 24.0         # 468

    opt_lp_y = div_new + 34.0      # 502
    m_lp_req = opt_lp_y + 56.0     # 558
    m_lp_res = m_lp_req + 40.0     # 598
    opt_lp_end = m_lp_res + 24.0   # 622

    opt_tx_y = opt_lp_end + 18.0   # 640
    m_res_req = opt_tx_y + 56.0    # 696
    note_is_y = m_res_req + 18.0   # 714 (h~36 -> 750)

    alt_st_y = note_is_y + 54.0    # 768
    m_res_ok = alt_st_y + 56.0     # 824

    opt_cr_y = m_res_ok + 22.0     # 846
    m_cr_req = opt_cr_y + 56.0     # 902
    m_cr_res = m_cr_req + 40.0     # 942
    opt_cr_end = m_cr_res + 24.0   # 966

    m_or_cre = opt_cr_end + 42.0   # 1008
    div_err = m_or_cre + 24.0      # 1032
    m_st_err = div_err + 56.0      # 1088
    m_400 = m_st_err + 42.0        # 1130
    alt_st_end = m_400 + 24.0      # 1154
    opt_tx_end = alt_st_end + 18.0  # 1172

    opt_pp_y = opt_tx_end + 22.0   # 1194
    m_pp_req = opt_pp_y + 56.0     # 1250
    alt_pp_y = m_pp_req + 22.0     # 1272
    m_pp_ok = alt_pp_y + 56.0      # 1328
    m_or_sav = m_pp_ok + 42.0      # 1370
    m_201 = m_or_sav + 42.0        # 1412
    div_pp_er = m_201 + 24.0       # 1436
    m_pp_er = div_pp_er + 56.0     # 1492
    m_503 = m_pp_er + 42.0         # 1534
    alt_pp_end = m_503 + 24.0      # 1558
    opt_pp_end = alt_pp_end + 18.0  # 1576
    alt1_end = opt_pp_end + 18.0   # 1594
    bot_y = alt1_end + 28.0        # 1622

    d.seq_lifeline(x_r, top_y, bot_y, ":OrdenesRouter", stereotype="«controller»", min_width=145)
    d.seq_lifeline(x_os, top_y, bot_y, ":OrdenService", stereotype="«service»", min_width=145)
    d.seq_lifeline(x_lp, top_y, bot_y, ["LogisticaPort", "(AndreaniAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=175)
    d.seq_lifeline(x_is, top_y, bot_y, ":InventarioService", stereotype="«service»", min_width=155)
    d.seq_lifeline(x_cr, top_y, bot_y, ":ClienteRepository", stereotype="«repository»", min_width=155)
    d.seq_lifeline(x_or, top_y, bot_y, ":OrdenRepository", stereotype="«repository»", min_width=155)
    d.seq_lifeline(x_pp, top_y, bot_y, ["PasarelaPagoPort", "(MercadoPagoAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=195)

    d.seq_activation(x_os, m_req - 4, alt1_end - 8)
    d.seq_message(x_r, x_os - 6, m_req, "crearOrden(payload, idempotencyKey)", kind="sync")
    d.seq_message(x_os + 6, x_or, m_bus_req, "buscarPorIdempotencyKey(idempotencyKey)", kind="sync", label_x=(x_os + x_or) / 2.0)
    d.seq_message(x_or, x_os + 6, m_bus_res, "ordenExistente | None", kind="return", label_x=(x_os + x_or) / 2.0)

    d.seq_frame(
        20,
        alt1_y,
        1605,
        alt1_end - alt1_y,
        "alt",
        guard="ordenExistente con enlace de pago vigente",
        dividers=[
            (div_409, "ordenExistente en estado distinto de pendiente"),
            (div_new, "Orden nueva o reanudación válida en pendiente"),
        ],
    )
    d.seq_message(x_os - 6, x_r, m_id1, "OrdenCheckoutDTO(ordenId, enlacePago, comprobanteToken)", kind="return")
    d.seq_message(x_os - 6, x_r, m_409, "ConflictoEstadoError (409)", kind="return")

    d.seq_frame(238, opt_lp_y, 432, opt_lp_end - opt_lp_y, "opt", guard="ordenExistente == None y envio_domicilio", guard_x=335.0)
    d.seq_message(x_os + 6, x_lp, m_lp_req, "cotizarEnvio(cp, peso, valor)", kind="sync")
    d.seq_message(x_lp, x_os + 6, m_lp_res, "CotizacionEnvio(costo, plazo)", kind="return")

    d.seq_frame(40, opt_tx_y, 1345, opt_tx_end - opt_tx_y, "opt", guard="ordenExistente == None — Transacción ACID (BEGIN ... COMMIT/ROLLBACK)")
    d.seq_activation(x_is, m_res_req - 4, m_st_err + 4)
    d.seq_message(x_os + 6, x_is - 6, m_res_req, "reservarStock(cantidadesConsolidadas)", kind="sync", label_x=(x_os + x_is) / 2.0)
    d.seq_note_right(x_is, note_is_y, "SELECT productos ORDER BY id FOR UPDATE | valida activo y stock >= cant", gap=18.0, min_width=400)

    d.seq_frame(
        58,
        alt_st_y,
        1308,
        alt_st_end - alt_st_y,
        "alt",
        guard="Productos activos y stock suficiente",
        dividers=[(div_err, "Producto inactivo o stock insuficiente")],
    )
    d.seq_message(x_is - 6, x_os + 6, m_res_ok, "productosBloqueados (stock descontado)", kind="return", label_x=(x_os + x_is) / 2.0)

    d.seq_frame(242, opt_cr_y, 883, opt_cr_end - opt_cr_y, "opt", guard="payload.clienteEmail presente", guard_x=335.0)
    d.seq_message(x_os + 6, x_cr, m_cr_req, "buscarOCrearPorEmail(datosCliente)", kind="sync", label_x=(x_os + x_cr) / 2.0)
    d.seq_message(x_cr, x_os + 6, m_cr_res, "cliente", kind="return", label_x=(x_os + x_cr) / 2.0)

    d.seq_message(x_os + 6, x_or, m_or_cre, "crearOrdenConItems(cliente, items, envio, total, idempotencyKey) [COMMIT]", kind="sync", label_x=(x_os + x_or) / 2.0)

    d.seq_message(x_is - 6, x_os + 6, m_st_err, "StockInsuficienteError [ROLLBACK íntegro]", kind="return", label_x=(x_os + x_is) / 2.0)
    d.seq_message(x_os - 6, x_r, m_400, "ErrorDisponibilidad (400)", kind="return")

    d.seq_frame(40, opt_pp_y, 1565, opt_pp_end - opt_pp_y, "opt", guard="Reserva confirmada o reanudación pendiente (fuera del lock de stock — ADR-02)")
    d.seq_message(x_os + 6, x_pp, m_pp_req, "crearPreferenciaCobro(nuevaOrden, comprobanteToken, ttlMinutos = 30)", kind="sync", label_x=(x_os + x_pp) / 2.0)

    d.seq_frame(
        58,
        alt_pp_y,
        1528,
        alt_pp_end - alt_pp_y,
        "alt",
        guard="Preferencia creada",
        dividers=[(div_pp_er, "Falla de pasarela (502 / 503)")],
    )
    d.seq_message(x_pp, x_os + 6, m_pp_ok, "PreferenciaDTO(preferenciaId, enlacePago)", kind="return", label_x=(x_os + x_pp) / 2.0)
    d.seq_message(x_os + 6, x_or, m_or_sav, "guardarDatosPreferencia(ordenId, preferenciaId, enlacePago)", kind="sync", label_x=(x_os + x_or) / 2.0)
    d.seq_message(x_os - 6, x_r, m_201, "OrdenCheckoutDTO(ordenId, enlacePago, comprobanteToken — 201)", kind="return")

    d.seq_message(x_pp, x_os + 6, m_pp_er, "PasarelaError (conserva reserva para reintento o TTL 30 min)", kind="return", label_x=(x_os + x_pp) / 2.0)
    d.seq_message(x_os - 6, x_r, m_503, "ErrorReintentable (502 / 503)", kind="return")

    out_path = OUT_DIR / "07a-dsd-crear-orden.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 07b — DSD-02: procesarWebhookPago (Caja Blanca)
# ======================================================================
def generar_07b_dsd_webhook_pago() -> Path:
    d = LarmanDiagram(
        title="DSD-02 — procesarWebhookPago (CO-02 — Diseño Caja Blanca)",
        subtitle="Validación HMAC temprana, verificación en PasarelaPagoPort, transacciones ACID y envío post-COMMIT vía CorreoPort",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_wr, x_wsv, x_ps, x_pp, x_os, x_is, x_ns, x_cp = (
        90.0,
        305.0,
        525.0,
        785.0,
        1030.0,
        1255.0,
        1475.0,
        1710.0,
    )
    top_y = 92.0

    m_val = 206.0
    alt1_y = m_val + 22.0           # 228
    m_403 = alt1_y + 56.0           # 284
    div_sig = m_403 + 24.0          # 308
    m_sig_ok = div_sig + 56.0       # 364
    m_ps_req = m_sig_ok + 42.0      # 406
    m_pp_get = m_ps_req + 42.0      # 448

    alt2_y = m_pp_get + 22.0        # 470
    m_get_er1 = alt2_y + 56.0       # 526
    m_get_er2 = m_get_er1 + 42.0    # 568
    div_get_ok = m_get_er2 + 24.0   # 592
    m_get_ok = div_get_ok + 56.0    # 648

    alt3_y = m_get_ok + 22.0        # 670
    m_conf_req = alt3_y + 56.0      # 726

    alt4_y = m_conf_req + 22.0      # 748
    m_conf_ok = alt4_y + 56.0       # 804
    m_ev_req = m_conf_ok + 42.0     # 846
    m_ev_res = m_ev_req + 40.0      # 886
    m_ns_enq = m_ev_res + 42.0      # 928
    m_cp_snd = m_ns_enq + 40.0      # 968
    m_wh_ok = m_cp_snd + 42.0       # 1010

    div_idemp = m_wh_ok + 24.0      # 1034
    m_id_res = div_idemp + 56.0     # 1090
    m_id_wh = m_id_res + 42.0       # 1132

    div_noap = m_id_wh + 24.0       # 1156
    m_ref_req = div_noap + 56.0     # 1212
    alt_ref_y = m_ref_req + 22.0    # 1234
    m_ref_ok1 = alt_ref_y + 56.0    # 1290
    m_ref_ok2 = m_ref_ok1 + 42.0    # 1332
    div_ref_er = m_ref_ok2 + 24.0   # 1356
    m_ref_er1 = div_ref_er + 56.0   # 1412
    m_ref_er2 = m_ref_er1 + 42.0    # 1454
    alt_ref_end = m_ref_er2 + 24.0  # 1478
    alt4_end = alt_ref_end + 18.0   # 1496

    div_rej = alt4_end + 18.0       # 1514
    m_rej_1 = div_rej + 56.0        # 1570
    m_rej_2 = m_rej_1 + 40.0        # 1610
    m_rej_3 = m_rej_2 + 42.0        # 1652

    div_chg = m_rej_3 + 24.0        # 1676
    m_chg_1 = div_chg + 56.0        # 1732
    m_chg_2 = m_chg_1 + 40.0        # 1772
    m_chg_2b = m_chg_2 + 40.0       # 1812
    m_chg_2c = m_chg_2b + 40.0      # 1852
    m_chg_3 = m_chg_2c + 42.0       # 1894

    div_pnd = m_chg_3 + 24.0        # 1918
    m_pnd = div_pnd + 56.0          # 1974

    alt3_end = m_pnd + 24.0         # 1998
    alt2_end = alt3_end + 18.0      # 2016
    alt1_end = alt2_end + 18.0      # 2034
    bot_y = alt1_end + 28.0         # 2062

    d.seq_lifeline(x_wr, top_y, bot_y, ":WebhookRouter", stereotype="«controller»", min_width=145)
    d.seq_lifeline(x_wsv, top_y, bot_y, [":WebhookSignature", "Verifier"], stereotype="«security»", min_width=165)
    d.seq_lifeline(x_ps, top_y, bot_y, ":PagoService", stereotype="«service»", min_width=140)
    d.seq_lifeline(x_pp, top_y, bot_y, ["PasarelaPagoPort", "(MercadoPagoAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=190)
    d.seq_lifeline(x_os, top_y, bot_y, ":OrdenService", stereotype="«service»", min_width=140)
    d.seq_lifeline(x_is, top_y, bot_y, ":InventarioService", stereotype="«service»", min_width=150)
    d.seq_lifeline(x_ns, top_y, bot_y, [":Notificacion", "Service"], stereotype="«service»", min_width=140)
    d.seq_lifeline(x_cp, top_y, bot_y, ["CorreoPort", "(FastMailAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=175)

    d.seq_message(x_wr, x_wsv, m_val, "validarFirma(xSignature, xRequestId, dataId)", kind="sync")

    d.seq_frame(
        20,
        alt1_y,
        1785,
        alt1_end - alt1_y,
        "alt",
        guard="Firma inválida o dataId inconsistente",
        dividers=[(div_sig, "Firma válida")],
    )
    d.seq_message(x_wsv, x_wr, m_403, "WebhookSignatureError (403)", kind="return")

    d.seq_message(x_wsv, x_wr, m_sig_ok, "ok", kind="return")
    d.seq_activation(x_ps, m_ps_req - 4, alt1_end - 8)
    d.seq_message(x_wr, x_ps - 6, m_ps_req, "procesarNotificacionPago(paymentId, bgTasks)", kind="sync", label_x=(x_wr + x_ps) / 2.0)
    d.seq_message(x_ps + 6, x_pp, m_pp_get, "obtenerPagoOficial(paymentId)", kind="sync")

    d.seq_frame(
        38,
        alt2_y,
        1750,
        alt2_end - alt2_y,
        "alt",
        guard="Error de comunicación o respuesta != 200",
        dividers=[(div_get_ok, "Pago oficial obtenido")],
    )
    d.seq_message(x_pp, x_ps + 6, m_get_er1, "PasarelaError", kind="return")
    d.seq_message(x_ps - 6, x_wr, m_get_er2, "ErrorTemporal (503 para reintento)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_pp, x_ps + 6, m_get_ok, "PagoExternoDTO(ordenId, estadoPago, montoAbonado)", kind="return")

    d.seq_frame(
        56,
        alt3_y,
        1714,
        alt3_end - alt3_y,
        "alt",
        guard="estadoPago == approved",
        dividers=[
            (div_rej, "estadoPago en rejected, cancelled o expired"),
            (div_chg, "estadoPago en refunded o charged_back"),
            (div_pnd, "estadoPago en pending, in_process o authorized"),
        ],
    )

    d.seq_message(x_ps + 6, x_os, m_conf_req, "confirmarPagoSiPendiente(ordenId, monto, paymentId) [FOR UPDATE]", kind="sync", label_x=(x_ps + x_os) / 2.0)

    d.seq_frame(
        74,
        alt4_y,
        1678,
        alt4_end - alt4_y,
        "alt",
        guard="Confirmada (pendiente -> pagado, monto >= total — COMMIT)",
        dividers=[
            (div_idemp, "Ya pagada con mismo paymentId"),
            (div_noap, "No aplicable (inexistente, cancelada, monto insuficiente o pago distinto)"),
        ],
    )
    d.seq_message(x_os, x_ps + 6, m_conf_ok, "ResultadoConfirmacion(confirmada = True, orden)", kind="return", label_x=(x_ps + x_os) / 2.0)
    d.seq_message(x_ps + 6, x_is, m_ev_req, "evaluarAlertasPostVenta(orden.items)", kind="sync", label_x=(x_ps + x_is) / 2.0)
    d.seq_message(x_is, x_ps + 6, m_ev_res, "alertasStock (agotados == 0, bajos < 5)", kind="return", label_x=(x_ps + x_is) / 2.0)
    d.seq_message(x_ps + 6, x_ns, m_ns_enq, "encolarAlertasPostCommit(orden, alertas, bgTasks)", kind="sync", label_x=(x_ps + x_ns) / 2.0)
    d.seq_message(x_ns, x_cp, m_cp_snd, "enviarCorreos(venta, stock, comprobantePDF)", kind="async")
    d.seq_message(x_ps - 6, x_wr, m_wh_ok, "ResultadoPago(ok — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_os, x_ps + 6, m_id_res, "ResultadoConfirmacion(yaPagadaMismoPago = True)", kind="return", label_x=(x_ps + x_os) / 2.0)
    d.seq_message(x_ps - 6, x_wr, m_id_wh, "ResultadoPago(already_paid — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_ps + 6, x_pp, m_ref_req, "crearReembolso(paymentId)", kind="sync")
    d.seq_frame(
        92,
        alt_ref_y,
        760,
        alt_ref_end - alt_ref_y,
        "alt",
        guard="Reembolso automático exitoso (200 / 201)",
        dividers=[(div_ref_er, "Falla al reembolsar automáticamente")],
    )
    d.seq_message(x_pp, x_ps + 6, m_ref_ok1, "ok", kind="return")
    d.seq_message(x_ps - 6, x_wr, m_ref_ok2, "ResultadoPago(refunded — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)
    d.seq_message(x_pp, x_ps + 6, m_ref_er1, "PasarelaError", kind="return")
    d.seq_message(x_ps - 6, x_wr, m_ref_er2, "ErrorTemporal (503 para reintento)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_ps + 6, x_os, m_rej_1, "cancelarYRestituirSiPendiente(ordenId, paymentId)", kind="sync", label_x=(x_ps + x_os) / 2.0)
    d.seq_message(x_os, x_is, m_rej_2, "restituirStock(orden.items)", kind="sync")
    d.seq_message(x_ps - 6, x_wr, m_rej_3, "ResultadoPago(cancelled — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_ps + 6, x_os, m_chg_1, "reembolsarYRestituir(ordenId, paymentId)", kind="sync", label_x=(x_ps + x_os) / 2.0)
    d.seq_message(x_os, x_is, m_chg_2, "restituirStock(orden.items)", kind="sync")
    d.seq_message(x_ps + 6, x_ns, m_chg_2b, "encolarComprobanteAnuladoPostCommit(orden, bgTasks)", kind="sync", label_x=(x_ps + x_ns) / 2.0)
    d.seq_message(x_ns, x_cp, m_chg_2c, "enviarComprobanteAnuladoPDF(orden)", kind="async")
    d.seq_message(x_ps - 6, x_wr, m_chg_3, "ResultadoPago(refunded — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    d.seq_message(x_ps - 6, x_wr, m_pnd, "ResultadoPago(pending — 200)", kind="return", label_x=(x_wr + x_ps) / 2.0)

    out_path = OUT_DIR / "07b-dsd-webhook-pago.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 07c — DSD-03a: procesarReembolso (Caja Blanca)
# ======================================================================
def generar_07c_dsd_reembolso() -> Path:
    d = LarmanDiagram(
        title="DSD-03a — procesarReembolso (CO-05 — Diseño Caja Blanca)",
        subtitle="Compensación unificada con InventarioService.restituirStock(), retención controlada de FOR UPDATE y PDF anulado vía CorreoPort",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_r, x_ps, x_or, x_pp, x_is, x_cp = 100.0, 355.0, 625.0, 925.0, 1220.0, 1510.0
    top_y = 92.0

    m_req = 204.0
    note_tx_y = m_req + 18.0       # 222
    m_get = note_tx_y + 70.0       # 292
    m_got = m_get + 40.0           # 332

    alt1_y = m_got + 22.0          # 354
    m_mp_req = alt1_y + 56.0       # 410
    alt2_y = m_mp_req + 22.0       # 432
    m_mp_ok = alt2_y + 56.0        # 488
    m_is_req = m_mp_ok + 42.0      # 530
    m_is_res = m_is_req + 40.0     # 570
    m_or_upd = m_is_res + 42.0     # 612
    opt_cp_y = m_or_upd + 22.0     # 634
    m_cp_snd = opt_cp_y + 56.0     # 690
    opt_cp_end = m_cp_snd + 24.0   # 714
    m_200 = opt_cp_end + 40.0      # 754

    div_er = m_200 + 24.0          # 778
    m_mp_er = div_er + 56.0        # 834
    m_503 = m_mp_er + 42.0         # 876
    alt2_end = m_503 + 24.0        # 900

    div_else = alt2_end + 18.0     # 918
    note_cl_y = div_else + 34.0    # 952
    m_else = note_cl_y + 68.0      # 1020
    alt1_end = m_else + 24.0       # 1044
    bot_y = alt1_end + 28.0        # 1072

    d.seq_lifeline(x_r, top_y, bot_y, ":OrdenesRouter", stereotype="«controller»", min_width=145)
    d.seq_lifeline(x_ps, top_y, bot_y, ":PagoService", stereotype="«service»", min_width=145)
    d.seq_lifeline(x_or, top_y, bot_y, ":OrdenRepository", stereotype="«repository»", min_width=155)
    d.seq_lifeline(x_pp, top_y, bot_y, ["PasarelaPagoPort", "(MercadoPagoAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=195)
    d.seq_lifeline(x_is, top_y, bot_y, ":InventarioService", stereotype="«service»", min_width=155)
    d.seq_lifeline(x_cp, top_y, bot_y, ["CorreoPort", "(FastMailAdapter)"], stereotype="«adapter»", header_fill=COLOR_SURFACE, min_width=180)

    d.seq_activation(x_ps, m_req - 4, alt1_end - 8)
    d.seq_message(x_r, x_ps - 6, m_req, "procesarReembolso(ordenId)", kind="sync")

    d.seq_note_right(x_ps, note_tx_y, "Inicio transacción ACID: SELECT Orden FOR UPDATE (retenido durante HTTP a MP — ADR-02)", gap=18.0, min_width=470)
    d.seq_message(x_ps + 6, x_or, m_get, "obtenerConItemsParaActualizar(ordenId)", kind="sync")
    d.seq_message(x_or, x_ps + 6, m_got, "orden | None", kind="return")

    d.seq_frame(
        24,
        alt1_y,
        1580,
        alt1_end - alt1_y,
        "alt",
        guard="orden.estado == pagado y posee cobro registrado",
        dividers=[(div_else, "Ya reembolsada (idempotente), inexistente o estado no reembolsable")],
    )
    d.seq_message(x_ps + 6, x_pp, m_mp_req, "crearReembolsoTotal(orden.idPago)", kind="sync", label_x=(x_ps + x_pp) / 2.0)

    d.seq_frame(
        42,
        alt2_y,
        1544,
        alt2_end - alt2_y,
        "alt",
        guard="Reembolso aceptado por Mercado Pago (200 / 201)",
        dividers=[(div_er, "Error de comunicación o rechazo de Mercado Pago (502 / 503)")],
    )
    d.seq_message(x_pp, x_ps + 6, m_mp_ok, "ok", kind="return", label_x=(x_ps + x_pp) / 2.0)
    d.seq_activation(x_is, m_is_req - 4, m_is_res + 4)
    d.seq_message(x_ps + 6, x_is - 6, m_is_req, "restituirStock(orden.items) [FOR UPDATE ORDER BY Producto.id]", kind="sync", label_x=(x_ps + x_is) / 2.0)
    d.seq_message(x_is - 6, x_ps + 6, m_is_res, "stockRestituido", kind="return", label_x=(x_ps + x_is) / 2.0)
    d.seq_message(x_ps + 6, x_or, m_or_upd, "marcarReembolsadaYLimpiarEnvio(orden) [COMMIT]", kind="sync")
    d.seq_frame(
        280,
        opt_cp_y,
        1288,
        opt_cp_end - opt_cp_y,
        "opt",
        guard="Post-COMMIT y cliente.email presente (no bloqueante)",
        guard_x=380.0,
    )
    d.seq_message(x_ps + 6, x_cp, m_cp_snd, "enviarComprobanteAnuladoPDF(orden)", kind="async", label_x=(x_ps + x_cp) / 2.0)
    d.seq_message(x_ps - 6, x_r, m_200, "ReembolsoConfirmado (200, comprobanteEnviado)", kind="return")

    d.seq_message(x_pp, x_ps + 6, m_mp_er, "PasarelaError [ROLLBACK — libera lock sin cambios]", kind="return", label_x=(x_ps + x_pp) / 2.0)
    d.seq_message(x_ps - 6, x_r, m_503, "ErrorPasarela (502 / 503)", kind="return")

    d.seq_note_right(x_ps, note_cl_y, "Cierre de transacción y liberación de lock FOR UPDATE (sin cambios)", gap=18.0, min_width=385)
    d.seq_message(x_ps - 6, x_r, m_else, "RespuestaIdempotente (200) o Error (404 / 409)", kind="return")

    out_path = OUT_DIR / "07c-dsd-reembolso.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 07d — DSD-03b: eliminarOrden (Caja Blanca)
# ======================================================================
def generar_07d_dsd_eliminar_orden() -> Path:
    d = LarmanDiagram(
        title="DSD-03b — eliminarOrden (CO-07 — Diseño Caja Blanca)",
        subtitle="Reutilización de InventarioService.restituirStock() solo desde pendiente (204 No Content), sin doble devolución en cancelado",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_r, x_os, x_or, x_is = 110.0, 400.0, 720.0, 1050.0
    top_y = 92.0

    m_req = 204.0
    m_get = m_req + 42.0           # 246
    m_got = m_get + 40.0           # 286

    alt_y = m_got + 22.0           # 308
    m_404 = alt_y + 56.0           # 364

    div_pen = m_404 + 24.0         # 388
    m_is_req = div_pen + 56.0      # 444
    m_is_res = m_is_req + 40.0     # 484
    m_del1 = m_is_res + 42.0       # 526
    m_204_1 = m_del1 + 42.0        # 568

    div_can = m_204_1 + 24.0       # 592
    note_c_y = div_can + 34.0      # 626
    m_del2 = note_c_y + 70.0       # 696
    m_204_2 = m_del2 + 42.0        # 738

    div_400 = m_204_2 + 24.0       # 762
    m_400 = div_400 + 56.0         # 818
    alt_end = m_400 + 24.0         # 842
    bot_y = alt_end + 28.0         # 870

    d.seq_lifeline(x_r, top_y, bot_y, ":OrdenesRouter", stereotype="«controller»", min_width=145)
    d.seq_lifeline(x_os, top_y, bot_y, ":OrdenService", stereotype="«service»", min_width=145)
    d.seq_lifeline(x_or, top_y, bot_y, ":OrdenRepository", stereotype="«repository»", min_width=155)
    d.seq_lifeline(x_is, top_y, bot_y, ":InventarioService", stereotype="«service»", min_width=155)

    d.seq_activation(x_os, m_req - 4, alt_end - 8)
    d.seq_message(x_r, x_os - 6, m_req, "eliminarOrden(ordenId)", kind="sync")
    d.seq_message(x_os + 6, x_or, m_get, "obtenerConItemsParaActualizar(ordenId) [FOR UPDATE]", kind="sync")
    d.seq_message(x_or, x_os + 6, m_got, "orden | None", kind="return")

    d.seq_frame(
        24,
        alt_y,
        1120,
        alt_end - alt_y,
        "alt",
        guard="orden == None",
        dividers=[
            (div_pen, "orden.estado == pendiente"),
            (div_can, "orden.estado == cancelado"),
            (div_400, "Estado pagado, enviado, entregado o reembolsado"),
        ],
    )
    d.seq_message(x_os - 6, x_r, m_404, "OrdenNoEncontrada (404) [ROLLBACK]", kind="return")

    d.seq_activation(x_is, m_is_req - 4, m_is_res + 4)
    d.seq_message(x_os + 6, x_is - 6, m_is_req, "restituirStock(orden.items) [FOR UPDATE ORDER BY Producto.id]", kind="sync", label_x=(x_os + x_is) / 2.0)
    d.seq_message(x_is - 6, x_os + 6, m_is_res, "stockRestituido", kind="return", label_x=(x_os + x_is) / 2.0)
    d.seq_message(x_os + 6, x_or, m_del1, "eliminarFisicamente(orden) [COMMIT — cascada ItemOrden]", kind="sync")
    d.seq_message(x_os - 6, x_r, m_204_1, "EliminacionConfirmada (204 No Content)", kind="return")

    d.seq_note_right(x_os, note_c_y, "NO invoca restituirStock() — evita doble devolución de inventario", gap=18.0, min_width=365)
    d.seq_message(x_os + 6, x_or, m_del2, "eliminarFisicamente(orden) [COMMIT — cascada ItemOrden]", kind="sync")
    d.seq_message(x_os - 6, x_r, m_204_2, "EliminacionConfirmada (204 No Content)", kind="return")

    d.seq_message(x_os - 6, x_r, m_400, "RechazoEstadoNoEliminable (400) [ROLLBACK — libera lock]", kind="return")

    out_path = OUT_DIR / "07d-dsd-eliminar-orden.svg"
    d.save(str(out_path))
    return out_path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    _verificar_fuentes()

    generadores = [
        generar_06a_vista_logica,
        generar_06b_vista_procesos,
        generar_06c_vista_despliegue,
        generar_07a_dsd_crear_orden,
        generar_07b_dsd_webhook_pago,
        generar_07c_dsd_reembolso,
        generar_07d_dsd_eliminar_orden,
    ]
    for fn in generadores:
        out_path = fn()
        size_kb = out_path.stat().st_size / 1024.0
        print(f"Generado: {out_path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
