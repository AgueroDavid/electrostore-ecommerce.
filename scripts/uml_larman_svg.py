#!/usr/bin/env python3
"""
Motor SVG de notación UML 2.0 estricta según Craig Larman
(*Applying UML and Patterns*) en Python 3 puro (solo biblioteca estándar).

Características:
- Cero dependencias externas, cero <foreignObject>, texto <text> SVG puro.
- Fondo blanco #FFFFFF, tipografía 'DejaVu Sans, Arial, sans-serif'.
- Cálculo automático de dimensiones según largo de texto y viewBox dinámico
  con margen de seguridad (>= 32 px).
- Primitivas completas para:
  * Modelo de Dominio Conceptual (2 compartimentos, sin métodos, sin flechas
    de navegabilidad, rombos rellenos de composición, triángulos de dirección
    de lectura ▶/◀/▲/▼).
  * Casos de Uso (stick-figure humano, caja «actor» no humano, límite del
    sistema, óvalos, líneas sólidas sin flecha, «include»/«extend» punteadas).
  * Máquinas de Estado (●, ◉, estados redondeados, estados compuestos,
    transiciones con evento [guarda] / acción).
  * Secuencia DSS/DSD (cabecera subrayada, línea de vida punteada, barra de
    activación, flechas síncronas/retorno/asíncronas, marcos alt/opt/loop).
  * Arquitectura y Despliegue (paquete con pestaña, nodo 3D, notas UML).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence
from xml.sax.saxutils import escape

FONT_FAMILY = "DejaVu Sans, Arial, sans-serif"

COLOR_BG = "#FFFFFF"
COLOR_STROKE = "#1E293B"
COLOR_STROKE_MUTED = "#475569"
COLOR_TEXT = "#0F172A"
COLOR_TEXT_SUB = "#334155"
COLOR_TEXT_ACCENT = "#1D4ED8"
COLOR_HEADER_FILL = "#EFF6FF"
COLOR_SURFACE = "#F8FAFC"
COLOR_NOTE_FILL = "#FEFCE8"
COLOR_NOTE_STROKE = "#CA8A04"


def estimate_text_width(text: str, font_size: float = 12.0, bold: bool = False) -> float:
    """Estima conservadoramente el ancho en píxeles de un texto en DejaVu Sans."""
    if not text:
        return 0.0
    wide_chars = sum(1 for ch in text if ch in "MWmw@#%&QGOD")
    narrow_chars = sum(1 for ch in text if ch in "ijlI1.,:;'|!()[] /")
    normal_chars = len(text) - wide_chars - narrow_chars
    factor = 0.65 if bold else 0.60
    width = (normal_chars * factor + wide_chars * (factor * 1.32) + narrow_chars * (factor * 0.48)) * font_size
    return width


@dataclass
class Box:
    """Caja delimitadora con utilidades de anclaje geométrico."""

    x: float
    y: float
    w: float
    h: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    def anchor(self, side: str, frac: float = 0.5) -> tuple[float, float]:
        """Devuelve un punto sobre un borde ('top', 'bottom', 'left', 'right')."""
        if side == "top":
            return (self.x + self.w * frac, self.y)
        if side == "bottom":
            return (self.x + self.w * frac, self.y + self.h)
        if side == "left":
            return (self.x, self.y + self.h * frac)
        if side == "right":
            return (self.x + self.w, self.y + self.h * frac)
        raise ValueError(f"Lado inválido: {side}")


@dataclass
class OvalBox(Box):
    """Óvalo UML con cálculo exacto de punto perimetral."""

    @property
    def rx(self) -> float:
        return self.w / 2.0

    @property
    def ry(self) -> float:
        return self.h / 2.0

    def perimeter_point(self, target_x: float, target_y: float) -> tuple[float, float]:
        """Intersección del rayo desde el centro hacia (target_x, target_y) con la elipse."""
        dx = target_x - self.cx
        dy = target_y - self.cy
        if dx == 0 and dy == 0:
            return (self.right, self.cy)
        angle = math.atan2(dy, dx)
        return (self.cx + self.rx * math.cos(angle), self.cy + self.ry * math.sin(angle))


class LarmanDiagram:
    """Lienzo SVG con seguimiento automático de límites y capas (fondo/aristas/nodos/etiquetas)."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        margin: float = 40.0,
    ) -> None:
        self.title = title
        self.subtitle = subtitle
        self.margin = max(margin, 32.0)

        self._layer_back: list[str] = []
        self._layer_edges: list[str] = []
        self._layer_nodes: list[str] = []
        self._layer_seq_frames: list[str] = []
        self._layer_seq_tabs_guards: list[str] = []
        self._layer_seq_messages: list[str] = []
        self._layer_labels: list[str] = []
        self._layer_notes: list[str] = []

        self.seq_msg_font_size: float = 11.5
        self.seq_guard_font_size: float = 11.0

        self._min_x = float("inf")
        self._min_y = float("inf")
        self._max_x = float("-inf")
        self._max_y = float("-inf")

    def _track_point(self, x: float, y: float) -> None:
        if x < self._min_x:
            self._min_x = x
        if y < self._min_y:
            self._min_y = y
        if x > self._max_x:
            self._max_x = x
        if y > self._max_y:
            self._max_y = y

    def _track_rect(self, x: float, y: float, w: float, h: float) -> None:
        self._track_point(x, y)
        self._track_point(x + w, y + h)

    def _track_text(self, x: float, y: float, text: str, font_size: float, anchor: str = "start", bold: bool = False) -> None:
        tw = estimate_text_width(text, font_size, bold=bold)
        if anchor == "middle":
            x0, x1 = x - tw / 2.0, x + tw / 2.0
        elif anchor == "end":
            x0, x1 = x - tw, x
        else:
            x0, x1 = x, x + tw
        self._track_point(x0, y - font_size)
        self._track_point(x1, y + font_size * 0.35)

    def add_header(self, x: float = 0.0, y: float = 0.0) -> float:
        """Agrega título y subtítulo en la parte superior y retorna Y inferior disponible."""
        t_y = y + 22
        self._layer_labels.append(
            f'<text x="{x:.1f}" y="{t_y:.1f}" class="diag-title">{escape(self.title)}</text>'
        )
        self._track_text(x, t_y, self.title, 19.0, anchor="start", bold=True)
        bottom = t_y + 10
        if self.subtitle:
            s_y = t_y + 22
            self._layer_labels.append(
                f'<text x="{x:.1f}" y="{s_y:.1f}" class="diag-subtitle">{escape(self.subtitle)}</text>'
            )
            self._track_text(x, s_y, self.subtitle, 12.0, anchor="start", bold=False)
            bottom = s_y + 16
        return bottom

    # ------------------------------------------------------------------
    # Primitivas de texto auxiliar y notas UML
    # ------------------------------------------------------------------
    def text_label(
        self,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 12.0,
        bold: bool = False,
        italic: bool = False,
        anchor: str = "start",
        fill: str = COLOR_TEXT,
        layer: str = "labels",
    ) -> None:
        weight = "700" if bold else "400"
        style = "italic" if italic else "normal"
        el = (
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="{size:.1f}" font-weight="{weight}" font-style="{style}" '
            f'text-anchor="{anchor}" fill="{fill}">{escape(text)}</text>'
        )
        self._track_text(x, y, text, size, anchor=anchor, bold=bold)
        self._append_layer(layer, el)

    def _append_layer(self, layer: str, svg_fragment: str) -> None:
        if layer == "back":
            self._layer_back.append(svg_fragment)
        elif layer == "edges":
            self._layer_edges.append(svg_fragment)
        elif layer == "nodes":
            self._layer_nodes.append(svg_fragment)
        else:
            self._layer_labels.append(svg_fragment)

    def uml_note(
        self,
        x: float,
        y: float,
        lines: Sequence[str],
        *,
        min_width: float = 180.0,
        font_size: float = 11.5,
        fold: float = 14.0,
        attach_to: tuple[float, float] | None = None,
    ) -> Box:
        """Nota UML clásica con esquina superior derecha doblada."""
        pad_x = 12.0
        pad_y = 10.0
        line_h = font_size * 1.42
        max_tw = max((estimate_text_width(line, font_size) for line in lines), default=0.0)
        w = max(min_width, max_tw + pad_x * 2 + fold * 0.6)
        h = pad_y * 2 + max(1, len(lines)) * line_h

        pts = f"{x:.1f},{y:.1f} {x + w - fold:.1f},{y:.1f} {x + w:.1f},{y + fold:.1f} {x + w:.1f},{y + h:.1f} {x:.1f},{y + h:.1f}"
        fold_pts = f"{x + w - fold:.1f},{y:.1f} {x + w - fold:.1f},{y + fold:.1f} {x + w:.1f},{y + fold:.1f}"

        parts = [
            f'<g class="uml-note">',
            f'  <polygon points="{pts}" fill="{COLOR_NOTE_FILL}" stroke="{COLOR_NOTE_STROKE}" stroke-width="1.3" stroke-linejoin="round"/>',
            f'  <polyline points="{fold_pts}" fill="#FEF08A" stroke="{COLOR_NOTE_STROKE}" stroke-width="1.3" stroke-linejoin="round"/>',
        ]
        for idx, line in enumerate(lines):
            ly = y + pad_y + font_size * 0.95 + idx * line_h
            parts.append(
                f'  <text x="{x + pad_x:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="{font_size:.1f}" fill="#713F12">{escape(line)}</text>'
            )
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)

        box = Box(x, y, w, h)
        if attach_to is not None:
            ax, ay = attach_to
            # Conecta desde el borde más cercano de la nota
            sx = box.left if ax < box.left else (box.right if ax > box.right else box.cx)
            sy = box.top if ay < box.top else (box.bottom if ay > box.bottom else box.cy)
            self._layer_edges.append(
                f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ax:.1f}" y2="{ay:.1f}" '
                f'stroke="{COLOR_NOTE_STROKE}" stroke-width="1.2" stroke-dasharray="5,4"/>'
            )
            self._track_point(ax, ay)
        return box

    # ------------------------------------------------------------------
    # 1. Primitivas de Modelo de Dominio Conceptual (Craig Larman)
    # ------------------------------------------------------------------
    def conceptual_class(
        self,
        x: float,
        y: float,
        name: str,
        attributes: Sequence[str],
        *,
        min_width: float = 175.0,
        header_fill: str = COLOR_HEADER_FILL,
    ) -> Box:
        """
        Clase conceptual estricta de Larman: EXACTAMENTE 2 compartimentos
        (Nombre en negrita arriba, atributos abajo; SIN compartimento de métodos).
        """
        pad_x = 14.0
        header_h = 34.0
        attr_font = 12.0
        name_font = 13.5
        line_h = 19.0
        pad_bottom = 11.0
        pad_top = 8.0

        name_w = estimate_text_width(name, name_font, bold=True)
        max_attr_w = max((estimate_text_width(a, attr_font) for a in attributes), default=0.0)
        w = max(min_width, name_w + pad_x * 2 + 8, max_attr_w + pad_x * 2 + 6)
        attr_h = pad_top + max(1, len(attributes)) * line_h + pad_bottom
        h = header_h + attr_h

        parts = [
            f'<g class="conceptual-class">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#FFFFFF" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{header_h:.1f}" fill="{header_fill}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            f'  <text x="{x + w / 2.0:.1f}" y="{y + 22.0:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="{name_font:.1f}" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(name)}</text>',
        ]
        for idx, attr in enumerate(attributes):
            ay = y + header_h + pad_top + 13.0 + idx * line_h
            parts.append(
                f'  <text x="{x + pad_x:.1f}" y="{ay:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="{attr_font:.1f}" fill="{COLOR_TEXT_SUB}">{escape(attr)}</text>'
            )
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def _filled_diamond_svg(self, tip: tuple[float, float], towards: tuple[float, float], length: float = 16.0, half_w: float = 6.0) -> str:
        """Dibuja un rombo relleno de composición UML anclado en `tip` apuntando hacia `towards`."""
        x0, y0 = tip
        dx = towards[0] - x0
        dy = towards[1] - y0
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        px, py = -uy, ux

        mid_x, mid_y = x0 + ux * (length / 2.0), y0 + uy * (length / 2.0)
        far_x, far_y = x0 + ux * length, y0 + uy * length
        p1 = (x0, y0)
        p2 = (mid_x + px * half_w, mid_y + py * half_w)
        p3 = (far_x, far_y)
        p4 = (mid_x - px * half_w, mid_y - py * half_w)
        pts = " ".join(f"{px_:.1f},{py_:.1f}" for px_, py_ in (p1, p2, p3, p4))
        for px_, py_ in (p1, p2, p3, p4):
            self._track_point(px_, py_)
        return f'<polygon points="{pts}" fill="{COLOR_STROKE}" stroke="{COLOR_STROKE}" stroke-width="1.2"/>'

    def _reading_triangle_svg(self, cx: float, cy: float, direction: str, size: float = 4.6) -> str:
        """Triángulo sólido de dirección de lectura de Larman ('right','left','up','down')."""
        if direction == "right":
            pts = [(cx - size, cy - size), (cx + size, cy), (cx - size, cy + size)]
        elif direction == "left":
            pts = [(cx + size, cy - size), (cx - size, cy), (cx + size, cy + size)]
        elif direction == "down":
            pts = [(cx - size, cy - size), (cx + size, cy - size), (cx, cy + size)]
        elif direction == "up":
            pts = [(cx - size, cy + size), (cx + size, cy + size), (cx, cy - size)]
        else:
            raise ValueError(f"Dirección de lectura inválida: {direction}")
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        for px_, py_ in pts:
            self._track_point(px_, py_)
        return f'<polygon points="{pts_str}" fill="{COLOR_TEXT}"/>'

    def association(
        self,
        points: Sequence[tuple[float, float]],
        *,
        mult_start: str | None = None,
        mult_end: str | None = None,
        mult_start_offset: tuple[float, float] = (0.0, 0.0),
        mult_end_offset: tuple[float, float] = (0.0, 0.0),
        label: str | None = None,
        reading_dir: str | None = None,
        label_pos: tuple[float, float] | None = None,
        composition_start: bool = False,
        composition_end: bool = False,
    ) -> None:
        """
        Asociación conceptual Larman: línea recta u ortogonal SIN flecha de
        navegabilidad, rombo relleno opcional de composición, multiplicidades
        y verbo acompañado de triángulo sólido de dirección de lectura.
        """
        assert len(points) >= 2
        pts_list = list(points)
        for px, py in pts_list:
            self._track_point(px, py)

        # Ajusta inicio/fin de línea para no atravesar el rombo relleno
        draw_pts = list(pts_list)
        diamond_len = 16.0
        if composition_start:
            dx = draw_pts[1][0] - draw_pts[0][0]
            dy = draw_pts[1][1] - draw_pts[0][1]
            d = math.hypot(dx, dy) or 1.0
            self._layer_edges.append(self._filled_diamond_svg(draw_pts[0], draw_pts[1], length=diamond_len))
            draw_pts[0] = (draw_pts[0][0] + dx / d * diamond_len, draw_pts[0][1] + dy / d * diamond_len)
        if composition_end:
            dx = draw_pts[-2][0] - draw_pts[-1][0]
            dy = draw_pts[-2][1] - draw_pts[-1][1]
            d = math.hypot(dx, dy) or 1.0
            self._layer_edges.append(self._filled_diamond_svg(draw_pts[-1], draw_pts[-2], length=diamond_len))
            draw_pts[-1] = (draw_pts[-1][0] + dx / d * diamond_len, draw_pts[-1][1] + dy / d * diamond_len)

        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in draw_pts)
        self._layer_edges.append(
            f'<polyline points="{pts_str}" fill="none" stroke="{COLOR_STROKE}" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
        )

        # Multiplicidades
        if mult_start:
            mx = pts_list[0][0] + mult_start_offset[0]
            my = pts_list[0][1] + mult_start_offset[1]
            self._draw_pill_text(mx, my, mult_start, font_size=11.5, bold=True, anchor="middle", fill=COLOR_TEXT)
        if mult_end:
            mx = pts_list[-1][0] + mult_end_offset[0]
            my = pts_list[-1][1] + mult_end_offset[1]
            self._draw_pill_text(mx, my, mult_end, font_size=11.5, bold=True, anchor="middle", fill=COLOR_TEXT)

        # Verbo + triángulo sólido de dirección de lectura
        if label:
            if label_pos is None:
                # Punto medio del segmento más largo
                best_seg = max(
                    range(len(pts_list) - 1),
                    key=lambda i: math.hypot(pts_list[i + 1][0] - pts_list[i][0], pts_list[i + 1][1] - pts_list[i][1]),
                )
                lx = (pts_list[best_seg][0] + pts_list[best_seg + 1][0]) / 2.0
                ly = (pts_list[best_seg][1] + pts_list[best_seg + 1][1]) / 2.0 - 8.0
            else:
                lx, ly = label_pos

            font_size = 12.0
            tw = estimate_text_width(label, font_size)
            tri_gap = 12.0 if reading_dir else 0.0
            total_w = tw + tri_gap + 10.0
            pill_h = 18.0

            self._layer_labels.append(
                f'<rect x="{lx - total_w / 2.0:.1f}" y="{ly - 13.0:.1f}" width="{total_w:.1f}" height="{pill_h:.1f}" '
                f'rx="3" fill="#FFFFFF" fill-opacity="0.95"/>'
            )
            self._track_rect(lx - total_w / 2.0, ly - 13.0, total_w, pill_h)

            if reading_dir == "left":
                tri_x = lx - total_w / 2.0 + 7.0
                txt_x = tri_x + 9.0
                self._layer_labels.append(self._reading_triangle_svg(tri_x, ly - 4.0, "left"))
                self._layer_labels.append(
                    f'<text x="{txt_x:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="{font_size:.1f}" font-style="italic" fill="{COLOR_TEXT_ACCENT}">{escape(label)}</text>'
                )
            elif reading_dir in ("right", "up", "down"):
                txt_x = lx - tri_gap / 2.0
                tri_x = txt_x + tw / 2.0 + 8.0
                self._layer_labels.append(
                    f'<text x="{txt_x:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="{font_size:.1f}" font-style="italic" text-anchor="middle" fill="{COLOR_TEXT_ACCENT}">{escape(label)}</text>'
                )
                self._layer_labels.append(self._reading_triangle_svg(tri_x, ly - 4.0, reading_dir))
            else:
                self._layer_labels.append(
                    f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="{font_size:.1f}" font-style="italic" text-anchor="middle" fill="{COLOR_TEXT_ACCENT}">{escape(label)}</text>'
                )

    def _draw_pill_text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font_size: float = 11.5,
        bold: bool = False,
        italic: bool = False,
        anchor: str = "middle",
        fill: str = COLOR_TEXT,
        halo: bool = False,
        pad_x: float = 5.0,
        pad_y: float = 2.0,
        target_layer: list[str] | None = None,
    ) -> None:
        layer = target_layer if target_layer is not None else self._layer_labels
        tw = estimate_text_width(text, font_size, bold=bold)
        h = font_size + pad_y * 2.0
        if anchor == "middle":
            rx = x - tw / 2.0 - pad_x
        elif anchor == "end":
            rx = x - tw - pad_x
        else:
            rx = x - pad_x
        ry = y - font_size - pad_y + 2.0
        layer.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{tw + pad_x * 2:.1f}" height="{h:.1f}" rx="3" fill="#FFFFFF"/>'
        )
        weight = "700" if bold else "400"
        style = "italic" if italic else "normal"
        halo_attrs = (
            ' paint-order="stroke" stroke="#FFFFFF" stroke-width="5" stroke-linejoin="round"'
            if halo
            else ""
        )
        el = (
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="{font_size:.1f}" font-weight="{weight}" font-style="{style}" '
            f'text-anchor="{anchor}" fill="{fill}"{halo_attrs}>{escape(text)}</text>'
        )
        self._track_text(x, y, text, font_size, anchor=anchor, bold=bold)
        layer.append(el)

    # ------------------------------------------------------------------
    # 2. Primitivas de Casos de Uso (UML 2.0 / Craig Larman)
    # ------------------------------------------------------------------
    def stick_figure(self, cx: float, top_y: float, label_lines: Sequence[str] | str) -> Box:
        """Actor humano UML (stick-figure) con etiqueta centrada debajo."""
        lines = [label_lines] if isinstance(label_lines, str) else list(label_lines)
        head_r = 11.0
        head_cy = top_y + head_r
        neck_y = head_cy + head_r
        arm_y = neck_y + 11.0
        hip_y = neck_y + 29.0
        foot_y = hip_y + 22.0

        parts = [
            f'<g class="uml-actor-human">',
            f'  <circle cx="{cx:.1f}" cy="{head_cy:.1f}" r="{head_r:.1f}" fill="#FFFFFF" stroke="{COLOR_STROKE}" stroke-width="2"/>',
            f'  <line x1="{cx:.1f}" y1="{neck_y:.1f}" x2="{cx:.1f}" y2="{hip_y:.1f}" stroke="{COLOR_STROKE}" stroke-width="2" stroke-linecap="round"/>',
            f'  <line x1="{cx - 18:.1f}" y1="{arm_y:.1f}" x2="{cx + 18:.1f}" y2="{arm_y:.1f}" stroke="{COLOR_STROKE}" stroke-width="2" stroke-linecap="round"/>',
            f'  <line x1="{cx:.1f}" y1="{hip_y:.1f}" x2="{cx - 14:.1f}" y2="{foot_y:.1f}" stroke="{COLOR_STROKE}" stroke-width="2" stroke-linecap="round"/>',
            f'  <line x1="{cx:.1f}" y1="{hip_y:.1f}" x2="{cx + 14:.1f}" y2="{foot_y:.1f}" stroke="{COLOR_STROKE}" stroke-width="2" stroke-linecap="round"/>',
        ]
        max_w = 40.0
        text_bottom = foot_y
        for idx, line in enumerate(lines):
            ly = foot_y + 19.0 + idx * 16.0
            parts.append(
                f'  <text x="{cx:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="13.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(line)}</text>'
            )
            max_w = max(max_w, estimate_text_width(line, 13.0, bold=True) + 8.0)
            text_bottom = ly + 4.0
        parts.append("</g>")
        self._layer_nodes.append("\n".join(parts))

        box = Box(cx - max_w / 2.0, top_y, max_w, text_bottom - top_y)
        self._track_rect(box.x, box.y, box.w, box.h)
        return Box(cx - 22.0, top_y, 44.0, foot_y - top_y)

    def actor_box(
        self,
        x: float,
        y: float,
        name_lines: Sequence[str] | str,
        *,
        stereotype: str = "«actor»",
        min_width: float = 160.0,
        fill: str = COLOR_SURFACE,
    ) -> Box:
        """Caja rectangular «actor» para actores no humanos / sistemas externos (Larman)."""
        lines = [name_lines] if isinstance(name_lines, str) else list(name_lines)
        pad_x = 16.0
        pad_y = 12.0
        stereo_w = estimate_text_width(stereotype, 11.5)
        max_name_w = max((estimate_text_width(l, 13.0, bold=True) for l in lines), default=0.0)
        w = max(min_width, stereo_w + pad_x * 2, max_name_w + pad_x * 2)
        extra_bottom = 8.0 if len(lines) >= 2 else 0.0
        h = pad_y * 2 + 16.0 + len(lines) * 17.0 + extra_bottom

        parts = [
            f'<g class="uml-actor-box">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            f'  <text x="{x + w / 2.0:.1f}" y="{y + pad_y + 11.0:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="11.5" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(stereotype)}</text>',
        ]
        for idx, line in enumerate(lines):
            ly = y + pad_y + 30.0 + idx * 17.0
            parts.append(
                f'  <text x="{x + w / 2.0:.1f}" y="{ly:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="13.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(line)}</text>'
            )
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def system_boundary(self, x: float, y: float, w: float, h: float, title: str) -> Box:
        """Rectángulo límite del sistema UML."""
        parts = [
            f'<g class="uml-system-boundary">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{COLOR_SURFACE}" stroke="{COLOR_STROKE}" stroke-width="2"/>',
            f'  <text x="{x + w / 2.0:.1f}" y="{y + 26.0:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="15.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(title)}</text>',
            f'</g>',
        ]
        self._layer_back.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def use_case_oval(
        self,
        cx: float,
        cy: float,
        lines: Sequence[str] | str,
        *,
        min_rx: float = 160.0,
        fill: str = COLOR_HEADER_FILL,
        stroke: str = COLOR_STROKE,
    ) -> OvalBox:
        """Óvalo de caso de uso UML con ajuste automático de radios al texto."""
        text_lines = [lines] if isinstance(lines, str) else list(lines)
        font_size = 12.2
        line_h = 16.5
        max_tw = max((estimate_text_width(l, font_size, bold=True) for l in text_lines), default=0.0)
        # Elipse requiere mayor margen horizontal para que las esquinas de texto no toquen el borde
        rx = max(min_rx, max_tw / 2.0 + 34.0)
        ry = max(27.0, (len(text_lines) * line_h) / 2.0 + 16.0)

        parts = [
            f'<g class="uml-use-case">',
            f'  <ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>',
        ]
        start_y = cy - ((len(text_lines) - 1) * line_h) / 2.0 + 4.2
        for idx, line in enumerate(text_lines):
            parts.append(
                f'  <text x="{cx:.1f}" y="{start_y + idx * line_h:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="{font_size:.1f}" font-weight="600" text-anchor="middle" fill="{COLOR_TEXT}">{escape(line)}</text>'
            )
        parts.append("</g>")
        self._layer_nodes.append("\n".join(parts))
        box = OvalBox(cx - rx, cy - ry, rx * 2.0, ry * 2.0)
        self._track_rect(box.x, box.y, box.w, box.h)
        return box

    def use_case_link(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
        """Asociación actor ↔ caso de uso: línea sólida SIN puntas de flecha (Larman)."""
        self._layer_edges.append(
            f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
            f'stroke="{COLOR_STROKE}" stroke-width="1.45"/>'
        )
        self._track_point(*p1)
        self._track_point(*p2)

    def use_case_dependency(
        self,
        points: Sequence[tuple[float, float]],
        *,
        stereotype: str = "«extend»",
        label_pos: tuple[float, float] | None = None,
    ) -> None:
        """Dependencia «include» / «extend»: línea punteada con punta de flecha abierta."""
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        for px, py in points:
            self._track_point(px, py)
        self._layer_edges.append(
            f'<polyline points="{pts_str}" fill="none" stroke="{COLOR_TEXT_ACCENT}" '
            f'stroke-width="1.5" stroke-dasharray="6,4" marker-end="url(#uml-open-arrow-blue)"/>'
        )
        if label_pos is None:
            mid = len(points) // 2
            lx = (points[mid - 1][0] + points[mid][0]) / 2.0
            ly = (points[mid - 1][1] + points[mid][1]) / 2.0
        else:
            lx, ly = label_pos
        self._draw_pill_text(lx, ly, stereotype, font_size=11.5, italic=True, anchor="middle", fill=COLOR_TEXT_ACCENT)

    # ------------------------------------------------------------------
    # 3. Primitivas de Máquinas de Estado (UML 2.0)
    # ------------------------------------------------------------------
    def initial_state(self, cx: float, cy: float, r: float = 10.0) -> Box:
        """Pseudostate inicial UML (●)."""
        self._layer_nodes.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{COLOR_STROKE}"/>'
        )
        self._track_rect(cx - r, cy - r, r * 2, r * 2)
        return Box(cx - r, cy - r, r * 2, r * 2)

    def final_state(self, cx: float, cy: float, r: float = 13.0) -> Box:
        """Estado final UML (◉ círculo doble)."""
        inner_r = r * 0.62
        self._layer_nodes.append(
            f'<g class="uml-final-state">'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#FFFFFF" stroke="{COLOR_STROKE}" stroke-width="2"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{inner_r:.1f}" fill="{COLOR_STROKE}"/>'
            f'</g>'
        )
        self._track_rect(cx - r, cy - r, r * 2, r * 2)
        return Box(cx - r, cy - r, r * 2, r * 2)

    def state_box(
        self,
        x: float,
        y: float,
        title: str,
        *,
        subtitle: str | None = None,
        min_width: float = 156.0,
        min_height: float = 58.0,
        fill: str = COLOR_SURFACE,
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Estado UML con esquinas redondeadas."""
        pad_x = 18.0
        tw = estimate_text_width(title, 14.0, bold=True)
        sub_w = estimate_text_width(subtitle, 11.0) if subtitle else 0.0
        w = max(min_width, tw + pad_x * 2, sub_w + pad_x * 2)
        h = max(min_height, 64.0 if subtitle else 56.0)

        parts = [
            f'<g class="uml-state">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="14" ry="14" fill="{fill}" stroke="{stroke}" stroke-width="1.7"/>',
        ]
        if subtitle:
            parts.append(
                f'  <text x="{x + w / 2.0:.1f}" y="{y + h / 2.0 - 4.0:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="14.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(title)}</text>'
            )
            parts.append(
                f'  <text x="{x + w / 2.0:.1f}" y="{y + h / 2.0 + 15.0:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="11.0" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(subtitle)}</text>'
            )
        else:
            parts.append(
                f'  <text x="{x + w / 2.0:.1f}" y="{y + h / 2.0 + 5.0:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="14.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(title)}</text>'
            )
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def composite_state(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        *,
        header_fill: str = COLOR_HEADER_FILL,
        body_fill: str = COLOR_SURFACE,
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Estado compuesto UML con compartimento de título y región interna."""
        header_h = 36.0
        parts = [
            f'<g class="uml-composite-state">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="14" ry="14" fill="{body_fill}" stroke="{stroke}" stroke-width="2"/>',
            f'  <path d="M{x + 14:.1f},{y:.1f} H{x + w - 14:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + 14:.1f} '
            f'V{y + header_h:.1f} H{x:.1f} V{y + 14:.1f} Q{x:.1f},{y:.1f} {x + 14:.1f},{y:.1f} Z" '
            f'fill="{header_fill}" stroke="{stroke}" stroke-width="2"/>',
            f'  <text x="{x + w / 2.0:.1f}" y="{y + 23.0:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="13.5" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(title)}</text>',
            f'</g>',
        ]
        self._layer_back.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def transition_arrow(
        self,
        points: Sequence[tuple[float, float]],
        *,
        label_lines: Sequence[str] | None = None,
        label_pos: tuple[float, float] | None = None,
        label_anchor: str = "middle",
        curved_d: str | None = None,
    ) -> None:
        """Transición UML con punta abierta (>) y etiqueta evento [guarda] / acción."""
        if curved_d is not None:
            self._layer_edges.append(
                f'<path d="{curved_d}" fill="none" stroke="{COLOR_STROKE}" '
                f'stroke-width="1.6" stroke-linecap="round" marker-end="url(#uml-open-arrow)"/>'
            )
            for px, py in points:
                self._track_point(px, py)
        else:
            pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            for px, py in points:
                self._track_point(px, py)
            self._layer_edges.append(
                f'<polyline points="{pts_str}" fill="none" stroke="{COLOR_STROKE}" '
                f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" '
                f'marker-end="url(#uml-open-arrow)"/>'
            )

        if label_lines:
            font_size = 11.5
            line_h = 15.8
            if label_pos is None:
                mid = len(points) // 2
                lx = (points[mid - 1][0] + points[mid][0]) / 2.0
                ly = (points[mid - 1][1] + points[mid][1]) / 2.0 - 10.0
            else:
                lx, ly = label_pos

            max_tw = max(estimate_text_width(line, font_size) for line in label_lines)
            pad_x = 6.0
            pad_y = 4.0
            box_w = max_tw + pad_x * 2
            box_h = len(label_lines) * line_h + pad_y * 2

            if label_anchor == "middle":
                bx = lx - box_w / 2.0
            elif label_anchor == "end":
                bx = lx - box_w
            else:
                bx = lx
            by = ly - font_size - pad_y + 2.0

            self._layer_labels.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" '
                f'rx="4" fill="#FFFFFF" fill-opacity="0.96"/>'
            )
            self._track_rect(bx, by, box_w, box_h)

            for idx, line in enumerate(label_lines):
                ty = by + pad_y + font_size + idx * line_h
                tx = lx if label_anchor != "start" else (bx + pad_x)
                if label_anchor == "end":
                    tx = bx + box_w - pad_x
                self._layer_labels.append(self._format_transition_line(tx, ty, line, font_size, label_anchor))

    def _format_transition_line(self, x: float, y: float, line: str, font_size: float, anchor: str) -> str:
        """Resalta sutilmente [guarda] y / acción dentro de la etiqueta UML."""
        # Divide en evento, [guarda] y / acción manteniendo texto puro <text>/<tspan>
        parts_svg: list[str] = []
        rest = line
        action = ""
        if " / " in rest:
            rest, action = rest.split(" / ", 1)
            action = " / " + action
        elif rest.startswith("/ "):
            action = rest
            rest = ""

        if "[" in rest and "]" in rest:
            pre, after_open = rest.split("[", 1)
            guard, post = after_open.split("]", 1)
            if pre:
                parts_svg.append(escape(pre))
            parts_svg.append(f'<tspan fill="#9A3412" font-weight="600">[{escape(guard)}]</tspan>')
            if post:
                parts_svg.append(escape(post))
        elif rest:
            parts_svg.append(escape(rest))

        if action:
            parts_svg.append(f'<tspan fill="{COLOR_TEXT_ACCENT}" font-weight="600">{escape(action)}</tspan>')

        return (
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="{font_size:.1f}" text-anchor="{anchor}" fill="{COLOR_TEXT}">'
            f'{"".join(parts_svg)}</text>'
        )

    # ------------------------------------------------------------------
    # 4. Primitivas de Secuencia (DSS / DSD — UML 2.0 Craig Larman)
    # ------------------------------------------------------------------
    def seq_lifeline(
        self,
        cx: float,
        top_y: float,
        bottom_y: float,
        label_lines: Sequence[str] | str,
        *,
        underlined: bool = True,
        is_actor: bool = False,
        stereotype: str | None = None,
        min_width: float = 140.0,
        header_fill: str = COLOR_HEADER_FILL,
    ) -> Box:
        """Línea de vida UML con cabecera subrayada (o stick-figure) y línea vertical punteada."""
        lines = [label_lines] if isinstance(label_lines, str) else list(label_lines)
        if is_actor:
            actor_b = self.stick_figure(cx, top_y, lines)
            line_start_y = actor_b.bottom + 24.0 + (len(lines) - 1) * 16.0
            header_box = Box(cx - 24, top_y, 48, line_start_y - top_y)
        else:
            pad_x = 14.0
            pad_y = 10.0
            max_tw = max((estimate_text_width(l, 12.5, bold=True) for l in lines), default=0.0)
            if stereotype:
                max_tw = max(max_tw, estimate_text_width(stereotype, 11.0))
            w = max(min_width, max_tw + pad_x * 2)
            extra_bottom = 8.0 if (stereotype and len(lines) >= 2) else 0.0
            h = pad_y * 2 + len(lines) * 17.0 + (16.0 if stereotype else 0.0) + extra_bottom
            x = cx - w / 2.0
            parts = [
                f'<g class="uml-lifeline-head">',
                f'  <rect x="{x:.1f}" y="{top_y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{header_fill}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            ]
            y_cursor = top_y + pad_y + 12.0
            if stereotype:
                parts.append(
                    f'  <text x="{cx:.1f}" y="{y_cursor:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="11.0" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(stereotype)}</text>'
                )
                y_cursor += 16.0
            deco = ' text-decoration="underline"' if underlined else ""
            for line in lines:
                parts.append(
                    f'  <text x="{cx:.1f}" y="{y_cursor:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="12.5" font-weight="700" text-anchor="middle"{deco} fill="{COLOR_TEXT}">{escape(line)}</text>'
                )
                y_cursor += 17.0
            parts.append("</g>")
            self._layer_nodes.append("\n".join(parts))
            header_box = Box(x, top_y, w, h)
            self._track_rect(x, top_y, w, h)
            line_start_y = top_y + h

        self._layer_back.append(
            f'<line x1="{cx:.1f}" y1="{line_start_y:.1f}" x2="{cx:.1f}" y2="{bottom_y:.1f}" '
            f'stroke="{COLOR_STROKE_MUTED}" stroke-width="1.4" stroke-dasharray="6,5"/>'
        )
        self._track_point(cx, bottom_y)
        return header_box

    def seq_activation(self, cx: float, y1: float, y2: float, width: float = 12.0) -> Box:
        """Barra de activación (execution specification) sobre una línea de vida."""
        x = cx - width / 2.0
        h = max(14.0, y2 - y1)
        self._layer_nodes.append(
            f'<rect x="{x:.1f}" y="{y1:.1f}" width="{width:.1f}" height="{h:.1f}" '
            f'fill="#DBEAFE" stroke="{COLOR_STROKE}" stroke-width="1.3"/>'
        )
        self._track_rect(x, y1, width, h)
        return Box(x, y1, width, h)

    @staticmethod
    def _wrap_seq_label(text: str, max_chars: int = 26) -> list[str]:
        """Divide una etiqueta larga (> max_chars) en 2 líneas balanceadas sin cortar palabras."""
        if len(text) <= max_chars:
            return [text]
        mid = len(text) // 2
        candidates: list[int] = []
        # 1. Preferir cortes después de ', ', '(' o espacio
        for idx, ch in enumerate(text):
            if idx < 6 or idx > len(text) - 5:
                continue
            if ch == "," and idx + 1 < len(text) and text[idx + 1] == " ":
                candidates.append(idx + 2)
            elif ch == " ":
                candidates.append(idx + 1)
            elif ch == "(":
                candidates.append(idx)
        # 2. Respaldo: frontera CamelCase
        if not candidates:
            for idx in range(6, len(text) - 4):
                if text[idx].isupper() and text[idx - 1].islower():
                    candidates.append(idx)
        if not candidates:
            return [text]
        split_at = min(candidates, key=lambda pos: abs(pos - mid))
        left = text[:split_at].rstrip()
        right = text[split_at:].lstrip()
        if not left or not right:
            return [text]
        return [left, right]

    def seq_message(
        self,
        x1: float,
        x2: float,
        y: float,
        label: Sequence[str] | str,
        *,
        kind: str = "sync",
        label_x: float | None = None,
        auto_wrap: bool = False,
        max_chars: int = 26,
        font_size: float | None = None,
    ) -> None:
        """Mensaje UML de secuencia: 'sync' (flecha rellena), 'return' (punteada abierta), 'async' (sólida abierta), 'self'."""
        lines = [label] if isinstance(label, str) else list(label)
        fs = font_size if font_size is not None else self.seq_msg_font_size
        line_h = fs + 3.5

        if kind != "self" and len(lines) == 1:
            span = abs(x2 - x1)
            needs_wrap = auto_wrap and len(lines[0]) > max_chars and (
                estimate_text_width(lines[0], fs) > span - 16.0 or span <= 240.0
            )
            if needs_wrap:
                lines = self._wrap_seq_label(lines[0], max_chars=max_chars)

        if kind == "self":
            loop_w = 50.0
            loop_h = 26.0
            pts = f"{x1:.1f},{y:.1f} {x1 + loop_w:.1f},{y:.1f} {x1 + loop_w:.1f},{y + loop_h:.1f} {x1 + 6:.1f},{y + loop_h:.1f}"
            self._layer_seq_messages.append(
                f'<polyline points="{pts}" fill="none" stroke="{COLOR_STROKE}" stroke-width="1.5" marker-end="url(#uml-filled-arrow)"/>'
            )
            self._track_rect(x1, y, loop_w, loop_h)
            lx = label_x if label_x is not None else (x1 + loop_w + 8.0)
            for idx, line in enumerate(lines):
                self._draw_pill_text(
                    lx,
                    y + 12.0 + idx * line_h,
                    line,
                    font_size=fs,
                    anchor="start",
                    halo=True,
                    target_layer=self._layer_seq_messages,
                )
            return

        if kind == "return":
            dash = ' stroke-dasharray="6,4"'
            marker = "url(#uml-open-arrow)"
        elif kind == "async":
            dash = ""
            marker = "url(#uml-open-arrow)"
        else:
            dash = ""
            marker = "url(#uml-filled-arrow)"

        self._layer_seq_messages.append(
            f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" '
            f'stroke="{COLOR_STROKE}" stroke-width="1.5"{dash} marker-end="{marker}"/>'
        )
        self._track_point(x1, y)
        self._track_point(x2, y)

        lx = label_x if label_x is not None else ((x1 + x2) / 2.0)
        base_y = y - 8.0 - (len(lines) - 1) * line_h
        for idx, line in enumerate(lines):
            self._draw_pill_text(
                lx,
                base_y + idx * line_h,
                line,
                font_size=fs,
                italic=(kind == "return"),
                anchor="middle",
                fill=COLOR_TEXT_SUB if kind == "return" else COLOR_TEXT,
                halo=True,
                target_layer=self._layer_seq_messages,
            )

    def seq_note(self, cx: float, y: float, lines: Sequence[str] | str, *, min_width: float = 220.0) -> Box:
        """Nota UML centrada sobre una coordenada X (sin barra de activación debajo)."""
        text_lines = [lines] if isinstance(lines, str) else list(lines)
        max_tw = max((estimate_text_width(l, 11.0) for l in text_lines), default=0.0)
        w = max(min_width, max_tw + 34.0)
        return self.uml_note(cx - w / 2.0, y, text_lines, min_width=w, font_size=11.0, fold=12.0)

    def seq_note_right(
        self,
        lifeline_cx: float,
        y: float,
        lines: Sequence[str] | str,
        *,
        gap: float = 18.0,
        bar_width: float = 12.0,
        min_width: float = 220.0,
    ) -> Box:
        """Nota UML colocada a la derecha de una barra de activación con separación garantizada (>= 14 px)."""
        text_lines = [lines] if isinstance(lines, str) else list(lines)
        max_tw = max((estimate_text_width(l, 11.0) for l in text_lines), default=0.0)
        w = max(min_width, max_tw + 34.0)
        x = lifeline_cx + bar_width / 2.0 + max(gap, 14.0)
        return self.uml_note(x, y, text_lines, min_width=w, font_size=11.0, fold=12.0)

    def seq_frame(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        operator: str,
        *,
        guard: str | None = None,
        dividers: Sequence[tuple[float, str]] = (),
        guard_x: float | None = None,
        guard_font_size: float | None = None,
    ) -> Box:
        """Marco combinado UML (alt / opt / loop) con z-order estricto:
        bordes/divisores en capa 3 y pestaña pentagonal + guardas con fondo blanco en capa 4."""
        gfs = guard_font_size if guard_font_size is not None else self.seq_guard_font_size
        tab_w = max(56.0, estimate_text_width(operator, 11.5, bold=True) + 26.0)
        tab_h = 22.0
        tab_pts = f"{x:.1f},{y:.1f} {x + tab_w:.1f},{y:.1f} {x + tab_w:.1f},{y + tab_h - 6:.1f} {x + tab_w - 6:.1f},{y + tab_h:.1f} {x:.1f},{y + tab_h:.1f}"

        # Capa 3: bordes y divisores punteados del marco (encima de barras de activación)
        frame_parts = [
            f'<g class="uml-seq-frame">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="none" stroke="{COLOR_STROKE_MUTED}" stroke-width="1.4"/>',
        ]
        for div_y, _div_guard in dividers:
            frame_parts.append(
                f'  <line x1="{x:.1f}" y1="{div_y:.1f}" x2="{x + w:.1f}" y2="{div_y:.1f}" '
                f'stroke="{COLOR_STROKE_MUTED}" stroke-width="1.2" stroke-dasharray="6,4"/>'
            )
        frame_parts.append("</g>")
        self._layer_seq_frames.append("\n".join(frame_parts))
        self._track_rect(x, y, w, h)

        # Capa 4: pestaña pentagonal + guardas con caja blanca (padding 2px 5px) y halo blanco
        tab_parts = [
            f'<g class="uml-seq-tab">',
            f'  <polygon points="{tab_pts}" fill="#E2E8F0" stroke="{COLOR_STROKE_MUTED}" stroke-width="1.4"/>',
            f'  <text x="{x + 10:.1f}" y="{y + 15:.1f}" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="{COLOR_TEXT}">{escape(operator)}</text>',
            f'</g>',
        ]
        self._layer_seq_tabs_guards.append("\n".join(tab_parts))

        if guard:
            gx = guard_x if guard_x is not None else (x + tab_w + 10.0)
            self._draw_pill_text(
                gx,
                y + 15.0,
                f"[{guard}]",
                font_size=gfs,
                bold=True,
                anchor="start",
                fill="#9A3412",
                halo=True,
                pad_x=5.0,
                pad_y=2.0,
                target_layer=self._layer_seq_tabs_guards,
            )
        for div_y, div_guard in dividers:
            if div_guard:
                dgx = guard_x if guard_x is not None else (x + 10.0)
                self._draw_pill_text(
                    dgx,
                    div_y + 16.0,
                    f"[{div_guard}]",
                    font_size=gfs,
                    bold=True,
                    anchor="start",
                    fill="#9A3412",
                    halo=True,
                    pad_x=5.0,
                    pad_y=2.0,
                    target_layer=self._layer_seq_tabs_guards,
                )
        return Box(x, y, w, h)

    # ------------------------------------------------------------------
    # 4b. Primitivas del Modelo de Análisis BCE (Jacobson / UML 2.0)
    # ------------------------------------------------------------------
    def _bce_label_svg(
        self,
        cx: float,
        start_y: float,
        label_lines: Sequence[str] | str,
        *,
        underlined: bool = False,
        font_size: float = 11.5,
        stereotype: str | None = None,
    ) -> tuple[list[str], float, float]:
        """Renderiza la etiqueta centrada debajo de un ícono BCE y devuelve (svgs, max_w, bottom_y)."""
        lines = [label_lines] if isinstance(label_lines, str) else list(label_lines)
        line_h = 16.5
        parts: list[str] = []
        max_w = 0.0
        y_cur = start_y
        if stereotype:
            parts.append(
                f'  <text x="{cx:.1f}" y="{y_cur:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="10.2" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(stereotype)}</text>'
            )
            max_w = max(max_w, estimate_text_width(stereotype, 10.2))
            y_cur += 14.0
        deco = ' text-decoration="underline"' if underlined else ""
        stroke_attrs = (
            ""
            if underlined
            else ' paint-order="stroke" stroke="#FFFFFF" stroke-width="4" stroke-linejoin="round"'
        )
        for line in lines:
            parts.append(
                f'  <text x="{cx:.1f}" y="{y_cur:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="{font_size:.1f}" font-weight="700" text-anchor="middle"{deco} '
                f'fill="{COLOR_TEXT}"{stroke_attrs}>{escape(line)}</text>'
            )
            max_w = max(max_w, estimate_text_width(line, font_size, bold=True))
            y_cur += line_h
        bottom_y = y_cur - line_h + 6.0
        return parts, max_w, bottom_y

    def boundary_icon(
        self,
        cx: float,
        cy: float,
        label_lines: Sequence[str] | str,
        *,
        r: float = 17.0,
        underlined: bool = False,
        stereotype: str | None = None,
        fill: str = "#EFF6FF",
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Ícono estándar BCE «boundary» (Jacobson/UML): barra vertical izquierda unida al círculo (⊢○)."""
        stem_len = 11.0
        circle_cx = cx + stem_len / 2.0
        bar_x = circle_cx - r - stem_len
        label_parts, max_tw, bottom_y = self._bce_label_svg(
            cx, cy + r + 16.0, label_lines, underlined=underlined, stereotype=stereotype
        )
        parts = [
            f'<g class="uml-bce-boundary">',
            f'  <line x1="{bar_x:.1f}" y1="{cy - r:.1f}" x2="{bar_x:.1f}" y2="{cy + r:.1f}" '
            f'stroke="{stroke}" stroke-width="2.1" stroke-linecap="round"/>',
            f'  <line x1="{bar_x:.1f}" y1="{cy:.1f}" x2="{circle_cx - r:.1f}" y2="{cy:.1f}" '
            f'stroke="{stroke}" stroke-width="2.0"/>',
            f'  <circle cx="{circle_cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>',
            *label_parts,
            f'</g>',
        ]
        self._layer_nodes.append("\n".join(parts))
        icon_left = bar_x - 2.0
        icon_right = circle_cx + r + 2.0
        left = min(icon_left, cx - max_tw / 2.0 - 4.0)
        right = max(icon_right, cx + max_tw / 2.0 + 4.0)
        top = cy - r - 2.0
        box = Box(left, top, right - left, bottom_y - top)
        self._track_rect(box.x, box.y, box.w, box.h)
        return box

    def control_icon(
        self,
        cx: float,
        cy: float,
        label_lines: Sequence[str] | str,
        *,
        r: float = 17.0,
        underlined: bool = False,
        stereotype: str | None = None,
        fill: str = "#F0FDF4",
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Ícono estándar BCE «control» (Jacobson/UML): círculo con punta de flecha superior indicando control."""
        top_y = cy - r
        arrow_pts = f"{cx + 5.0:.1f},{top_y - 5.5:.1f} {cx - 2.5:.1f},{top_y:.1f} {cx + 5.0:.1f},{top_y + 5.5:.1f}"
        label_parts, max_tw, bottom_y = self._bce_label_svg(
            cx, cy + r + 16.0, label_lines, underlined=underlined, stereotype=stereotype
        )
        parts = [
            f'<g class="uml-bce-control">',
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>',
            f'  <polyline points="{arrow_pts}" fill="none" stroke="{stroke}" stroke-width="2.0" stroke-linecap="round" stroke-linejoin="round"/>',
            *label_parts,
            f'</g>',
        ]
        self._layer_nodes.append("\n".join(parts))
        left = min(cx - r - 2.0, cx - max_tw / 2.0 - 4.0)
        right = max(cx + r + 2.0, cx + max_tw / 2.0 + 4.0)
        top = top_y - 6.5
        box = Box(left, top, right - left, bottom_y - top)
        self._track_rect(box.x, box.y, box.w, box.h)
        return box

    def entity_icon(
        self,
        cx: float,
        cy: float,
        label_lines: Sequence[str] | str,
        *,
        r: float = 17.0,
        underlined: bool = False,
        stereotype: str | None = None,
        fill: str = "#FEFCE8",
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Ícono estándar BCE «entity» (Jacobson/UML): círculo apoyado sobre una línea base tangente horizontal."""
        base_y = cy + r
        label_parts, max_tw, bottom_y = self._bce_label_svg(
            cx, base_y + 16.0, label_lines, underlined=underlined, stereotype=stereotype
        )
        parts = [
            f'<g class="uml-bce-entity">',
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>',
            f'  <line x1="{cx - r - 5.0:.1f}" y1="{base_y:.1f}" x2="{cx + r + 5.0:.1f}" y2="{base_y:.1f}" '
            f'stroke="{stroke}" stroke-width="2.2" stroke-linecap="round"/>',
            *label_parts,
            f'</g>',
        ]
        self._layer_nodes.append("\n".join(parts))
        left = min(cx - r - 6.0, cx - max_tw / 2.0 - 4.0)
        right = max(cx + r + 6.0, cx + max_tw / 2.0 + 4.0)
        top = cy - r - 2.0
        box = Box(left, top, right - left, bottom_y - top)
        self._track_rect(box.x, box.y, box.w, box.h)
        return box

    def seq_bce_lifeline(
        self,
        cx: float,
        top_y: float,
        bottom_y: float,
        bce_kind: str,
        label_lines: Sequence[str] | str,
        *,
        r: float = 17.0,
        underlined: bool = True,
        stereotype: str | None = None,
    ) -> Box:
        """Línea de vida de secuencia encabezada por un ícono BCE ('boundary', 'control' o 'entity')."""
        cy = top_y + r + 8.0
        if bce_kind == "boundary":
            head = self.boundary_icon(cx, cy, label_lines, r=r, underlined=underlined, stereotype=stereotype)
        elif bce_kind == "control":
            head = self.control_icon(cx, cy, label_lines, r=r, underlined=underlined, stereotype=stereotype)
        elif bce_kind == "entity":
            head = self.entity_icon(cx, cy, label_lines, r=r, underlined=underlined, stereotype=stereotype)
        else:
            raise ValueError(f"Tipo BCE inválido: {bce_kind}")
        line_start_y = head.bottom + 4.0
        self._layer_back.append(
            f'<line x1="{cx:.1f}" y1="{line_start_y:.1f}" x2="{cx:.1f}" y2="{bottom_y:.1f}" '
            f'stroke="{COLOR_STROKE_MUTED}" stroke-width="1.4" stroke-dasharray="6,5"/>'
        )
        self._track_point(cx, bottom_y)
        return head

    # ------------------------------------------------------------------
    # 5. Primitivas de Arquitectura / Despliegue (listas para Tanda 3)
    # ------------------------------------------------------------------
    def uml_package(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        *,
        fill: str = COLOR_SURFACE,
    ) -> Box:
        """Paquete UML con pestaña superior izquierda."""
        tab_w = max(110.0, estimate_text_width(title, 12.5, bold=True) + 26.0)
        tab_h = 26.0
        parts = [
            f'<g class="uml-package">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{tab_w:.1f}" height="{tab_h:.1f}" fill="{COLOR_HEADER_FILL}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            f'  <rect x="{x:.1f}" y="{y + tab_h:.1f}" width="{w:.1f}" height="{h - tab_h:.1f}" fill="{fill}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
            f'  <text x="{x + 12:.1f}" y="{y + 17.5:.1f}" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="{COLOR_TEXT}">{escape(title)}</text>',
            f'</g>',
        ]
        self._layer_back.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def uml_node_3d(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        *,
        stereotype: str | None = None,
        depth: float = 14.0,
        fill: str = COLOR_SURFACE,
    ) -> Box:
        """Nodo 3D UML de despliegue (cubo isométrico)."""
        d = depth
        top_pts = f"{x:.1f},{y + d:.1f} {x + d:.1f},{y:.1f} {x + w + d:.1f},{y:.1f} {x + w:.1f},{y + d:.1f}"
        side_pts = f"{x + w:.1f},{y + d:.1f} {x + w + d:.1f},{y:.1f} {x + w + d:.1f},{y + h:.1f} {x + w:.1f},{y + h + d:.1f}"
        parts = [
            f'<g class="uml-node-3d">',
            f'  <polygon points="{top_pts}" fill="#E2E8F0" stroke="{COLOR_STROKE}" stroke-width="1.6" stroke-linejoin="round"/>',
            f'  <polygon points="{side_pts}" fill="#CBD5E1" stroke="{COLOR_STROKE}" stroke-width="1.6" stroke-linejoin="round"/>',
            f'  <rect x="{x:.1f}" y="{y + d:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{COLOR_STROKE}" stroke-width="1.6"/>',
        ]
        ty = y + d + 20.0
        if stereotype:
            parts.append(
                f'  <text x="{x + w / 2.0:.1f}" y="{ty:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="11.0" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(stereotype)}</text>'
            )
            ty += 17.0
        parts.append(
            f'  <text x="{x + w / 2.0:.1f}" y="{ty:.1f}" font-family="{FONT_FAMILY}" '
            f'font-size="13.0" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(title)}</text>'
        )
        parts.append("</g>")
        self._layer_back.append("\n".join(parts))
        self._track_rect(x, y, w + d, h + d)
        return Box(x, y + d, w, h)

    def uml_component(
        self,
        x: float,
        y: float,
        title_lines: Sequence[str] | str,
        *,
        stereotype: str | None = "«component»",
        subtitle_lines: Sequence[str] | None = None,
        min_width: float = 175.0,
        fill: str = "#FFFFFF",
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Componente UML 2.0 con ícono de componente en esquina superior derecha."""
        titles = [title_lines] if isinstance(title_lines, str) else list(title_lines)
        subs = list(subtitle_lines) if subtitle_lines else []
        pad_x = 14.0
        pad_y = 10.0
        icon_reserve = 24.0

        max_tw = max((estimate_text_width(l, 12.2, bold=True) for l in titles), default=0.0)
        if stereotype:
            max_tw = max(max_tw, estimate_text_width(stereotype, 10.5))
        if subs:
            max_tw = max(max_tw, max(estimate_text_width(s, 10.8) for s in subs))

        w = max(min_width, max_tw + pad_x * 2 + icon_reserve)
        h = pad_y * 2 + (14.0 if stereotype else 0.0) + len(titles) * 16.0 + len(subs) * 14.5 + (4.0 if subs else 0.0)

        # Pequeño ícono UML de componente arriba a la derecha
        ix = x + w - 22.0
        iy = y + 8.0
        parts = [
            f'<g class="uml-component">',
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>',
            f'  <rect x="{ix + 3:.1f}" y="{iy:.1f}" width="11" height="14" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.1"/>',
            f'  <rect x="{ix:.1f}" y="{iy + 2.5:.1f}" width="6" height="3.2" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.0"/>',
            f'  <rect x="{ix:.1f}" y="{iy + 8.2:.1f}" width="6" height="3.2" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.0"/>',
        ]
        cy = y + pad_y + 10.0
        if stereotype:
            parts.append(
                f'  <text x="{x + (w - 10) / 2.0:.1f}" y="{cy:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="10.5" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(stereotype)}</text>'
            )
            cy += 15.0
        for line in titles:
            parts.append(
                f'  <text x="{x + (w - 10) / 2.0:.1f}" y="{cy:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="12.2" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(line)}</text>'
            )
            cy += 16.0
        if subs:
            cy += 2.0
            for s in subs:
                parts.append(
                    f'  <text x="{x + (w - 10) / 2.0:.1f}" y="{cy:.1f}" font-family="{FONT_FAMILY}" '
                    f'font-size="10.8" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(s)}</text>'
                )
                cy += 14.5
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def uml_database(
        self,
        x: float,
        y: float,
        title_lines: Sequence[str] | str,
        *,
        subtitle_lines: Sequence[str] | None = None,
        min_width: float = 175.0,
        fill: str = "#EFF6FF",
        stroke: str = COLOR_STROKE,
    ) -> Box:
        """Cilindro de base de datos / almacenamiento persistente."""
        titles = [title_lines] if isinstance(title_lines, str) else list(title_lines)
        subs = list(subtitle_lines) if subtitle_lines else []
        pad_x = 16.0
        ry = 11.0
        max_tw = max((estimate_text_width(l, 12.2, bold=True) for l in titles), default=0.0)
        if subs:
            max_tw = max(max_tw, max(estimate_text_width(s, 10.8) for s in subs))
        w = max(min_width, max_tw + pad_x * 2)
        body_h = 18.0 + len(titles) * 16.0 + len(subs) * 14.5 + 14.0
        h = body_h + ry * 2
        rx = w / 2.0

        parts = [
            f'<g class="uml-database">',
            f'  <path d="M {x:.1f},{y + ry:.1f} L {x:.1f},{y + h - ry:.1f} A {rx:.1f},{ry:.1f} 0 0 0 {x + w:.1f},{y + h - ry:.1f} L {x + w:.1f},{y + ry:.1f} Z" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>',
            f'  <ellipse cx="{x + rx:.1f}" cy="{y + ry:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="#DBEAFE" stroke="{stroke}" stroke-width="1.6"/>',
        ]
        cy = y + ry * 2 + 16.0
        for line in titles:
            parts.append(
                f'  <text x="{x + rx:.1f}" y="{cy:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="12.2" font-weight="700" text-anchor="middle" fill="{COLOR_TEXT}">{escape(line)}</text>'
            )
            cy += 16.0
        for s in subs:
            parts.append(
                f'  <text x="{x + rx:.1f}" y="{cy:.1f}" font-family="{FONT_FAMILY}" '
                f'font-size="10.8" text-anchor="middle" fill="{COLOR_STROKE_MUTED}">{escape(s)}</text>'
            )
            cy += 14.5
        parts.append("</g>")
        self._layer_notes.append("\n".join(parts))
        self._track_rect(x, y, w, h)
        return Box(x, y, w, h)

    def uml_connector(
        self,
        points: Sequence[tuple[float, float]],
        *,
        label: Sequence[str] | str | None = None,
        label_pos: tuple[float, float] | None = None,
        label_anchor: str = "middle",
        dashed: bool = False,
        arrow: str = "open",
        stroke: str = COLOR_STROKE,
    ) -> None:
        """Conector ortogonal para diagramas de arquitectura, procesos y despliegue."""
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        for px, py in points:
            self._track_point(px, py)
        dash = ' stroke-dasharray="6,4"' if dashed else ""
        marker = ""
        if arrow == "open":
            marker = ' marker-end="url(#uml-open-arrow)"'
        elif arrow == "filled":
            marker = ' marker-end="url(#uml-filled-arrow)"'
        self._layer_edges.append(
            f'<polyline points="{pts_str}" fill="none" stroke="{stroke}" stroke-width="1.5"{dash} '
            f'stroke-linecap="round" stroke-linejoin="round"{marker}/>'
        )
        if label:
            lines = [label] if isinstance(label, str) else list(label)
            if label_pos is None:
                mid = len(points) // 2
                lx = (points[mid - 1][0] + points[mid][0]) / 2.0
                ly = (points[mid - 1][1] + points[mid][1]) / 2.0 - 8.0
            else:
                lx, ly = label_pos
            for idx, line in enumerate(lines):
                self._draw_pill_text(lx, ly + idx * 14.5, line, font_size=11.0, anchor=label_anchor, fill=COLOR_TEXT_SUB)

    # ------------------------------------------------------------------
    # Serialización final SVG con viewBox automático + margen seguro
    # ------------------------------------------------------------------
    def render(self) -> str:
        if self._min_x == float("inf"):
            vx, vy, vw, vh = 0.0, 0.0, 400.0, 200.0
        else:
            vx = math.floor(self._min_x - self.margin)
            vy = math.floor(self._min_y - self.margin)
            vw = math.ceil((self._max_x - self._min_x) + self.margin * 2.0)
            vh = math.ceil((self._max_y - self._min_y) + self.margin * 2.0)

        svg_lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx} {vy} {vw} {vh}" width="{vw}" height="{vh}" role="img" aria-label="{escape(self.title)}">',
            "  <defs>",
            "    <style>",
            f'      .diag-title {{ font-family: {FONT_FAMILY}; font-size: 19px; font-weight: 700; fill: {COLOR_TEXT}; }}',
            f'      .diag-subtitle {{ font-family: {FONT_FAMILY}; font-size: 12px; fill: {COLOR_STROKE_MUTED}; }}',
            "    </style>",
            '    <marker id="uml-open-arrow" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="10" markerHeight="10" orient="auto">',
            f'      <polyline points="1.5,1.5 10.5,6 1.5,10.5" fill="none" stroke="{COLOR_STROKE}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
            "    </marker>",
            '    <marker id="uml-open-arrow-blue" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="9" markerHeight="9" orient="auto">',
            f'      <polyline points="2,2 10,6 2,10" fill="none" stroke="{COLOR_TEXT_ACCENT}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
            "    </marker>",
            '    <marker id="uml-open-arrow-green" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="10" markerHeight="10" orient="auto">',
            '      <polyline points="1.5,1.5 10.5,6 1.5,10.5" fill="none" stroke="#15803D" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
            "    </marker>",
            '    <marker id="uml-filled-arrow" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="9" markerHeight="9" orient="auto">',
            f'      <polygon points="1,2 11,6 1,10" fill="{COLOR_STROKE}"/>',
            "    </marker>",
            "  </defs>",
            f'  <rect x="{vx}" y="{vy}" width="{vw}" height="{vh}" fill="{COLOR_BG}"/>',
            "  <!-- Capa 1: fondo, límites, estados compuestos y líneas de vida punteadas -->",
            *self._layer_back,
            "  <!-- Capa 1b: aristas no-secuencia (asociaciones, transiciones, conectores) -->",
            *self._layer_edges,
            "  <!-- Capa 2: nodos UML, cabeceras y barras de activación -->",
            *self._layer_nodes,
            "  <!-- Capa 3: bordes y divisores de marcos alt/opt/loop -->",
            *self._layer_seq_frames,
            "  <!-- Capa 4: pestañas pentagonales y guardas con fondo blanco -->",
            *self._layer_seq_tabs_guards,
            "  <!-- Capa 5: mensajes de secuencia, etiquetas con halo, encabezados y notas UML -->",
            *self._layer_seq_messages,
            *self._layer_labels,
            *self._layer_notes,
            "</svg>",
            "",
        ]
        return "\n".join(svg_lines)

    def save(self, path: str) -> int:
        content = self.render()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return len(content.encode("utf-8"))
