#!/usr/bin/env python3
"""
Tanda 1 — Generador de diagramas UML 2.0 (notación estricta de Craig Larman)
en SVG puro para los documentos de Análisis de ElectroStore:

  1. docs/specs-svg/diagramas/01-modelo-dominio.svg
  2. docs/specs-svg/diagramas/02-casos-de-uso.svg
  3. docs/specs-svg/diagramas/04a-estado-comercial.svg
  4. docs/specs-svg/diagramas/04b-estado-logistico.svg

Lee en modo solo-lectura `docs/specs/01-modelo-dominio.md`,
`docs/specs/02-casos-de-uso.md` y `docs/specs/04-estados-y-reglas.md` para
verificar coherencia exacta con la fuente de verdad sin modificarla.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from uml_larman_svg import LarmanDiagram  # noqa: E402

SPECS_DIR = REPO_ROOT / "docs" / "specs"
OUT_DIR = REPO_ROOT / "docs" / "specs-svg" / "diagramas"


def parse_domain_classes(md_path: Path) -> dict[str, list[str]]:
    """Extrae las clases conceptuales y sus atributos desde docs/specs/01-modelo-dominio.md."""
    text = md_path.read_text(encoding="utf-8")
    m = re.search(r"```mermaid\n(.*?)\n```", text, re.DOTALL)
    assert m, f"No se encontró bloque Mermaid en {md_path}"
    block = m.group(1)

    classes: dict[str, list[str]] = {}
    for cls_match in re.finditer(r"class\s+(\w+)\s*\{([^}]*)\}", block):
        cls_name = cls_match.group(1)
        attrs = [line.strip() for line in cls_match.group(2).splitlines() if line.strip()]
        classes[cls_name] = attrs
    return classes


def generar_01_modelo_dominio() -> Path:
    classes = parse_domain_classes(SPECS_DIR / "01-modelo-dominio.md")
    expected = {
        "Categoria",
        "Producto",
        "ImagenProducto",
        "BannerPromocional",
        "Cliente",
        "CarritoDeCompras",
        "ItemCarrito",
        "Orden",
        "ItemOrden",
        "Envio",
        "DireccionEntrega",
        "Pago",
        "ComprobanteInterno",
    }
    missing = expected - set(classes)
    assert not missing, f"Faltan clases conceptuales en 01-modelo-dominio.md: {missing}"

    d = LarmanDiagram(
        title="ElectroStore — Modelo de Dominio Conceptual (UML 2.0 / Craig Larman)",
        subtitle="Clases conceptuales de 2 compartimentos (sin métodos ni claves foráneas), composiciones, multiplicidades y dirección de lectura",
        margin=42.0,
    )
    d.add_header(0, 0)

    # ---- Fila 1: Cliente, CarritoDeCompras, ItemCarrito, Producto, Categoria ----
    c_cli = d.conceptual_class(0, 96, "Cliente", classes["Cliente"], min_width=195)
    c_car = d.conceptual_class(335, 114, "CarritoDeCompras", classes["CarritoDeCompras"], min_width=210)
    c_ica = d.conceptual_class(685, 124, "ItemCarrito", classes["ItemCarrito"], min_width=165)
    c_pro = d.conceptual_class(995, 86, "Producto", classes["Producto"], min_width=205)
    c_cat = d.conceptual_class(1345, 114, "Categoria", classes["Categoria"], min_width=195)

    # ---- Fila 2: Orden, ItemOrden, ImagenProducto, BannerPromocional ----
    c_ord = d.conceptual_class(0, 385, "Orden", classes["Orden"], min_width=205)
    c_ior = d.conceptual_class(385, 396, "ItemOrden", classes["ItemOrden"], min_width=220)
    img_y = max(445.0, c_pro.bottom + 82.0)
    c_img = d.conceptual_class(995, img_y, "ImagenProducto", classes["ImagenProducto"], min_width=205)
    c_ban = d.conceptual_class(1345, 340, "BannerPromocional", classes["BannerPromocional"], min_width=195)

    # ---- Fila 3: Pago, Envio, DireccionEntrega ----
    c_pag = d.conceptual_class(0, 665, "Pago", classes["Pago"], min_width=205)
    c_env = d.conceptual_class(385, 650, "Envio", classes["Envio"], min_width=220)
    c_dir = d.conceptual_class(790, 575, "DireccionEntrega", classes["DireccionEntrega"], min_width=235)

    # ---- Fila 4: ComprobanteInterno (debajo de Pago, conectado a Orden por corredor izquierdo) ----
    c_cmp = d.conceptual_class(0, 868, "ComprobanteInterno", classes["ComprobanteInterno"], min_width=225)

    # ---- Asociaciones y Composiciones exactas (sin flechas de navegabilidad) ----

    # 1. Cliente (0..1) -- (0..1) CarritoDeCompras : mantiene ▶
    y1 = c_car.cy
    d.association(
        [(c_cli.right, y1), (c_car.left, y1)],
        mult_start="0..1",
        mult_end="0..1",
        mult_start_offset=(22, -10),
        mult_end_offset=(-22, -10),
        label="mantiene",
        reading_dir="right",
        label_pos=((c_cli.right + c_car.left) / 2.0, y1 + 20),
    )

    # 2. CarritoDeCompras (1) ◆-- (0..*) ItemCarrito : contiene ▶
    y2 = c_ica.cy
    d.association(
        [(c_car.right, y2), (c_ica.left, y2)],
        composition_start=True,
        mult_start="1",
        mult_end="0..*",
        mult_start_offset=(24, -11),
        mult_end_offset=(-22, -11),
        label="contiene",
        reading_dir="right",
        label_pos=((c_car.right + c_ica.left) / 2.0, y2 + 20),
    )

    # 3. ItemCarrito (0..*) -- (1) Producto : referencia ▶
    d.association(
        [(c_ica.right, y2), (c_pro.left, y2)],
        mult_start="0..*",
        mult_end="1",
        mult_start_offset=(22, -10),
        mult_end_offset=(-18, -10),
        label="referencia",
        reading_dir="right",
        label_pos=((c_ica.right + c_pro.left) / 2.0, y2 + 20),
    )

    # 4. Categoria (0..1) -- (0..*) Producto : ◀ agrupa (se lee de Categoria hacia Producto)
    y4 = c_cat.cy
    d.association(
        [(c_pro.right, y4), (c_cat.left, y4)],
        mult_start="0..*",
        mult_end="0..1",
        mult_start_offset=(22, -10),
        mult_end_offset=(-22, -10),
        label="agrupa",
        reading_dir="left",
        label_pos=((c_pro.right + c_cat.left) / 2.0, y4 + 20),
    )

    # 5. Producto (1) ◆-- (0..6) ImagenProducto : posee ▼
    x_pro = c_pro.cx
    d.association(
        [(x_pro, c_pro.bottom), (x_pro, c_img.top)],
        composition_start=True,
        mult_start="1",
        mult_end="0..6",
        mult_start_offset=(16, 26),
        mult_end_offset=(24, -12),
        label="posee",
        reading_dir="down",
        label_pos=(x_pro + 44, (c_pro.bottom + c_img.top) / 2.0 + 4),
    )

    # 6. Cliente (0..1) -- (0..*) Orden : realiza ▼
    x_cli = c_cli.cx
    d.association(
        [(x_cli, c_cli.bottom), (x_cli, c_ord.top)],
        mult_start="0..1",
        mult_end="0..*",
        mult_start_offset=(22, 18),
        mult_end_offset=(22, -12),
        label="realiza",
        reading_dir="down",
        label_pos=(x_cli + 48, (c_cli.bottom + c_ord.top) / 2.0 + 4),
    )

    # 7. Orden (1) ◆-- (1..*) ItemOrden : contiene ▶
    y7 = c_ior.cy
    d.association(
        [(c_ord.right, y7), (c_ior.left, y7)],
        composition_start=True,
        mult_start="1",
        mult_end="1..*",
        mult_start_offset=(24, -11),
        mult_end_offset=(-22, -11),
        label="contiene",
        reading_dir="right",
        label_pos=((c_ord.right + c_ior.left) / 2.0, y7 + 20),
    )

    # 8. ItemOrden (0..*) -- (1) Producto : referencia ▶ (corredor libre x=905)
    corridor_x = c_pro.left - 85
    pro_attach_y = c_pro.anchor("left", 0.78)[1]
    d.association(
        [(c_ior.right, c_ior.cy), (corridor_x, c_ior.cy), (corridor_x, pro_attach_y), (c_pro.left, pro_attach_y)],
        mult_start="0..*",
        mult_end="1",
        mult_start_offset=(24, -10),
        mult_end_offset=(-16, -10),
        label="referencia",
        reading_dir="right",
        label_pos=((c_ior.right + corridor_x) / 2.0, c_ior.cy - 10),
    )

    # 9. Orden (1) -- (1) Pago : se liquida mediante ▼
    x_ord = c_ord.cx
    d.association(
        [(x_ord, c_ord.bottom), (x_ord, c_pag.top)],
        mult_start="1",
        mult_end="1",
        mult_start_offset=(-14, 18),
        mult_end_offset=(-14, -12),
        label="se liquida mediante",
        reading_dir="down",
        label_pos=(x_ord + 84, (c_ord.bottom + c_pag.top) / 2.0 + 4),
    )

    # 10. Orden (1) ◆-- (1) Envio : se despacha mediante ▼ (corredor libre entre x=205 y x=385)
    ord_env_y = c_ord.anchor("right", 0.80)[1]
    env_corridor_x = (c_ord.right + c_env.left) / 2.0
    d.association(
        [(c_ord.right, ord_env_y), (env_corridor_x, ord_env_y), (env_corridor_x, c_env.cy), (c_env.left, c_env.cy)],
        composition_start=True,
        mult_start="1",
        mult_end="1",
        mult_start_offset=(24, -11),
        mult_end_offset=(-16, -10),
        label="se despacha mediante",
        reading_dir="down",
        label_pos=(env_corridor_x + 4, (ord_env_y + c_env.cy) / 2.0 + 18),
    )

    # 11. Envio (1) ◆-- (0..1) DireccionEntrega : entrega en ▶
    y11 = c_env.cy
    d.association(
        [(c_env.right, y11), (c_dir.left, y11)],
        composition_start=True,
        mult_start="1",
        mult_end="0..1",
        mult_start_offset=(24, -11),
        mult_end_offset=(-22, -11),
        label="entrega en",
        reading_dir="right",
        label_pos=((c_env.right + c_dir.left) / 2.0, y11 + 20),
    )

    # 12. Orden (1) -- (0..1) ComprobanteInterno : emite ▼ (corredor izquierdo libre x=-76)
    cmp_corridor_x = -76.0
    d.association(
        [(c_ord.left, c_ord.cy), (cmp_corridor_x, c_ord.cy), (cmp_corridor_x, c_cmp.cy), (c_cmp.left, c_cmp.cy)],
        mult_start="1",
        mult_end="0..1",
        mult_start_offset=(-18, -10),
        mult_end_offset=(-24, -10),
        label="emite",
        reading_dir="down",
        label_pos=(cmp_corridor_x - 4, (c_ord.cy + c_cmp.cy) / 2.0),
    )

    # Nota UML aclaratoria (esquina inferior derecha)
    note_y = max(610.0, c_img.bottom + 36.0, c_ban.bottom + 36.0)
    note1 = d.uml_note(
        1120,
        note_y,
        [
            "Reglas conceptuales clave:",
            "• Pago representa la solicitud única de cobro",
            "  de la orden (multiplicidad 1..1 aun si expira).",
            "• DireccionEntrega solo existe cuando",
            "  Envio.modalidad = envio_domicilio (0..1).",
            "• ComprobanteInterno (0..1): solo en órdenes",
            "  pagadas/reembolsadas (ARS + Ley 27.743).",
            "• Producto incluye precioSinImpuestos (Ley 27.743)",
            "  y hasta 6 imágenes ordenadas (0..6).",
            "• BannerPromocional es autónomo en portada.",
            "• Sin métodos ni claves foráneas (Craig Larman).",
        ],
        min_width=405,
    )

    # Nota de leyenda UML
    d.uml_note(
        1120,
        note1.bottom + 18.0,
        [
            "Notación UML 2.0 (Modelo de Dominio):",
            "◆── Composición (ciclo de vida dependiente)",
            "─── Asociación conceptual (sin flecha)",
            "▶ ◀ ▼ Dirección de lectura del verbo",
        ],
        min_width=405,
    )

    out_path = OUT_DIR / "01-modelo-dominio.svg"
    d.save(str(out_path))
    return out_path


def generar_02_casos_de_uso() -> Path:
    md_text = (SPECS_DIR / "02-casos-de-uso.md").read_text(encoding="utf-8")
    for cu_id in [f"CU-0{i}" for i in range(1, 10)]:
        assert cu_id in md_text, f"Falta {cu_id} en 02-casos-de-uso.md"

    d = LarmanDiagram(
        title="ElectroStore — Diagrama de Casos de Uso (UML 2.0 / Craig Larman)",
        subtitle="Actores humanos (stick-figure), actores no humanos / externos («actor»), límite del sistema y relaciones UML",
        margin=42.0,
    )
    d.add_header(0, 0)

    # Títulos de columnas
    d.text_label(100, 82, "ACTORES PRIMARIOS", size=12.5, bold=True, anchor="middle", fill="#334155")
    d.text_label(1250, 82, "ACTORES SECUNDARIOS", size=12.5, bold=True, anchor="middle", fill="#334155")

    # Límite del sistema ElectroStore
    d.system_boundary(265, 96, 770, 830, "ElectroStore")

    # ---- Actores Primarios (izquierda) ----
    a_cli = d.stick_figure(100, 155, "Cliente")
    a_sys = d.actor_box(12, 415, ["Temporizador /", "Sistema"], stereotype="«actor»", min_width=176)
    a_adm = d.stick_figure(100, 680, "Administrador")

    # ---- Casos de Uso (9 óvalos dentro del límite del sistema) ----
    uc_cx = 595.0
    uc08 = d.use_case_oval(
        uc_cx,
        165,
        ["CU-08: Consultar Catálogo, Favoritos", "y Compartir Producto"],
        min_rx=225,
        fill="#F0FDF4",
    )
    uc01 = d.use_case_oval(uc_cx, 250, "CU-01: Procesar Compra y Checkout", min_rx=225)
    uc02 = d.use_case_oval(uc_cx, 335, "CU-02: Confirmar o Rechazar Pago vía Webhook", min_rx=225)
    uc03 = d.use_case_oval(uc_cx, 420, "CU-03: Liberar Órdenes Pendientes Expiradas", min_rx=225)
    uc07 = d.use_case_oval(uc_cx, 505, "CU-07: Monitorear y Alertar Stock Bajo y Agotado", min_rx=225)
    uc04 = d.use_case_oval(
        uc_cx,
        590,
        ["CU-04: Gestionar Catálogo, Banners", "e Importación (.xlsx)"],
        min_rx=225,
    )
    uc05 = d.use_case_oval(
        uc_cx,
        678,
        ["CU-05: Gestionar Órdenes, Logística", "y Comprobantes PDF"],
        min_rx=225,
    )
    uc06 = d.use_case_oval(uc_cx, 768, "CU-06: Procesar Reembolso", min_rx=225)
    uc09 = d.use_case_oval(uc_cx, 855, "CU-09: Consultar Métricas de Ventas", min_rx=225, fill="#F0FDF4")

    # ---- Actores Secundarios / Externos (derecha — cajas «actor») ----
    a_geo = d.actor_box(1160, 145, "API Georef", stereotype="«actor»", min_width=180)
    a_and = d.actor_box(1160, 260, "Andreani", stereotype="«actor»", min_width=180)
    a_mp = d.actor_box(1160, 405, "Mercado Pago", stereotype="«actor»", min_width=180)
    a_smtp = d.actor_box(1160, 565, "Servicio SMTP", stereotype="«actor»", min_width=180)

    # ---- Asociaciones sólidas SIN puntas de flecha (Larman) ----
    # Cliente -> CU-08, CU-01
    d.use_case_link(a_cli.anchor("right", 0.45), uc08.perimeter_point(*a_cli.anchor("right", 0.45)))
    d.use_case_link(a_cli.anchor("right", 0.58), uc01.perimeter_point(*a_cli.anchor("right", 0.58)))

    # Temporizador / Sistema -> CU-03, CU-07
    d.use_case_link(a_sys.anchor("right", 0.35), uc03.perimeter_point(*a_sys.anchor("right", 0.35)))
    d.use_case_link(a_sys.anchor("right", 0.65), uc07.perimeter_point(*a_sys.anchor("right", 0.65)))

    # Administrador -> CU-04, CU-05, CU-06, CU-09
    d.use_case_link(a_adm.anchor("right", 0.30), uc04.perimeter_point(*a_adm.anchor("right", 0.30)))
    d.use_case_link(a_adm.anchor("right", 0.45), uc05.perimeter_point(*a_adm.anchor("right", 0.45)))
    d.use_case_link(a_adm.anchor("right", 0.60), uc06.perimeter_point(*a_adm.anchor("right", 0.60)))
    d.use_case_link(a_adm.anchor("right", 0.75), uc09.perimeter_point(*a_adm.anchor("right", 0.75)))

    # CU-01 -> API Georef, Andreani, Mercado Pago
    d.use_case_link(uc01.perimeter_point(*a_geo.anchor("left", 0.5)), a_geo.anchor("left", 0.5))
    d.use_case_link(uc01.perimeter_point(*a_and.anchor("left", 0.5)), a_and.anchor("left", 0.5))
    d.use_case_link(uc01.perimeter_point(*a_mp.anchor("left", 0.25)), a_mp.anchor("left", 0.25))

    # CU-02 -> Mercado Pago (iniciador asíncrono + verificación) y Servicio SMTP (alertas + comprobante PDF)
    d.use_case_link(uc02.perimeter_point(*a_mp.anchor("left", 0.5)), a_mp.anchor("left", 0.5))
    d.use_case_link(uc02.perimeter_point(*a_smtp.anchor("left", 0.2)), a_smtp.anchor("left", 0.2))

    # CU-07 -> Servicio SMTP
    d.use_case_link(uc07.perimeter_point(*a_smtp.anchor("left", 0.45)), a_smtp.anchor("left", 0.45))

    # CU-05 -> Servicio SMTP (reenvío manual de comprobante PDF)
    d.use_case_link(uc05.perimeter_point(*a_smtp.anchor("left", 0.7)), a_smtp.anchor("left", 0.7))

    # CU-06 -> Mercado Pago y Servicio SMTP (comprobante ANULADO - REEMBOLSADO)
    d.use_case_link(uc06.perimeter_point(*a_mp.anchor("left", 0.8)), a_mp.anchor("left", 0.8))
    d.use_case_link(uc06.perimeter_point(*a_smtp.anchor("left", 0.9)), a_smtp.anchor("left", 0.9))

    # ---- Relación «extend» (punteada con punta abierta): CU-07 -> CU-02 ----
    ext_x = 950.0
    d.use_case_dependency(
        [(uc07.right, uc07.cy), (ext_x, uc07.cy), (ext_x, uc02.cy), (uc02.right + 2, uc02.cy)],
        stereotype="«extend»",
        label_pos=(ext_x, (uc07.cy + uc02.cy) / 2.0 + 4),
    )

    # Notas UML aclaratorias
    d.uml_note(
        1075,
        715,
        [
            "Notas del diagrama:",
            "• Mercado Pago actúa como iniciador",
            "  asíncrono de CU-02 vía webhook.",
            "• «extend» (CU-07 → CU-02): condición",
            "  [stock < 5 al confirmar pago].",
            "• Óvalos verdes: formato breve (CU-08, CU-09).",
        ],
        min_width=310,
        attach_to=(a_mp.cx, a_mp.bottom),
    )

    out_path = OUT_DIR / "02-casos-de-uso.svg"
    d.save(str(out_path))
    return out_path


def generar_04a_estado_comercial() -> Path:
    md_text = (SPECS_DIR / "04-estados-y-reglas.md").read_text(encoding="utf-8")
    for st in ("pendiente", "pagado", "enviado", "entregado", "cancelado", "reembolsado"):
        assert st in md_text, f"Falta estado {st} en 04-estados-y-reglas.md"

    d = LarmanDiagram(
        title="ElectroStore — Máquina de Estados: Ciclo Comercial (Orden.estado)",
        subtitle="Notación UML 2.0 estricta: evento [guarda] / acción (con reserva atómica y restitución única de stock)",
        margin=42.0,
    )
    d.add_header(0, 0)

    # ---- Nodos principales ----
    init = d.initial_state(24, 232, r=10)
    st_pen = d.state_box(315, 200, "pendiente", fill="#FEF3C7", stroke="#B45309")
    st_pag = d.state_box(825, 200, "pagado", fill="#DCFCE7", stroke="#15803D")
    st_env = d.state_box(1195, 200, "enviado", fill="#DBEAFE", stroke="#1D4ED8")
    st_ent = d.state_box(1195, 425, "entregado", fill="#E2E8F0", stroke="#334155")
    st_can = d.state_box(315, 575, "cancelado", fill="#FEE2E2", stroke="#B91C1C")
    st_ree = d.state_box(825, 575, "reembolsado", fill="#F3E8FF", stroke="#7E22CE")

    # ---- Estados finales ----
    fin_pen = d.final_state(75, 365, r=13)
    fin_can = d.final_state(st_can.cx, 752, r=13)
    fin_ree = d.final_state(st_ree.cx, 752, r=13)
    fin_ent = d.final_state(st_ent.cx, 608, r=13)

    # ---- Transiciones ----
    # 1. ● -> pendiente
    d.transition_arrow(
        [(init.right, init.cy), (st_pen.left - 2, init.cy)],
        label_lines=["Crear orden", "/ reserva atómica de stock, TTL 30 min"],
        label_pos=((init.right + st_pen.left) / 2.0, init.cy - 22),
    )

    # 2. Auto-transición pendiente -> pendiente
    loop_d = f"M {st_pen.cx - 38:.1f} {st_pen.top:.1f} C {st_pen.cx - 38:.1f} 130, {st_pen.cx + 38:.1f} 130, {st_pen.cx + 38:.1f} {st_pen.top - 3:.1f}"
    d.transition_arrow(
        [(st_pen.cx - 38, st_pen.top), (st_pen.cx, 130), (st_pen.cx + 38, st_pen.top)],
        curved_d=loop_d,
        label_lines=[
            "Webhook MP (pending, in_process, authorized)",
            "/ conserva reserva",
        ],
        label_pos=(st_pen.cx, 108),
    )

    # 3. pendiente -> pagado (Webhook MP approved)
    y_up = st_pen.top + 18
    d.transition_arrow(
        [(st_pen.right, y_up), (st_pag.left - 2, y_up)],
        label_lines=[
            "Webhook MP (approved) [monto >= total]",
            "/ registra pago sin descontar stock",
        ],
        label_pos=((st_pen.right + st_pag.left) / 2.0, y_up - 24),
    )

    # 4. pendiente -> pagado (Admin manual)
    y_dn = st_pen.bottom - 16
    d.transition_arrow(
        [(st_pen.right, y_dn), (st_pag.left - 2, y_dn)],
        label_lines=["Admin actualiza estado manualmente"],
        label_pos=((st_pen.right + st_pag.left) / 2.0, y_dn + 22),
    )

    # 5. pagado -> enviado
    d.transition_arrow(
        [(st_pag.right, st_pag.cy), (st_env.left - 2, st_env.cy)],
        label_lines=["Admin marca como enviado"],
        label_pos=((st_pag.right + st_env.left) / 2.0, st_pag.cy - 14),
    )

    # 6. enviado -> entregado
    d.transition_arrow(
        [(st_env.cx, st_env.bottom), (st_ent.cx, st_ent.top - 2)],
        label_lines=["Admin confirma entrega"],
        label_pos=(st_env.cx + 12, (st_env.bottom + st_ent.top) / 2.0 + 4),
        label_anchor="start",
    )

    # 7. entregado -> ◉
    d.transition_arrow([(st_ent.cx, st_ent.bottom), (fin_ent.cx, fin_ent.top - 2)])

    # 8. pendiente -> ◉ (eliminación física directa)
    p_del_x = st_pen.anchor("bottom", 0.16)[0]
    d.transition_arrow(
        [(p_del_x, st_pen.bottom), (p_del_x, fin_pen.cy), (fin_pen.right + 2, fin_pen.cy)],
        label_lines=["Admin elimina físicamente", "/ restituye stock"],
        label_pos=((p_del_x + fin_pen.right) / 2.0, fin_pen.cy - 22),
    )

    # 9. pendiente -> cancelado (3 disparadores)
    d.transition_arrow(
        [(st_pen.cx, st_pen.bottom), (st_can.cx, st_can.top - 2)],
        label_lines=[
            "Webhook MP (rejected, cancelled, expired) / restituye stock",
            "Expiración TTL [antigüedad > 30 min] / restituye stock",
            "Admin cancela manualmente / restituye stock",
        ],
        label_pos=(st_pen.cx - 14, 444),
        label_anchor="end",
    )

    # 10. cancelado -> ◉
    d.transition_arrow(
        [(st_can.cx, st_can.bottom), (fin_can.cx, fin_can.top - 2)],
        label_lines=["Admin elimina físicamente", "/ sin restituir stock"],
        label_pos=(st_can.cx + 14, (st_can.bottom + fin_can.top) / 2.0 - 4),
        label_anchor="start",
    )

    # 11. pendiente -> reembolsado (corredor libre por encima de cancelado)
    p_ref_x = st_pen.anchor("bottom", 0.84)[0]
    mid_y = 505.0
    turn_x = st_ree.left - 90
    d.transition_arrow(
        [(p_ref_x, st_pen.bottom), (p_ref_x, mid_y), (turn_x, mid_y), (turn_x, st_ree.cy), (st_ree.left - 2, st_ree.cy)],
        label_lines=["Webhook MP (refunded, charged_back)", "/ restituye stock"],
        label_pos=((p_ref_x + turn_x) / 2.0, mid_y - 24),
    )

    # 12. pagado -> reembolsado
    d.transition_arrow(
        [(st_pag.cx, st_pag.bottom), (st_ree.cx, st_ree.top - 2)],
        label_lines=[
            "Admin ejecuta reembolso en MP",
            "/ restituye stock, limpia estado_envio",
            "Webhook MP (refunded, charged_back)",
            "/ restituye stock, limpia estado_envio",
        ],
        label_pos=(st_pag.cx + 12, 382),
        label_anchor="start",
    )

    # 13. reembolsado -> ◉
    d.transition_arrow([(st_ree.cx, st_ree.bottom), (fin_ree.cx, fin_ree.top - 2)])

    # Nota UML de eliminación física
    d.uml_note(
        1060,
        668,
        [
            "Invariante RN-06 (Eliminación física):",
            "Solo las órdenes en pendiente o cancelado",
            "pueden eliminarse físicamente (CO-07).",
            "Desde pendiente restituye stock; desde",
            "cancelado borra sin volver a sumar stock.",
        ],
        min_width=310,
    )

    out_path = OUT_DIR / "04a-estado-comercial.svg"
    d.save(str(out_path))
    return out_path


def generar_04b_estado_logistico() -> Path:
    d = LarmanDiagram(
        title="ElectroStore — Máquina de Estados: Ciclo Logístico (Orden.estado_envio)",
        subtitle="Seguimiento logístico habilitado exclusivamente cuando Orden.estado pertenece a {pagado, enviado}",
        margin=42.0,
    )
    d.add_header(0, 0)

    # ---- Estados externos y compuesto ----
    init_ext = d.initial_state(24, 215, r=10)
    st_none = d.state_box(
        215,
        182,
        "Sin gestión logística",
        subtitle="(estado_envio = null)",
        min_width=195,
        fill="#F1F5F9",
        stroke="#475569",
    )
    fin_none = d.final_state(st_none.cx, 442, r=13)

    comp = d.composite_state(
        575,
        96,
        635,
        465,
        "Habilitado [Orden.estado ∈ {pagado, enviado}]",
        header_fill="#DBEAFE",
        body_fill="#F8FAFC",
        stroke="#1E40AF",
    )

    fin_ref = d.final_state(1395, 240, r=13)
    fin_done = d.final_state(1395, 435, r=13)

    # ---- Estados internos dentro de Habilitado ----
    init_in = d.initial_state(626, 200, r=8)
    st_prep = d.state_box(795, 170, "Preparando", min_width=165, fill="#FEF3C7", stroke="#B45309")
    st_pick = d.state_box(625, 322, "Listo para Retiro", min_width=180, fill="#E0F2FE", stroke="#0369A1")
    st_ship = d.state_box(955, 322, "Enviado", min_width=180, fill="#DBEAFE", stroke="#1D4ED8")
    st_done = d.state_box(795, 472, "Entregado", min_width=165, fill="#DCFCE7", stroke="#15803D")

    # ---- Transiciones externas ----
    # ● -> Sin gestión logística
    d.transition_arrow(
        [(init_ext.right, init_ext.cy), (st_none.left - 2, init_ext.cy)],
        label_lines=["Orden creada", "[estado = pendiente]"],
        label_pos=((init_ext.right + st_none.left) / 2.0, init_ext.cy - 22),
    )

    # Sin gestión logística -> Habilitado
    d.transition_arrow(
        [(st_none.right, st_none.cy), (comp.left - 2, st_none.cy)],
        label_lines=["Pago confirmado", "[estado = pagado]"],
        label_pos=((st_none.right + comp.left) / 2.0, st_none.cy - 22),
    )

    # Sin gestión logística -> ◉
    d.transition_arrow(
        [(st_none.cx, st_none.bottom), (fin_none.cx, fin_none.top - 2)],
        label_lines=["Orden cancelada,", "expirada o eliminada"],
        label_pos=(st_none.cx - 14, (st_none.bottom + fin_none.top) / 2.0 - 4),
        label_anchor="end",
    )

    # Habilitado -> ◉ (reembolso)
    d.transition_arrow(
        [(comp.right, fin_ref.cy), (fin_ref.left - 2, fin_ref.cy)],
        label_lines=["Orden reembolsada", "/ estado_envio = null"],
        label_pos=((comp.right + fin_ref.left) / 2.0, fin_ref.cy - 22),
    )

    # Habilitado -> ◉ (entrega completada)
    d.transition_arrow(
        [(comp.right, fin_done.cy), (fin_done.left - 2, fin_done.cy)],
        label_lines=["Entrega completada", "[estado = entregado]"],
        label_pos=((comp.right + fin_done.left) / 2.0, fin_done.cy - 22),
    )

    # ---- Transiciones internas dentro de Habilitado ----
    # ● interno -> Preparando
    d.transition_arrow(
        [(init_in.right, init_in.cy), (st_prep.left - 2, init_in.cy)],
        label_lines=["Admin inicia", "preparación"],
        label_pos=((init_in.right + st_prep.left) / 2.0, init_in.cy - 20),
    )

    # Preparando -> Listo para Retiro
    p_left_x = st_prep.anchor("bottom", 0.25)[0]
    d.transition_arrow(
        [(p_left_x, st_prep.bottom), (p_left_x, 274), (st_pick.cx, 274), (st_pick.cx, st_pick.top - 2)],
        label_lines=["[modalidad = retiro_local]"],
        label_pos=(st_pick.cx - 10, 265),
        label_anchor="middle",
    )

    # Preparando -> Enviado
    p_right_x = st_prep.anchor("bottom", 0.75)[0]
    d.transition_arrow(
        [(p_right_x, st_prep.bottom), (p_right_x, 274), (st_ship.cx, 274), (st_ship.cx, st_ship.top - 2)],
        label_lines=["[modalidad = envio_domicilio]"],
        label_pos=(st_ship.cx + 12, 265),
        label_anchor="middle",
    )

    # Listo para Retiro -> Entregado
    d.transition_arrow(
        [(st_pick.cx, st_pick.bottom), (st_pick.cx, st_done.cy), (st_done.left - 2, st_done.cy)],
        label_lines=["Cliente retira", "en local"],
        label_pos=(st_pick.cx - 12, (st_pick.bottom + st_done.cy) / 2.0),
        label_anchor="end",
    )

    # Enviado -> Entregado
    d.transition_arrow(
        [(st_ship.cx, st_ship.bottom), (st_ship.cx, st_done.cy), (st_done.right + 2, st_done.cy)],
        label_lines=["Paquete entregado", "en domicilio"],
        label_pos=(st_ship.cx + 12, (st_ship.bottom + st_done.cy) / 2.0),
        label_anchor="start",
    )

    # Nota UML de sincronización manual
    d.uml_note(
        18,
        595,
        [
            "Nota de sincronización (RN-12):",
            "• El backend acepta libremente los 4 valores válidos de estado_envio mientras Orden.estado ∈ {pagado, enviado}.",
            "• Orden.estado y Orden.estado_envio se sincronizan manualmente: marcar estado_envio como Enviado o Entregado no cambia automáticamente Orden.estado.",
        ],
        min_width=1360,
    )

    out_path = OUT_DIR / "04b-estado-logistico.svg"
    d.save(str(out_path))
    return out_path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    generadores = [
        generar_01_modelo_dominio,
        generar_02_casos_de_uso,
        generar_04a_estado_comercial,
        generar_04b_estado_logistico,
    ]
    for fn in generadores:
        out_path = fn()
        size_kb = out_path.stat().st_size / 1024.0
        print(f"Generado: {out_path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
