#!/usr/bin/env python3
"""
Tanda 4 — Generador de diagramas UML 2.0 SVG del Modelo de Análisis (BCE)
en Python 3 puro (sin Mermaid ni Puppeteer):
  - docs/specs-svg/diagramas/08a-clases-analisis-bce.svg
  - docs/specs-svg/diagramas/08b-rca-checkout.svg
  - docs/specs-svg/diagramas/08c-rca-webhook-alertas.svg
  - docs/specs-svg/diagramas/08d-rca-expiracion-ttl.svg
  - docs/specs-svg/diagramas/08e-rca-reembolso.svg
  - docs/specs-svg/diagramas/08f-rca-eliminar-orden.svg

Uso:
  python3 scripts/generar_specs_svg_tanda4.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from uml_larman_svg import (  # noqa: E402
    COLOR_STROKE,
    COLOR_STROKE_MUTED,
    COLOR_SURFACE,
    COLOR_TEXT_ACCENT,
    LarmanDiagram,
)

SPECS_DIR = REPO_ROOT / "docs" / "specs"
OUT_DIR = REPO_ROOT / "docs" / "specs-svg" / "diagramas"


def _verificar_elementos_bce() -> None:
    """Confirma que las clases BCE críticas existan en docs/specs/08-modelo-analisis.md."""
    texto = (SPECS_DIR / "08-modelo-analisis.md").read_text(encoding="utf-8")
    requeridos = [
        "IU_TiendaYCheckout",
        "IU_PanelAdmin",
        "InterfazMercadoPago",
        "InterfazAndreani",
        "InterfazGeoref",
        "InterfazSMTP",
        "TemporizadorSistema",
        "ControlCheckout",
        "ControlWebhookPago",
        "ControlExpiracionOrdenes",
        "ControlCatalogo",
        "ControlMetricas",
        "ControlGestionOrdenes",
        "ControlReembolso",
        "ControlMonitoreoStock",
        "Categoria",
        "Producto",
        "ImagenProducto",
        "BannerPromocional",
        "Cliente",
        "Orden",
        "ItemOrden",
        "Envio",
        "DireccionEntrega",
        "Pago",
    ]
    faltantes = [item for item in requeridos if item not in texto]
    if faltantes:
        raise RuntimeError(f"Faltan clases BCE en 08-modelo-analisis.md: {faltantes}")


def _panel(d: LarmanDiagram, x: float, y: float, w: float, h: float, title: str, fill: str, stroke: str) -> None:
    """Dibuja un contenedor suave de columna para agrupar visualmente Actores y capas BCE."""
    d._layer_back.append(
        f'<g class="uml-bce-zone">'
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.3" stroke-dasharray="6,4"/>'
        f'<text x="{x + w / 2.0:.1f}" y="{y + 24.0:.1f}" font-family="DejaVu Sans, Arial, sans-serif" '
        f'font-size="13.0" font-weight="700" text-anchor="middle" fill="{COLOR_STROKE}">{title}</text>'
        f'</g>'
    )
    d._track_rect(x, y, w, h)


def _link_curve(
    d: LarmanDiagram,
    p1: tuple[float, float],
    p2: tuple[float, float],
    *,
    stroke: str = COLOR_STROKE_MUTED,
    width: float = 1.35,
    dashed: bool = False,
    arrow: bool = False,
) -> None:
    """Conector cúbico suave entre dos columnas BCE para máxima legibilidad sin solapar íconos."""
    x1, y1 = p1
    x2, y2 = p2
    dx = (x2 - x1) * 0.48
    dash_attr = ' stroke-dasharray="5,4"' if dashed else ""
    marker_attr = ' marker-end="url(#uml-open-arrow)"' if arrow else ""
    d._layer_edges.append(
        f'<path d="M{x1:.1f},{y1:.1f} C{x1 + dx:.1f},{y1:.1f} {x2 - dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" '
        f'fill="none" stroke="{stroke}" stroke-width="{width:.2f}"{dash_attr}{marker_attr}/>'
    )
    d._track_point(x1, y1)
    d._track_point(x2, y2)


# ======================================================================
# 08a — Diagrama de Clases de Análisis (BCE — Jacobson / Proceso Unificado)
# ======================================================================
def generar_08a_clases_analisis_bce() -> Path:
    d = LarmanDiagram(
        title="08a — Diagrama de Clases de Análisis (BCE — Boundary, Control, Entity)",
        subtitle="Proceso Unificado (Jacobson / Larman) — Reglas estrictas: Actor — «boundary» — «control» — «entity» (sin saltos directos)",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Paneles de columnas (canal Control -> Entity ampliado en +60 px para despejar curvas)
    panel_y, panel_h = 96.0, 992.0
    _panel(d, 10.0, panel_y, 195.0, panel_h, "Actores", "#F8FAFC", "#CBD5E1")
    _panel(d, 245.0, panel_y, 225.0, panel_h, "«boundary» Fronteras", "#EFF6FF", "#93C5FD")
    _panel(d, 595.0, panel_y, 270.0, panel_h, "«control» Controles", "#F0FDF4", "#86EFAC")
    _panel(d, 1055.0, panel_y, 230.0, panel_h, "«entity» Entidades", "#FEFCE8", "#FDE047")

    # ------------------------------------------------------------------
    # Coordenadas Y compartidas para alinear exactamente Actores y «boundary»
    # (garantiza 7 conexiones Actor — «boundary» 100 % horizontales)
    # ------------------------------------------------------------------
    y_tienda = 185.0
    y_geo = 310.0
    y_and = 435.0
    y_admin = 560.0
    y_mp = 695.0
    y_temp = 835.0
    y_smtp = 975.0

    # ------------------------------------------------------------------
    # Columna 1: Actores (x = 108, alineados al cy exacto de su frontera)
    # ------------------------------------------------------------------
    x_act = 108.0
    act_pos: dict[str, tuple[float, float]] = {}

    b_cli = d.stick_figure(x_act, y_tienda - 37.0, "Cliente")
    act_pos["CLI"] = (b_cli.right + 14.0, y_tienda)

    # actor_box de 1 línea tiene h = 57.0 (pad_y=12*2 + 16 + 17); de 2 líneas tiene h = 82.0 (+8px)
    b_geo = d.actor_box(24.0, y_geo - 57.0 / 2.0, "API Georef", min_width=168.0)
    act_pos["GEO"] = (b_geo.right, b_geo.cy)

    b_and = d.actor_box(24.0, y_and - 57.0 / 2.0, "Andreani", min_width=168.0)
    act_pos["AND"] = (b_and.right, b_and.cy)

    b_adm = d.stick_figure(x_act, y_admin - 37.0, "Administrador")
    act_pos["ADM"] = (b_adm.right + 14.0, y_admin)

    b_mp = d.actor_box(24.0, y_mp - 57.0 / 2.0, "Mercado Pago", min_width=168.0)
    act_pos["MP"] = (b_mp.right, b_mp.cy)

    b_tmp = d.actor_box(24.0, y_temp - 82.0 / 2.0, ["Temporizador /", "Sistema"], min_width=168.0)
    act_pos["TMP"] = (b_tmp.right, b_tmp.cy)

    b_smtp = d.actor_box(24.0, y_smtp - 82.0 / 2.0, ["Servicio de Correo", "SMTP"], min_width=168.0)
    act_pos["SMTP"] = (b_smtp.right, b_smtp.cy)

    # ------------------------------------------------------------------
    # Columna 2: «boundary» Fronteras (x = 358)
    # ------------------------------------------------------------------
    x_bnd = 358.0
    bnd_spec = [
        ("B_TIENDA", y_tienda, "IU_TiendaYCheckout"),
        ("B_GEO", y_geo, "InterfazGeoref"),
        ("B_AND", y_and, "InterfazAndreani"),
        ("B_ADMIN", y_admin, "IU_PanelAdmin"),
        ("B_MP", y_mp, "InterfazMercadoPago"),
        ("B_TEMP", y_temp, "TemporizadorSistema"),
        ("B_SMTP", y_smtp, "InterfazSMTP"),
    ]
    bnd_in: dict[str, tuple[float, float]] = {}
    bnd_out: dict[str, tuple[float, float]] = {}
    for key, cy, name in bnd_spec:
        d.boundary_icon(x_bnd, cy, name, r=16.0)
        bnd_in[key] = (x_bnd - 30.0, cy)
        bnd_out[key] = (x_bnd + 24.0, cy)

    # ------------------------------------------------------------------
    # Columna 3: «control» Controles (x = 730, ordenados para minimizar cruces)
    # Incluye ControlMetricas (CU-09) y separa ControlWebhookPago -> ControlMonitoreoStock
    # con 74 px libres internos para la delegación verde punteada.
    # ------------------------------------------------------------------
    x_ctl = 730.0
    ctl_spec = [
        ("C_CHK", 175.0, "ControlCheckout"),
        ("C_CAT", 285.0, "ControlCatalogo"),
        ("C_MET", 395.0, "ControlMetricas"),
        ("C_ORD", 505.0, "ControlGestionOrdenes"),
        ("C_REM", 615.0, "ControlReembolso"),
        ("C_WH", 725.0, "ControlWebhookPago"),
        ("C_STK", 870.0, "ControlMonitoreoStock"),
        ("C_EXP", 990.0, "ControlExpiracionOrdenes"),
    ]
    ctl_in: dict[str, tuple[float, float]] = {}
    ctl_out: dict[str, tuple[float, float]] = {}
    for key, cy, name in ctl_spec:
        d.control_icon(x_ctl, cy, name, r=16.0)
        ctl_in[key] = (x_ctl - 20.0, cy)
        ctl_out[key] = (x_ctl + 20.0, cy)

    # ------------------------------------------------------------------
    # Columna 4: «entity» Entidades del Dominio (x = 1170)
    # Producto y Orden ubicados en la zona media para acortar y despejar curvas.
    # Sin líneas punteadas redundantes a la derecha (las relaciones entre entidades
    # se detallan en 01-modelo-dominio.svg).
    # ------------------------------------------------------------------
    x_ent = 1170.0
    ent_spec = [
        ("E_DIR", 162.0, "DireccionEntrega"),
        ("E_CLI", 254.0, "Cliente"),
        ("E_BAN", 346.0, "BannerPromocional"),
        ("E_CAT", 438.0, "Categoria"),
        ("E_IMG", 530.0, "ImagenProducto"),
        ("E_PROD", 622.0, "Producto"),
        ("E_ORD", 714.0, "Orden"),
        ("E_ITEM", 806.0, "ItemOrden"),
        ("E_PAG", 898.0, "Pago"),
        ("E_ENV", 990.0, "Envio"),
    ]
    ent_in: dict[str, tuple[float, float]] = {}
    for key, cy, name in ent_spec:
        d.entity_icon(x_ent, cy, name, r=15.0)
        ent_in[key] = (x_ent - 22.0, cy)

    # ------------------------------------------------------------------
    # Validación programática estricta de reglas BCE antes de dibujar
    # ------------------------------------------------------------------
    actor_boundary_edges = [
        ("CLI", "B_TIENDA"),
        ("GEO", "B_GEO"),
        ("AND", "B_AND"),
        ("ADM", "B_ADMIN"),
        ("MP", "B_MP"),
        ("TMP", "B_TEMP"),
        ("SMTP", "B_SMTP"),
    ]
    boundary_control_edges = [
        ("B_TIENDA", "C_CHK"),
        ("B_TIENDA", "C_CAT"),
        ("B_GEO", "C_CHK"),
        ("B_AND", "C_CHK"),
        ("B_ADMIN", "C_CAT"),
        ("B_ADMIN", "C_MET"),
        ("B_ADMIN", "C_ORD"),
        ("B_ADMIN", "C_REM"),
        ("B_MP", "C_CHK"),
        ("B_MP", "C_REM"),
        ("B_MP", "C_WH"),
        ("B_TEMP", "C_STK"),
        ("B_TEMP", "C_EXP"),
        ("B_SMTP", "C_ORD"),
        ("B_SMTP", "C_REM"),
        ("B_SMTP", "C_WH"),
        ("B_SMTP", "C_STK"),
    ]
    control_entity_edges = [
        ("C_CHK", "E_DIR"),
        ("C_CHK", "E_CLI"),
        ("C_CHK", "E_PROD"),
        ("C_CHK", "E_ORD"),
        ("C_CHK", "E_ITEM"),
        ("C_CHK", "E_PAG"),
        ("C_CHK", "E_ENV"),
        ("C_CAT", "E_BAN"),
        ("C_CAT", "E_CAT"),
        ("C_CAT", "E_IMG"),
        ("C_CAT", "E_PROD"),
        ("C_MET", "E_PROD"),
        ("C_MET", "E_ORD"),
        ("C_MET", "E_ITEM"),
        ("C_ORD", "E_DIR"),
        ("C_ORD", "E_CLI"),
        ("C_ORD", "E_PROD"),
        ("C_ORD", "E_ORD"),
        ("C_ORD", "E_ITEM"),
        ("C_ORD", "E_ENV"),
        ("C_REM", "E_PROD"),
        ("C_REM", "E_ORD"),
        ("C_REM", "E_ITEM"),
        ("C_REM", "E_PAG"),
        ("C_REM", "E_ENV"),
        ("C_WH", "E_PROD"),
        ("C_WH", "E_ORD"),
        ("C_WH", "E_ITEM"),
        ("C_WH", "E_PAG"),
        ("C_WH", "E_ENV"),
        ("C_STK", "E_PROD"),
        ("C_EXP", "E_PROD"),
        ("C_EXP", "E_ORD"),
        ("C_EXP", "E_ITEM"),
        ("C_EXP", "E_ENV"),
    ]

    for a, b in actor_boundary_edges:
        assert a in act_pos and b in bnd_in
        assert abs(act_pos[a][1] - bnd_in[b][1]) < 0.1, f"Actor {a} no alineado con {b}"
    for b, c in boundary_control_edges:
        assert b in bnd_out and c in ctl_in
    for c, e in control_entity_edges:
        assert c in ctl_out and e in ent_in

    # 1. Actores — Boundary (7 rectas horizontales nítidas)
    for a, b in actor_boundary_edges:
        p1, p2 = act_pos[a], bnd_in[b]
        d._layer_edges.append(
            f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
            f'stroke="{COLOR_STROKE}" stroke-width="1.6"/>'
        )
        d._track_point(*p1)
        d._track_point(*p2)

    # 2. Boundary — Control (curvas suaves azules con puntos de llegada levemente distribuidos en C_STK)
    stk_offsets = {"B_TEMP": -6.0, "B_SMTP": 6.0}
    for b, c in boundary_control_edges:
        p1 = bnd_out[b]
        cx_t, cy_t = ctl_in[c]
        if c == "C_STK":
            cy_t += stk_offsets.get(b, 0.0)
        _link_curve(d, p1, (cx_t, cy_t), stroke="#2563EB", width=1.35)

    # 3. Delegación interna ControlWebhookPago -> ControlMonitoreoStock
    # Ruteada completamente por dentro del panel «control», sin pisar bordes ni líneas azules.
    y_wh_bot = 766.0   # debajo de la etiqueta ControlWebhookPago
    y_stk_top = 845.0  # justo encima de la punta de flecha superior de ControlMonitoreoStock
    d._layer_edges.append(
        f'<line x1="{x_ctl:.1f}" y1="{y_wh_bot:.1f}" x2="{x_ctl:.1f}" y2="{y_stk_top:.1f}" '
        f'stroke="#15803D" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#uml-open-arrow-green)"/>'
    )
    d._draw_pill_text(
        x_ctl,
        (y_wh_bot + y_stk_top) / 2.0 + 3.0,
        "dispara alertas (< 5 / == 0)",
        font_size=10.5,
        bold=True,
        anchor="middle",
        fill="#15803D",
        halo=True,
    )

    # 4. Control — Entity (canal ancho +60 px para curvas despejadas)
    for c, e in control_entity_edges:
        _link_curve(d, ctl_out[c], ent_in[e], stroke="#475569", width=1.2)

    # Nota inferior (izquierda) + Leyenda compacta (derecha) a la misma altura
    footer_y = 1106.0
    note_box = d.uml_note(
        10.0,
        footer_y,
        [
            "Reglas BCE y trazabilidad (Proceso Unificado / Jacobson):",
            "• Sin saltos directos: Actor — «boundary» — «control» — «entity».",
            "• Las asociaciones y composiciones entre entidades se detallan en 01-modelo-dominio.svg.",
            "• Trazabilidad cerrada CU-01 a CU-09: incluye ControlMetricas (CU-09 -> Orden, ItemOrden, Producto).",
        ],
        min_width=700.0,
        font_size=11.0,
    )

    # Leyenda compacta de 2 columnas alineada junto a la nota inferior
    leg_x = 735.0
    leg_w = 550.0
    leg_h = note_box.h
    leg_parts = [
        '<g class="uml-bce-legend">',
        f'  <rect x="{leg_x:.1f}" y="{footer_y:.1f}" width="{leg_w:.1f}" height="{leg_h:.1f}" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.3"/>',
        f'  <text x="{leg_x + 14:.1f}" y="{footer_y + 21:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="11.5" font-weight="700" fill="{COLOR_STROKE}">Leyenda de relaciones</text>',
        # Columna izquierda (2 filas)
        f'  <line x1="{leg_x + 14:.1f}" y1="{footer_y + 42:.1f}" x2="{leg_x + 52:.1f}" y2="{footer_y + 42:.1f}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
        f'  <text x="{leg_x + 60:.1f}" y="{footer_y + 46:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="10.8" fill="{COLOR_STROKE}">Actor — «boundary»</text>',
        f'  <line x1="{leg_x + 14:.1f}" y1="{footer_y + 66:.1f}" x2="{leg_x + 52:.1f}" y2="{footer_y + 66:.1f}" stroke="#2563EB" stroke-width="1.4"/>',
        f'  <text x="{leg_x + 60:.1f}" y="{footer_y + 70:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="10.8" fill="{COLOR_STROKE}">«boundary» — «control»</text>',
        # Columna derecha (2 filas)
        f'  <line x1="{leg_x + 258:.1f}" y1="{footer_y + 42:.1f}" x2="{leg_x + 296:.1f}" y2="{footer_y + 42:.1f}" stroke="#475569" stroke-width="1.3"/>',
        f'  <text x="{leg_x + 304:.1f}" y="{footer_y + 46:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="10.8" fill="{COLOR_STROKE}">«control» — «entity»</text>',
        f'  <line x1="{leg_x + 258:.1f}" y1="{footer_y + 66:.1f}" x2="{leg_x + 296:.1f}" y2="{footer_y + 66:.1f}" stroke="#15803D" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#uml-open-arrow-green)"/>',
        f'  <text x="{leg_x + 304:.1f}" y="{footer_y + 70:.1f}" font-family="DejaVu Sans, Arial, sans-serif" font-size="10.8" fill="{COLOR_STROKE}">Delegación «control» → «control»</text>',
        '</g>',
    ]
    d._layer_nodes.append("\n".join(leg_parts))
    d._track_rect(leg_x, footer_y, leg_w, leg_h)

    out_path = OUT_DIR / "08a-clases-analisis-bce.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 08b — RCA-01: Checkout y Reserva de Stock (CU-01)
# ======================================================================
def generar_08b_rca_checkout() -> Path:
    d = LarmanDiagram(
        title="RCA-01 — Realización de Análisis BCE: Checkout y Reserva de Stock (CU-01)",
        subtitle="Colaboración conceptual Actor → «boundary» → «control» → «entity» (sin detalles de infraestructura)",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Canales amplios (>= 210 px en Cliente <-> IU <-> ControlCheckout y >= 185 px en el resto)
    x_cli, x_iu, x_cc, x_geo, x_and, x_prod, x_clie, x_ord, x_mp = (
        90.0,
        300.0,
        510.0,
        720.0,
        925.0,
        1115.0,
        1300.0,
        1485.0,
        1690.0,
    )
    top_y = 92.0
    TOP_PAD = 70.0   # +14 px entre guarda/divisor y primera flecha
    BOT_PAD = 36.0   # +12 px antes de divisor o cierre de marco
    NEST_PAD = 22.0
    STEP = 48.0      # espacio vertical generoso para etiquetas de 1 o 2 líneas

    # ---- opt 1: Consulta ubicación y cotización previa ----
    opt1_y = 216.0
    m_ub1 = opt1_y + TOP_PAD
    m_ub2 = m_ub1 + STEP
    m_geo1 = m_ub2 + STEP
    m_geo2 = m_geo1 + STEP
    m_an1 = m_geo2 + STEP
    m_an2 = m_an1 + STEP
    m_ub3 = m_an2 + STEP
    m_ub4 = m_ub3 + STEP
    opt1_end = m_ub4 + BOT_PAD

    # ---- Confirmar compra + búsqueda idempotencia ----
    m_cf1 = opt1_end + 52.0
    m_cf2 = m_cf1 + STEP
    m_id_q = m_cf2 + STEP
    m_id_r = m_id_q + STEP

    # ---- alt 1: Idempotencia ----
    alt1_y = m_id_r + 24.0
    m_ex1 = alt1_y + TOP_PAD
    m_ex2 = m_ex1 + STEP
    div_cf = m_ex2 + BOT_PAD
    m_ce1 = div_cf + TOP_PAD
    m_ce2 = m_ce1 + STEP
    div_nw = m_ce2 + BOT_PAD

    # opt 2: Cotización oficial envío domicilio
    opt2_y = div_nw + 38.0
    m_ao1 = opt2_y + TOP_PAD
    m_ao2 = m_ao1 + STEP
    opt2_end = m_ao2 + BOT_PAD

    # opt 3: Reserva atómica de inventario
    opt3_y = opt2_end + 22.0
    m_st_q = opt3_y + TOP_PAD
    alt_st_y = m_st_q + 24.0
    m_st_ok = alt_st_y + TOP_PAD
    opt_cl_y = m_st_ok + 24.0
    m_cl1 = opt_cl_y + TOP_PAD
    m_cl2 = m_cl1 + STEP
    opt_cl_end = m_cl2 + BOT_PAD
    m_cr1 = opt_cl_end + STEP
    m_cr2 = m_cr1 + STEP

    div_st_er = m_cr2 + BOT_PAD
    m_st_er = div_st_er + TOP_PAD
    note_rb_y = m_st_er + 16.0
    m_ns1 = note_rb_y + 72.0
    m_ns2 = m_ns1 + STEP
    alt_st_end = m_ns2 + BOT_PAD
    opt3_end = alt_st_end + NEST_PAD

    # opt 4: Solicitar cobro externo
    opt4_y = opt3_end + 22.0
    m_mp_q = opt4_y + TOP_PAD
    alt_mp_y = m_mp_q + 24.0
    m_mp_ok = alt_mp_y + TOP_PAD
    m_rg1 = m_mp_ok + STEP
    m_rg2 = m_rg1 + STEP
    m_ok1 = m_rg2 + STEP
    m_ok2 = m_ok1 + STEP

    div_mp_er = m_ok2 + BOT_PAD
    m_mp_er = div_mp_er + TOP_PAD
    note_ttl_y = m_mp_er + 16.0
    m_er1 = note_ttl_y + 72.0
    m_er2 = m_er1 + STEP
    alt_mp_end = m_er2 + BOT_PAD
    opt4_end = alt_mp_end + NEST_PAD
    alt1_end = opt4_end + NEST_PAD
    bot_y = alt1_end + 32.0

    # Líneas de vida con íconos BCE reales (subrayado prolijo en 2 líneas)
    d.seq_lifeline(x_cli, top_y, bot_y, "Cliente", is_actor=True)
    d.seq_bce_lifeline(x_iu, top_y, bot_y, "boundary", [":IU_TiendaY", "Checkout"])
    d.seq_bce_lifeline(x_cc, top_y, bot_y, "control", ":ControlCheckout")
    d.seq_bce_lifeline(x_geo, top_y, bot_y, "boundary", ":InterfazGeoref")
    d.seq_bce_lifeline(x_and, top_y, bot_y, "boundary", ":InterfazAndreani")
    d.seq_bce_lifeline(x_prod, top_y, bot_y, "entity", ":Producto")
    d.seq_bce_lifeline(x_clie, top_y, bot_y, "entity", ":Cliente")
    d.seq_bce_lifeline(x_ord, top_y, bot_y, "entity", ":Orden")
    d.seq_bce_lifeline(x_mp, top_y, bot_y, "boundary", [":Interfaz", "MercadoPago"])

    # opt 1 (barras cierran en y_ultimo_mensaje + 10 px, antes de opt1_end)
    d.seq_frame(20, opt1_y, 960, opt1_end - opt1_y, "opt", guard="Consulta de domicilio y cotización previa")
    d.seq_activation(x_iu, m_ub1 - 4, m_ub4 + 10.0)
    d.seq_activation(x_cc, m_ub2 - 4, m_ub3 + 10.0)
    d.seq_message(x_cli, x_iu - 6, m_ub1, "seleccionarUbicacionYEnvio", kind="sync", auto_wrap=True)
    d.seq_message(x_iu + 6, x_cc - 6, m_ub2, "consultarUbicacionYCotizacion", kind="sync", auto_wrap=True)
    d.seq_message(x_cc + 6, x_geo, m_geo1, "obtenerLocalidades(provincia)", kind="sync", auto_wrap=True)
    d.seq_message(x_geo, x_cc + 6, m_geo2, "localidadesNormalizadas", kind="return", auto_wrap=True)
    d.seq_message(x_cc + 6, x_and, m_an1, "cotizarEnvio(cp, peso, valor)", kind="sync", label_x=(x_cc + x_and) / 2.0, auto_wrap=True)
    d.seq_message(x_and, x_cc + 6, m_an2, "cotizacionEnvio(costo, plazo)", kind="return", label_x=(x_cc + x_and) / 2.0, auto_wrap=True)
    d.seq_message(x_cc - 6, x_iu + 6, m_ub3, "detalleUbicacionYCosto", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_ub4, "mostrarCostoYPlazo", kind="return", auto_wrap=True)

    # Compra principal (barras cierran en y_ultimo_mensaje + 10 px, antes de alt_mp_end / opt4_end / alt1_end)
    d.seq_activation(x_iu, m_cf1 - 4, m_er2 + 10.0)
    d.seq_activation(x_cc, m_cf2 - 4, m_er1 + 10.0)
    d.seq_message(x_cli, x_iu - 6, m_cf1, "confirmarCompra(items, envio, cliente, clave)", kind="sync", auto_wrap=True)
    d.seq_message(x_iu + 6, x_cc - 6, m_cf2, "procesarCompra(...)", kind="sync", auto_wrap=True)
    d.seq_message(x_cc + 6, x_ord, m_id_q, "buscarPorClaveIdempotencia(clave)", kind="sync", label_x=(x_cc + x_ord) / 2.0)
    d.seq_message(x_ord, x_cc + 6, m_id_r, "ordenExistente o ninguna", kind="return", label_x=(x_cc + x_ord) / 2.0)

    # alt 1 (guardas siempre junto a su pestaña pentagonal con fondo blanco opaco)
    d.seq_frame(
        20,
        alt1_y,
        1725,
        alt1_end - alt1_y,
        "alt",
        guard="Orden existente con cobro vigente",
        dividers=[
            (div_cf, "Orden existente en estado no pendiente"),
            (div_nw, "Orden nueva o reanudación válida en pendiente"),
        ],
    )
    d.seq_message(x_cc - 6, x_iu + 6, m_ex1, "retornarEnlaceCobro(orden, comprobanteToken)", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_ex2, "redirigirAPasarela(enlace)", kind="return", auto_wrap=True)

    d.seq_message(x_cc - 6, x_iu + 6, m_ce1, "rechazoPorConflictoDeEstado", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_ce2, "informarConflictoDeSolicitud", kind="return", auto_wrap=True)

    # opt 2: cotización oficial (pestaña alineada a la izquierda de :ControlCheckout sin pisar su barra)
    d.seq_frame(420, opt2_y, 560, opt2_end - opt2_y, "opt", guard="Orden nueva con envío a domicilio")
    d.seq_message(x_cc + 6, x_and, m_ao1, "cotizarEnvioOficial(codigoPostal)", kind="sync", label_x=(x_cc + x_and) / 2.0)
    d.seq_message(x_and, x_cc + 6, m_ao2, "costoEnvioOficial", kind="return", label_x=(x_cc + x_and) / 2.0)

    # opt 3: reserva atómica
    d.seq_frame(38, opt3_y, 1510, opt3_end - opt3_y, "opt", guard="Orden nueva — Reserva atómica de inventario")
    d.seq_message(x_cc + 6, x_prod, m_st_q, "validarVigenciaYDescontarStock(items)", kind="sync", label_x=(x_cc + x_prod) / 2.0)
    d.seq_frame(
        56,
        alt_st_y,
        1474,
        alt_st_end - alt_st_y,
        "alt",
        guard="Productos vigentes y stock suficiente",
        dividers=[(div_st_er, "Producto inactivo o stock insuficiente")],
    )
    d.seq_message(x_prod, x_cc + 6, m_st_ok, "stockReservadoYPreciosVigentes", kind="return", label_x=(x_cc + x_prod) / 2.0)

    d.seq_frame(420, opt_cl_y, 945, opt_cl_end - opt_cl_y, "opt", guard="Cliente identificado por correo")
    d.seq_message(x_cc + 6, x_clie, m_cl1, "registrarOActualizarCliente(datosCliente)", kind="sync", label_x=(x_cc + x_clie) / 2.0)
    d.seq_message(x_clie, x_cc + 6, m_cl2, "clienteAsociado", kind="return", label_x=(x_cc + x_clie) / 2.0)

    d.seq_message(x_cc + 6, x_ord, m_cr1, "crearOrdenPendienteConDetalle(cliente, items, envio, pago)", kind="sync", label_x=(x_cc + x_ord) / 2.0)
    d.seq_message(x_ord, x_cc + 6, m_cr2, "ordenPendiente (vigencia 30 min)", kind="return", label_x=(x_cc + x_ord) / 2.0)

    d.seq_message(x_prod, x_cc + 6, m_st_er, "errorDisponibilidad", kind="return", label_x=(x_cc + x_prod) / 2.0)
    d.seq_note_right(x_cc, note_rb_y, "Se revierte toda la operación sin alterar el stock", gap=18.0, min_width=310)
    d.seq_message(x_cc - 6, x_iu + 6, m_ns1, "rechazoDisponibilidad", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_ns2, "informarFaltaDeStock", kind="return", auto_wrap=True)

    # opt 4: cobro externo
    d.seq_frame(38, opt4_y, 1690, opt4_end - opt4_y, "opt", guard="Orden pendiente confirmada o reanudada")
    d.seq_message(x_cc + 6, x_mp, m_mp_q, "solicitarCobroExterno(ordenPendiente, vigencia30Min)", kind="sync", label_x=(x_cc + x_mp) / 2.0)
    d.seq_frame(
        56,
        alt_mp_y,
        1654,
        alt_mp_end - alt_mp_y,
        "alt",
        guard="Cobro externo generado",
        dividers=[(div_mp_er, "Pasarela temporalmente no disponible")],
    )
    d.seq_message(x_mp, x_cc + 6, m_mp_ok, "enlaceCobro", kind="return", label_x=(x_cc + x_mp) / 2.0)
    d.seq_message(x_cc + 6, x_ord, m_rg1, "registrarEnlaceCobro(enlaceCobro)", kind="sync", label_x=(x_cc + x_ord) / 2.0)
    d.seq_message(x_ord, x_cc + 6, m_rg2, "confirmado", kind="return", label_x=(x_cc + x_ord) / 2.0)
    d.seq_message(x_cc - 6, x_iu + 6, m_ok1, "compraIniciada(ordenId, enlaceCobro, comprobanteToken)", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_ok2, "redirigirAPasarela(enlaceCobro)", kind="return", auto_wrap=True)

    d.seq_message(x_mp, x_cc + 6, m_mp_er, "errorTemporalPasarela", kind="return", label_x=(x_cc + x_mp) / 2.0)
    d.seq_note_right(x_cc, note_ttl_y, "Conserva la reserva para reintento idempotente o vencimiento a 30 min", gap=18.0, min_width=405)
    d.seq_message(x_cc - 6, x_iu + 6, m_er1, "errorTemporalReintentable", kind="return", auto_wrap=True)
    d.seq_message(x_iu - 6, x_cli, m_er2, "informarReintentoDisponible", kind="return", auto_wrap=True)

    out_path = OUT_DIR / "08b-rca-checkout.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 08c — RCA-02: Webhook de Pago y Alertas de Stock < 5 / == 0 (CU-02 / CU-07)
# ======================================================================
def generar_08c_rca_webhook_alertas() -> Path:
    d = LarmanDiagram(
        title="RCA-02 — Realización de Análisis BCE: Webhook de Pago y Alertas de Stock (CU-02 / CU-07)",
        subtitle="Conciliación asíncrona mediante InterfazMercadoPago, ControlWebhookPago, ControlMonitoreoStock (< 5 / == 0) e InterfazSMTP",
        margin=42.0,
    )
    # Legibilidad reforzada (+1.5 px en mensajes y guardas)
    d.seq_msg_font_size = 13.0
    d.seq_guard_font_size = 12.5
    d.add_header(0, 0)

    # Canales izquierdos ensanchados +25 px (260 px y 270 px) y resto equilibrado
    x_mpa, x_bmp, x_cwh, x_ord, x_prod, x_cstk, x_smtp = (
        100.0,
        360.0,
        630.0,
        880.0,
        1115.0,
        1365.0,
        1625.0,
    )
    top_y = 92.0
    TOP_PAD = 64.0
    BOT_PAD = 30.0
    NEST_PAD = 18.0
    STEP = 44.0

    m_in1 = 220.0
    m_in2 = m_in1 + STEP
    alt1_y = m_in2 + 22.0
    m_iv1 = alt1_y + TOP_PAD
    m_iv2 = m_iv1 + STEP
    div_sig = m_iv2 + BOT_PAD

    # Rigor BCE: Control -> InterfazMercadoPago -> Mercado Pago (actor externo)
    m_cs1 = div_sig + TOP_PAD
    m_cs2 = m_cs1 + STEP

    alt2_y = m_cs2 + 22.0
    m_er0 = alt2_y + TOP_PAD          # MP -> InterfazMP: errorComunicacion
    m_er1 = m_er0 + STEP              # InterfazMP -> Control: errorComunicacion
    m_er2 = m_er1 + STEP              # Control -> InterfazMP: errorTemporalParaReintento
    m_er3 = m_er2 + STEP              # InterfazMP -> MP: solicitarReintentoPosterior
    div_ok = m_er3 + BOT_PAD

    m_det0 = div_ok + TOP_PAD         # MP -> InterfazMP: datosOficialesPago
    m_det = m_det0 + STEP             # InterfazMP -> Control: detallePago
    m_oq1 = m_det + STEP
    m_oq2 = m_oq1 + STEP

    alt3_y = m_oq2 + 22.0
    alt4_y = alt3_y + 34.0
    m_cf1 = alt4_y + TOP_PAD
    m_cf2 = m_cf1 + STEP
    m_ac1 = m_cf2 + STEP
    m_ac2 = m_ac1 + STEP
    m_ev = m_ac2 + STEP

    loop_y = m_ev + 22.0
    m_sq1 = loop_y + TOP_PAD
    m_sq2 = m_sq1 + STEP
    alt_st_y = m_sq2 + 22.0
    m_st0 = alt_st_y + TOP_PAD
    div_st4 = m_st0 + BOT_PAD
    m_st4 = div_st4 + TOP_PAD
    alt_st_end = m_st4 + BOT_PAD
    loop_end = alt_st_end + NEST_PAD

    m_vta = loop_end + 44.0
    m_pdf_ok = m_vta + STEP

    div_id = m_pdf_ok + BOT_PAD
    m_id1 = div_id + TOP_PAD
    m_id2 = m_id1 + STEP

    div_na = m_id2 + BOT_PAD
    # Rigor BCE: Control -> InterfazMercadoPago -> Mercado Pago (solicitarReembolsoAutomatico)
    m_rf_q1 = div_na + TOP_PAD
    m_rf_q2 = m_rf_q1 + STEP
    alt_rf_y = m_rf_q2 + 22.0
    m_rf_o0 = alt_rf_y + TOP_PAD      # MP -> InterfazMP: reembolsoAprobado
    m_rf_o1 = m_rf_o0 + STEP          # InterfazMP -> Control: reembolsoConfirmado
    m_rf_o2 = m_rf_o1 + STEP          # Control -> InterfazMP: confirmacionRecepcion
    m_rf_o3 = m_rf_o2 + STEP          # InterfazMP -> MP: acuseRecibo
    div_rf_e = m_rf_o3 + BOT_PAD
    m_rf_e0 = div_rf_e + TOP_PAD      # MP -> InterfazMP: errorReembolso
    m_rf_e1 = m_rf_e0 + STEP          # InterfazMP -> Control: errorReembolso
    m_rf_e2 = m_rf_e1 + STEP          # Control -> InterfazMP: errorTemporalParaReintento
    m_rf_e3 = m_rf_e2 + STEP          # InterfazMP -> MP: solicitarReintentoPosterior
    alt_rf_end = m_rf_e3 + BOT_PAD
    alt4_end = alt_rf_end + NEST_PAD

    # Consistencia en retornos de Entidades: ok y stockRestituido en ambas ramas
    div_rj = alt4_end + NEST_PAD
    opt_rj_y = div_rj + 34.0
    m_rj1 = opt_rj_y + TOP_PAD        # Control -> Orden: cancelarPorFalloPago()
    m_rj1r = m_rj1 + STEP             # Orden -->> Control: ok
    m_rj2 = m_rj1r + STEP             # Control -> Producto: restituirStockReservado(items)
    m_rj2r = m_rj2 + STEP             # Producto -->> Control: stockRestituido
    opt_rj_end = m_rj2r + BOT_PAD
    m_rj3 = opt_rj_end + STEP
    m_rj4 = m_rj3 + STEP

    div_cg = m_rj4 + BOT_PAD
    opt_cg_y = div_cg + 34.0
    m_cg1 = opt_cg_y + TOP_PAD        # Control -> Orden: marcarReembolsadaYLimpiarEnvio()
    m_cg1r = m_cg1 + STEP             # Orden -->> Control: ok
    m_cg2 = m_cg1r + STEP             # Control -> Producto: restituirStockReservado(items)
    m_cg2r = m_cg2 + STEP             # Producto -->> Control: stockRestituido
    m_cg_pdf = m_cg2r + STEP          # Control ->> InterfazSMTP: enviarComprobanteAnuladoPDF(orden)
    opt_cg_end = m_cg_pdf + BOT_PAD
    m_cg3 = opt_cg_end + STEP
    m_cg4 = m_cg3 + STEP

    # Rama pending compactada para mejorar relación alto/ancho
    div_pn = m_cg4 + BOT_PAD
    note_pn_y = div_pn + 26.0
    m_pn1 = note_pn_y + 56.0
    m_pn2 = m_pn1 + 42.0

    alt3_end = m_pn2 + 26.0
    alt2_end = alt3_end + NEST_PAD
    alt1_end = alt2_end + NEST_PAD
    bot_y = alt1_end + 28.0

    # Líneas de vida BCE
    d.seq_lifeline(x_mpa, top_y, bot_y, "Mercado Pago", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_bce_lifeline(x_bmp, top_y, bot_y, "boundary", [":Interfaz", "MercadoPago"])
    d.seq_bce_lifeline(x_cwh, top_y, bot_y, "control", [":Control", "WebhookPago"])
    d.seq_bce_lifeline(x_ord, top_y, bot_y, "entity", ":Orden")
    d.seq_bce_lifeline(x_prod, top_y, bot_y, "entity", ":Producto")
    d.seq_bce_lifeline(x_cstk, top_y, bot_y, "control", [":Control", "MonitoreoStock"])
    d.seq_bce_lifeline(x_smtp, top_y, bot_y, "boundary", ":InterfazSMTP")

    # Barras de activación terminan limpiamente en y_ultimo_mensaje + 10 px
    d.seq_activation(x_bmp, m_in1 - 4, m_pn2 + 10.0)
    d.seq_activation(x_cwh, m_in2 - 4, m_pn1 + 10.0)
    d.seq_message(x_mpa, x_bmp - 6, m_in1, "notificarEventoPago(ref, firma)", kind="sync", auto_wrap=True)
    d.seq_message(x_bmp + 6, x_cwh - 6, m_in2, "recibirNotificacionPago(ref, firma)", kind="sync", auto_wrap=True)

    d.seq_frame(
        18,
        alt1_y,
        1670,
        alt1_end - alt1_y,
        "alt",
        guard="Firma de autenticidad inválida",
        dividers=[(div_sig, "Firma válida")],
    )
    d.seq_message(x_cwh - 6, x_bmp + 6, m_iv1, "rechazoAutenticidad", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_iv2, "notificacionRechazada", kind="return", auto_wrap=True)

    # Puente explícito InterfazMercadoPago <-> Mercado Pago (consulta oficial)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_cs1, "consultarEstadoOficialPago(ref)", kind="sync", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_cs2, "obtenerPagoOficial(ref)", kind="sync", auto_wrap=True)
    d.seq_frame(
        34,
        alt2_y,
        1638,
        alt2_end - alt2_y,
        "alt",
        guard="Falla de comunicación con pasarela",
        dividers=[(div_ok, "Detalle oficial obtenido")],
    )
    d.seq_message(x_mpa, x_bmp - 6, m_er0, "errorComunicacion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp + 6, x_cwh - 6, m_er1, "errorComunicacion", kind="return", auto_wrap=True)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_er2, "errorTemporalParaReintento", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_er3, "solicitarReintentoPosterior", kind="return", auto_wrap=True)

    d.seq_message(x_mpa, x_bmp - 6, m_det0, "datosOficialesPago(id, res, monto)", kind="return", auto_wrap=True)
    d.seq_message(x_bmp + 6, x_cwh - 6, m_det, "detallePago(ordenId, res, monto)", kind="return", auto_wrap=True)
    d.seq_message(x_cwh + 6, x_ord, m_oq1, "obtenerOrdenYDetalle(ordenId)", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cwh + 6, m_oq2, "orden", kind="return", auto_wrap=True)

    d.seq_frame(
        50,
        alt3_y,
        1606,
        alt3_end - alt3_y,
        "alt",
        guard="resultadoPago == aprobado",
        dividers=[
            (div_rj, "resultadoPago en rechazado, cancelado o expirado"),
            (div_cg, "resultadoPago en reembolsado o contracargo"),
            (div_pn, "resultadoPago en proceso o pendiente"),
        ],
    )
    d.seq_frame(
        66,
        alt4_y,
        1574,
        alt4_end - alt4_y,
        "alt",
        guard="Orden pendiente y montoAbonado >= montoTotal",
        dividers=[
            (div_id, "Orden ya pagada con la misma referencia"),
            (div_na, "Orden inexistente, cancelada, otro cobro o monto insuficiente"),
        ],
    )

    d.seq_message(x_cwh + 6, x_ord, m_cf1, "confirmarPago(ref, montoAbonado)", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cwh + 6, m_cf2, "ordenPagada", kind="return", auto_wrap=True)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_ac1, "confirmacionRecepcion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_ac2, "acuseRecibo", kind="return", auto_wrap=True)

    d.seq_activation(x_cstk, m_ev - 4, m_st4 + 10.0)
    d.seq_message(x_cwh + 6, x_cstk - 6, m_ev, "evaluarUmbralesPostVenta(orden)", kind="sync", label_x=(x_cwh + x_cstk) / 2.0)

    # Despeje ampliado en +24 px a la izquierda de :ControlMonitoreoStock (1365 - 1251 = 114 px)
    d.seq_frame(1040, loop_y, 616, loop_end - loop_y, "loop", guard="Para cada producto vendido en la orden")
    d.seq_message(x_cstk - 6, x_prod, m_sq1, "consultarStockActual()", kind="sync", auto_wrap=True)
    d.seq_message(x_prod, x_cstk - 6, m_sq2, "stockActual", kind="return", auto_wrap=True)
    d.seq_frame(
        1251,
        alt_st_y,
        395,
        alt_st_end - alt_st_y,
        "alt",
        guard="stockActual == 0",
        dividers=[(div_st4, "0 < stockActual < 5")],
    )
    d.seq_message(x_cstk + 6, x_smtp, m_st0, "enviarAlertaStockAgotado(prod)", kind="async", auto_wrap=True)
    d.seq_message(x_cstk + 6, x_smtp, m_st4, "enviarAlertaStockBajo(prod, st)", kind="async", auto_wrap=True)

    d.seq_message(x_cwh + 6, x_smtp, m_vta, "enviarAlertaNuevaVenta(orden)", kind="async", label_x=(x_cwh + x_smtp) / 2.0)
    d.seq_message(x_cwh + 6, x_smtp, m_pdf_ok, "enviarComprobanteClientePDF(orden)", kind="async", label_x=(x_cwh + x_smtp) / 2.0)

    # Idempotente
    d.seq_message(x_cwh - 6, x_bmp + 6, m_id1, "confirmacionIdempotente", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_id2, "acuseRecibo", kind="return", auto_wrap=True)

    # Puente explícito InterfazMercadoPago <-> Mercado Pago (reembolso automático)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_rf_q1, "solicitarReembolsoAutomatico(ref)", kind="sync", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_rf_q2, "crearReembolso(ref)", kind="sync", auto_wrap=True)
    d.seq_frame(
        82,
        alt_rf_y,
        595,
        alt_rf_end - alt_rf_y,
        "alt",
        guard="Reembolso automático aceptado",
        dividers=[(div_rf_e, "Falla al reembolsar automáticamente")],
    )
    d.seq_message(x_mpa, x_bmp - 6, m_rf_o0, "reembolsoAprobado", kind="return", auto_wrap=True)
    d.seq_message(x_bmp + 6, x_cwh - 6, m_rf_o1, "reembolsoConfirmado", kind="return", auto_wrap=True)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_rf_o2, "confirmacionRecepcion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_rf_o3, "acuseRecibo", kind="return", auto_wrap=True)
    d.seq_message(x_mpa, x_bmp - 6, m_rf_e0, "errorReembolso", kind="return", auto_wrap=True)
    d.seq_message(x_bmp + 6, x_cwh - 6, m_rf_e1, "errorReembolso", kind="return", auto_wrap=True)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_rf_e2, "errorTemporalParaReintento", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_rf_e3, "solicitarReintentoPosterior", kind="return", auto_wrap=True)

    # Rechazado / cancelado / expirado (con retornos punteados consistentes de Orden y Producto)
    d.seq_frame(540, opt_rj_y, 625, opt_rj_end - opt_rj_y, "opt", guard="Orden continúa pendiente")
    d.seq_message(x_cwh + 6, x_ord, m_rj1, "cancelarPorFalloPago()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cwh + 6, m_rj1r, "ok", kind="return")
    d.seq_message(x_cwh + 6, x_prod, m_rj2, "restituirStockReservado(items)", kind="sync", label_x=(x_cwh + x_prod) / 2.0)
    d.seq_message(x_prod, x_cwh + 6, m_rj2r, "stockRestituido", kind="return", label_x=(x_cwh + x_prod) / 2.0)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_rj3, "confirmacionRecepcion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_rj4, "acuseRecibo", kind="return", auto_wrap=True)

    # Reembolsado / contracargo (con retornos punteados consistentes de Orden y Producto + PDF anulado)
    d.seq_frame(540, opt_cg_y, 1110, opt_cg_end - opt_cg_y, "opt", guard="Orden en estado pendiente o pagado")
    d.seq_message(x_cwh + 6, x_ord, m_cg1, "marcarReembolsadaYLimpiarEnvio()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cwh + 6, m_cg1r, "ok", kind="return")
    d.seq_message(x_cwh + 6, x_prod, m_cg2, "restituirStockReservado(items)", kind="sync", label_x=(x_cwh + x_prod) / 2.0)
    d.seq_message(x_prod, x_cwh + 6, m_cg2r, "stockRestituido", kind="return", label_x=(x_cwh + x_prod) / 2.0)
    d.seq_message(x_cwh + 6, x_smtp, m_cg_pdf, "enviarComprobanteAnuladoPDF(orden)", kind="async", label_x=(x_cwh + x_smtp) / 2.0)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_cg3, "confirmacionRecepcion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_cg4, "acuseRecibo", kind="return", auto_wrap=True)

    # En proceso / pendiente (compactado)
    d.seq_note_right(x_cwh, note_pn_y, "Conserva estado pendiente y reserva de stock", gap=18.0, min_width=295)
    d.seq_message(x_cwh - 6, x_bmp + 6, m_pn1, "confirmacionRecepcion", kind="return", auto_wrap=True)
    d.seq_message(x_bmp - 6, x_mpa, m_pn2, "acuseRecibo", kind="return", auto_wrap=True)

    out_path = OUT_DIR / "08c-rca-webhook-alertas.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 08d — RCA-03a: Expiración Automática por TTL 30 min (CU-03 / CO-03)
# ======================================================================
def generar_08d_rca_expiracion_ttl() -> Path:
    d = LarmanDiagram(
        title="RCA-03a — Realización de Análisis BCE: Expiración Automática por TTL 30 min (CU-03 / CO-03)",
        subtitle="Barrido periódico cada 5 minutos — Cancelación de órdenes vencidas y restitución atómica de inventario",
        margin=42.0,
    )
    d.seq_msg_font_size = 12.5
    d.seq_guard_font_size = 12.0
    d.add_header(0, 0)

    # 5 participantes con canales amplios y equilibrados
    x_tmp, x_btmp, x_cexp, x_ord, x_prod = (105.0, 350.0, 610.0, 865.0, 1110.0)
    top_y = 92.0
    TOP_PAD = 64.0
    BOT_PAD = 30.0
    STEP = 46.0

    m_1 = 222.0
    m_2 = m_1 + STEP
    m_3 = m_2 + STEP
    m_4 = m_3 + STEP

    loop_y = m_4 + 24.0
    m_5 = loop_y + TOP_PAD
    m_6 = m_5 + STEP
    m_7 = m_6 + STEP
    m_8 = m_7 + STEP
    loop_end = m_8 + BOT_PAD

    m_9 = loop_end + 48.0
    m_10 = m_9 + STEP
    bot_y = m_10 + 36.0

    # Líneas de vida BCE
    d.seq_lifeline(
        x_tmp,
        top_y,
        bot_y,
        ["Temporizador /", "Sistema"],
        stereotype="«actor»",
        underlined=False,
        header_fill=COLOR_SURFACE,
        min_width=155,
    )
    d.seq_bce_lifeline(x_btmp, top_y, bot_y, "boundary", [":Temporizador", "Sistema"])
    d.seq_bce_lifeline(x_cexp, top_y, bot_y, "control", [":ControlExpiracion", "Ordenes"])
    d.seq_bce_lifeline(x_ord, top_y, bot_y, "entity", ":Orden")
    d.seq_bce_lifeline(x_prod, top_y, bot_y, "entity", ":Producto")

    # Barras de activación en frontera y control (cierran limpiamente en y_ultimo_mensaje + 10 px)
    d.seq_activation(x_btmp, m_1 - 4, m_10 + 10.0)
    d.seq_activation(x_cexp, m_2 - 4, m_9 + 10.0)

    d.seq_message(x_tmp, x_btmp - 6, m_1, "disparoPeriodicoCada5Min(ahora)", kind="sync", auto_wrap=True)
    d.seq_message(x_btmp + 6, x_cexp - 6, m_2, "liberarOrdenesExpiradas(ahora)", kind="sync", auto_wrap=True)
    d.seq_message(x_cexp + 6, x_ord, m_3, "buscarPendientesVencidas(> 30 min)", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cexp + 6, m_4, "ordenesExpiradas", kind="return")

    d.seq_frame(510, loop_y, 650, loop_end - loop_y, "loop", guard="Para cada orden expirada aún pendiente")
    d.seq_message(x_cexp + 6, x_prod, m_5, "restituirStockReservado(items)", kind="sync", label_x=(x_cexp + x_prod) / 2.0)
    d.seq_message(x_prod, x_cexp + 6, m_6, "stockRestituido", kind="return", label_x=(x_cexp + x_prod) / 2.0)
    d.seq_message(x_cexp + 6, x_ord, m_7, "marcarCanceladaYLimpiarEnvio()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cexp + 6, m_8, "ordenCancelada", kind="return")

    d.seq_message(x_cexp - 6, x_btmp + 6, m_9, "resumenLiberacion(cantidad)", kind="return", auto_wrap=True)
    d.seq_message(x_btmp - 6, x_tmp, m_10, "cicloCompletado", kind="return")

    out_path = OUT_DIR / "08d-rca-expiracion-ttl.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 08e — RCA-03b: Reembolso Administrativo (CU-06 / CO-05)
# ======================================================================
def generar_08e_rca_reembolso() -> Path:
    d = LarmanDiagram(
        title="RCA-03b — Realización de Análisis BCE: Reembolso Administrativo (CU-06 / CO-05)",
        subtitle="Retorno previo de elegibilidad, puente bidireccional con Mercado Pago y envío de comprobante anulado vía InterfazSMTP",
        margin=42.0,
    )
    d.seq_msg_font_size = 12.5
    d.seq_guard_font_size = 12.0
    d.add_header(0, 0)

    # 8 participantes (incluye InterfazSMTP en el extremo derecho para comprobante anulado post-commit)
    x_adm, x_badm, x_crem, x_ord, x_prod, x_bmp, x_mp, x_smtp = (
        85.0,
        305.0,
        545.0,
        795.0,
        1020.0,
        1255.0,
        1490.0,
        1715.0,
    )
    top_y = 92.0
    TOP_PAD = 64.0
    BOT_PAD = 32.0
    NEST_PAD = 20.0
    STEP = 46.0

    m_1 = 222.0
    m_2 = m_1 + STEP
    m_3 = m_2 + STEP
    m_4 = m_3 + STEP          # Retorno datosElegibilidad ANTES de abrir el alt (UML estricto)

    alt1_y = m_4 + 24.0
    m_5 = alt1_y + TOP_PAD    # Control -> InterfazMP: solicitarDevolucionTotal
    m_6 = m_5 + STEP          # InterfazMP -> Mercado Pago: crearReembolso

    alt2_y = m_6 + 24.0
    m_ok0 = alt2_y + TOP_PAD  # MP -> InterfazMP: devolucionAprobada
    m_ok1 = m_ok0 + STEP      # InterfazMP -> Control: devolucionConfirmada
    m_ok2 = m_ok1 + STEP      # Control -> Producto: restituirStockReservado
    m_ok3 = m_ok2 + STEP      # Producto -> Control: stockRestituido
    m_ok4 = m_ok3 + STEP      # Control -> Orden: marcarReembolsadaYLimpiarEnvio
    m_ok5 = m_ok4 + STEP      # Orden -> Control: ordenReembolsada
    opt_sm_y = m_ok5 + 22.0
    m_ok_sm = opt_sm_y + TOP_PAD  # Control ->> InterfazSMTP: enviarComprobanteAnuladoPDF(orden)
    opt_sm_end = m_ok_sm + BOT_PAD
    m_ok6 = opt_sm_end + STEP     # Control -> IU_PanelAdmin: reembolsoConfirmado(comprobanteEnviado)
    m_ok7 = m_ok6 + STEP          # IU_PanelAdmin -> Admin: mostrarConfirmacionReembolso

    div_er = m_ok7 + BOT_PAD
    m_er0 = div_er + TOP_PAD  # MP -> InterfazMP: errorPasarela
    m_er1 = m_er0 + STEP      # InterfazMP -> Control: errorPasarela
    note_y = m_er1 + 16.0
    m_er2 = note_y + 66.0     # Control -> IU_PanelAdmin: errorReembolsoExterno
    m_er3 = m_er2 + STEP      # IU_PanelAdmin -> Admin: informarErrorPasarela
    alt2_end = m_er3 + BOT_PAD

    div_no = alt2_end + NEST_PAD
    m_no1 = div_no + TOP_PAD  # Control -> IU_PanelAdmin: resultadoIdempotenteORechazo
    m_no2 = m_no1 + STEP      # IU_PanelAdmin -> Admin: informarResultado
    alt1_end = m_no2 + BOT_PAD
    bot_y = alt1_end + 32.0

    # Líneas de vida BCE
    d.seq_lifeline(x_adm, top_y, bot_y, "Administrador", is_actor=True)
    d.seq_bce_lifeline(x_badm, top_y, bot_y, "boundary", [":IU_Panel", "Admin"])
    d.seq_bce_lifeline(x_crem, top_y, bot_y, "control", [":Control", "Reembolso"])
    d.seq_bce_lifeline(x_ord, top_y, bot_y, "entity", ":Orden")
    d.seq_bce_lifeline(x_prod, top_y, bot_y, "entity", ":Producto")
    d.seq_bce_lifeline(x_bmp, top_y, bot_y, "boundary", [":Interfaz", "MercadoPago"])
    d.seq_lifeline(x_mp, top_y, bot_y, "Mercado Pago", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE, min_width=145)
    d.seq_bce_lifeline(x_smtp, top_y, bot_y, "boundary", ":InterfazSMTP")

    # Barras de activación en fronteras (IU_PanelAdmin, InterfazMercadoPago) y control
    d.seq_activation(x_badm, m_1 - 4, m_no2 + 10.0)
    d.seq_activation(x_crem, m_2 - 4, m_no1 + 10.0)
    d.seq_activation(x_bmp, m_5 - 4, m_er1 + 10.0)

    d.seq_message(x_adm, x_badm - 6, m_1, "solicitarReembolso(ordenId)", kind="sync", auto_wrap=True)
    d.seq_message(x_badm + 6, x_crem - 6, m_2, "procesarReembolso(ordenId)", kind="sync", auto_wrap=True)
    d.seq_message(x_crem + 6, x_ord, m_3, "consultarElegibilidadReembolso(id)", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_crem + 6, m_4, "datosElegibilidad(estado, refPago, items)", kind="return", auto_wrap=True)

    d.seq_frame(
        20,
        alt1_y,
        1760,
        alt1_end - alt1_y,
        "alt",
        guard="estado == pagado y referenciaPago != null",
        dividers=[(div_no, "Ya reembolsada o no elegible")],
    )
    d.seq_message(x_crem + 6, x_bmp - 6, m_5, "solicitarDevolucionTotal(referenciaPago)", kind="sync", label_x=(x_crem + x_bmp) / 2.0)
    d.seq_message(x_bmp + 6, x_mp, m_6, "crearReembolso(referenciaPago)", kind="sync", auto_wrap=True)

    d.seq_frame(
        38,
        alt2_y,
        1724,
        alt2_end - alt2_y,
        "alt",
        guard="Devolución confirmada por pasarela",
        dividers=[(div_er, "Error o rechazo en pasarela")],
    )
    d.seq_message(x_mp, x_bmp + 6, m_ok0, "devolucionAprobada", kind="return")
    d.seq_message(x_bmp - 6, x_crem + 6, m_ok1, "devolucionConfirmada", kind="return", label_x=(x_crem + x_bmp) / 2.0)
    d.seq_message(x_crem + 6, x_prod, m_ok2, "restituirStockReservado(items)", kind="sync", label_x=(x_crem + x_prod) / 2.0)
    d.seq_message(x_prod, x_crem + 6, m_ok3, "stockRestituido", kind="return", label_x=(x_crem + x_prod) / 2.0)
    d.seq_message(x_crem + 6, x_ord, m_ok4, "marcarReembolsadaYLimpiarEnvio()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_crem + 6, m_ok5, "ordenReembolsada", kind="return")
    d.seq_frame(
        455,
        opt_sm_y,
        1292,
        opt_sm_end - opt_sm_y,
        "opt",
        guard="Post-confirmación y cliente con correo registrado",
    )
    d.seq_message(x_crem + 6, x_smtp, m_ok_sm, "enviarComprobanteAnuladoPDF(orden)", kind="async", label_x=(x_crem + x_smtp) / 2.0)
    d.seq_message(x_crem - 6, x_badm + 6, m_ok6, "reembolsoConfirmado(comprobanteEnviado)", kind="return", auto_wrap=True)
    d.seq_message(x_badm - 6, x_adm, m_ok7, "mostrarConfirmacionReembolso", kind="return", auto_wrap=True)

    d.seq_message(x_mp, x_bmp + 6, m_er0, "errorPasarela", kind="return")
    d.seq_message(x_bmp - 6, x_crem + 6, m_er1, "errorPasarela", kind="return", label_x=(x_crem + x_bmp) / 2.0)
    d.seq_note_right(x_crem, note_y, "Orden y stock permanecen inalterados", gap=18.0, min_width=270)
    d.seq_message(x_crem - 6, x_badm + 6, m_er2, "errorReembolsoExterno", kind="return")
    d.seq_message(x_badm - 6, x_adm, m_er3, "informarErrorPasarela", kind="return")

    d.seq_message(x_crem - 6, x_badm + 6, m_no1, "resultadoIdempotenteORechazo", kind="return", auto_wrap=True)
    d.seq_message(x_badm - 6, x_adm, m_no2, "informarResultado", kind="return")

    out_path = OUT_DIR / "08e-rca-reembolso.svg"
    d.save(str(out_path))
    return out_path


# ======================================================================
# 08f — RCA-03c: Eliminación Física Administrativa (CU-05 / CO-07)
# ======================================================================
def generar_08f_rca_eliminar_orden() -> Path:
    d = LarmanDiagram(
        title="RCA-03c — Realización de Análisis BCE: Eliminación Física Administrativa (CU-05 / CO-07)",
        subtitle="Retorno previo de estadoActual antes del alt, restitución condicional en pendiente y retorno ordenEliminada",
        margin=42.0,
    )
    d.seq_msg_font_size = 12.5
    d.seq_guard_font_size = 12.0
    d.add_header(0, 0)

    # 5 participantes con canales amplios y equilibrados
    x_adm, x_badm, x_cord, x_ord, x_prod = (90.0, 325.0, 575.0, 845.0, 1105.0)
    top_y = 92.0
    TOP_PAD = 64.0
    BOT_PAD = 32.0
    STEP = 46.0

    m_1 = 222.0
    m_2 = m_1 + STEP
    m_3 = m_2 + STEP
    m_4 = m_3 + STEP           # Retorno estadoActual(estado, items) ANTES del alt (UML estricto)

    alt_y = m_4 + 24.0
    m_p1 = alt_y + TOP_PAD     # Control -> Producto: restituirStockReservado(items)
    m_p2 = m_p1 + STEP         # Producto -> Control: stockRestituido
    m_p3 = m_p2 + STEP         # Control -> Orden: eliminarOrdenYComponentes()
    m_p4 = m_p3 + STEP         # Orden -> Control: ordenEliminada
    m_p5 = m_p4 + STEP         # Control -> IU_PanelAdmin: eliminacionConfirmada
    m_p6 = m_p5 + STEP         # IU_PanelAdmin -> Admin: informarOrdenEliminada

    div_ca = m_p6 + BOT_PAD
    note_c = div_ca + 32.0
    m_c1 = note_c + 66.0       # Control -> Orden: eliminarOrdenYComponentes()
    m_c2 = m_c1 + STEP         # Orden -> Control: ordenEliminada
    m_c3 = m_c2 + STEP         # Control -> IU_PanelAdmin: eliminacionConfirmada
    m_c4 = m_c3 + STEP         # IU_PanelAdmin -> Admin: informarOrdenEliminada

    div_no = m_c4 + BOT_PAD
    m_n1 = div_no + TOP_PAD    # Control -> IU_PanelAdmin: rechazoEstadoNoEliminable
    m_n2 = m_n1 + STEP         # IU_PanelAdmin -> Admin: informarRechazo
    alt_end = m_n2 + BOT_PAD
    bot_y = alt_end + 32.0

    # Líneas de vida BCE
    d.seq_lifeline(x_adm, top_y, bot_y, "Administrador", is_actor=True)
    d.seq_bce_lifeline(x_badm, top_y, bot_y, "boundary", [":IU_Panel", "Admin"])
    d.seq_bce_lifeline(x_cord, top_y, bot_y, "control", [":ControlGestion", "Ordenes"])
    d.seq_bce_lifeline(x_ord, top_y, bot_y, "entity", ":Orden")
    d.seq_bce_lifeline(x_prod, top_y, bot_y, "entity", ":Producto")

    # Barras de activación en frontera y control (cierran en y_ultimo_mensaje + 10 px, antes de alt_end)
    d.seq_activation(x_badm, m_1 - 4, m_n2 + 10.0)
    d.seq_activation(x_cord, m_2 - 4, m_n1 + 10.0)

    d.seq_message(x_adm, x_badm - 6, m_1, "solicitarEliminacionOrden(id)", kind="sync", auto_wrap=True)
    d.seq_message(x_badm + 6, x_cord - 6, m_2, "eliminarOrden(ordenId)", kind="sync")
    d.seq_message(x_cord + 6, x_ord, m_3, "consultarEstadoActual(ordenId)", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cord + 6, m_4, "estadoActual(estado, items)", kind="return", auto_wrap=True)

    d.seq_frame(
        20,
        alt_y,
        1140,
        alt_end - alt_y,
        "alt",
        guard="estado == pendiente",
        dividers=[
            (div_ca, "estado == cancelado"),
            (div_no, "estado pagado, enviado, entregado o reembolsado"),
        ],
    )
    d.seq_message(x_cord + 6, x_prod, m_p1, "restituirStockReservado(items)", kind="sync", label_x=(x_cord + x_prod) / 2.0)
    d.seq_message(x_prod, x_cord + 6, m_p2, "stockRestituido", kind="return", label_x=(x_cord + x_prod) / 2.0)
    d.seq_message(x_cord + 6, x_ord, m_p3, "eliminarOrdenYComponentes()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cord + 6, m_p4, "ordenEliminada", kind="return")
    d.seq_message(x_cord - 6, x_badm + 6, m_p5, "eliminacionConfirmada", kind="return")
    d.seq_message(x_badm - 6, x_adm, m_p6, "informarOrdenEliminada", kind="return")

    d.seq_note_right(x_cord, note_c, "No vuelve a sumar stock (ya fue restituido al cancelar)", gap=18.0, min_width=340)
    d.seq_message(x_cord + 6, x_ord, m_c1, "eliminarOrdenYComponentes()", kind="sync", auto_wrap=True)
    d.seq_message(x_ord, x_cord + 6, m_c2, "ordenEliminada", kind="return")
    d.seq_message(x_cord - 6, x_badm + 6, m_c3, "eliminacionConfirmada", kind="return")
    d.seq_message(x_badm - 6, x_adm, m_c4, "informarOrdenEliminada", kind="return")

    d.seq_message(x_cord - 6, x_badm + 6, m_n1, "rechazoEstadoNoEliminable", kind="return", auto_wrap=True)
    d.seq_message(x_badm - 6, x_adm, m_n2, "informarRechazo", kind="return")

    out_path = OUT_DIR / "08f-rca-eliminar-orden.svg"
    d.save(str(out_path))
    return out_path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    _verificar_elementos_bce()

    generadores = [
        generar_08a_clases_analisis_bce,
        generar_08b_rca_checkout,
        generar_08c_rca_webhook_alertas,
        generar_08d_rca_expiracion_ttl,
        generar_08e_rca_reembolso,
        generar_08f_rca_eliminar_orden,
    ]
    for fn in generadores:
        out_path = fn()
        size_kb = out_path.stat().st_size / 1024.0
        print(f"Generado: {out_path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
