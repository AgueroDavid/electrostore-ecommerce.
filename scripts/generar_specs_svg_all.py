#!/usr/bin/env python3
"""
Orquestador maestro (Python 3 stdlib puro, sin Mermaid ni Puppeteer) que
regenera de forma 100 % reproducible toda la documentación SDD con diagramas
UML 2.0 SVG en `docs/specs-svg/` a partir de `docs/specs/`:

  1. Ejecuta Tanda 1 (Análisis: 01, 02, 04a, 04b)
  2. Ejecuta Tanda 2 (DSS Caja Negra: 05a–05f)
  3. Ejecuta Tanda 3 (Arquitectura/Despliegue 06a–06c y DSD Caja Blanca 07a–07d)
  4. Ejecuta Tanda 4 (Modelo de Análisis BCE: 08a–08f)
  5. Copia `README.md` y `01`..`08` de `docs/specs/` a `docs/specs-svg/`,
     reemplazando cada bloque ```mermaid``` por su referencia SVG relativa.

NO modifica ningún archivo dentro de `docs/specs/`.

Uso:
  python3 scripts/generar_specs_svg_all.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import generar_specs_svg_tanda1 as tanda1  # noqa: E402
import generar_specs_svg_tanda2 as tanda2  # noqa: E402
import generar_specs_svg_tanda3 as tanda3  # noqa: E402
import generar_specs_svg_tanda4 as tanda4  # noqa: E402

SRC_DIR = REPO_ROOT / "docs" / "specs"
DST_DIR = REPO_ROOT / "docs" / "specs-svg"
DIAGRAMS_DIR = DST_DIR / "diagramas"

MERMAID_BLOCK_RE = re.compile(r"```mermaid\r?\n[\s\S]*?\r?\n```")

SEMANTIC_MAP: dict[str, list[tuple[str, str]]] = {
    "01-modelo-dominio.md": [
        ("01-modelo-dominio.svg", "Diagrama de Clases Conceptuales — ElectroStore"),
    ],
    "02-casos-de-uso.md": [
        ("02-casos-de-uso.svg", "Diagrama de Casos de Uso — ElectroStore"),
    ],
    "04-estados-y-reglas.md": [
        ("04a-estado-comercial.svg", "Ciclo de Vida Comercial de la Orden (Orden.estado)"),
        ("04b-estado-logistico.svg", "Ciclo Logístico de la Orden (Orden.estado_envio)"),
    ],
    "05-diagramas-secuencia-sistema.md": [
        ("05a-dss-checkout.svg", "DSS-01 — Procesar Compra y Checkout"),
        ("05b-dss-webhook-pago.svg", "DSS-02 — Procesar Webhook de Pago"),
        ("05c-dss-ttl-expiracion.svg", "DSS-03.1 — Liberación de Órdenes Pendientes Expiradas (TTL 30 min)"),
        ("05d-dss-monitoreo-stock.svg", "DSS-03.2 — Barrido Diario de Stock Bajo (08:00)"),
        ("05e-dss-reembolso.svg", "DSS-03.3 — Reembolso Administrativo"),
        ("05f-dss-gestion-ordenes.svg", "DSS-04 — Gestión Administrativa de Órdenes"),
        ("05g-dss-importar-excel.svg", "DSS-05 — Importación Masiva Excel Multi-Imagen y Especificaciones"),
        ("05h-dss-ficha-producto.svg", "DSS-06 — Carga de Ficha de Producto (PDP), Open Graph y Compartir"),
    ],
    "06-arquitectura-y-despliegue.md": [
        ("06a-vista-logica.svg", "Vista Lógica — Capas y Componentes de ElectroStore"),
        ("06b-vista-procesos.svg", "Vista de Procesos y Concurrencia"),
        ("06c-vista-despliegue.svg", "Vista de Despliegue de ElectroStore"),
    ],
    "07-diseno-interacciones-y-grasp.md": [
        ("07a-dsd-crear-orden.svg", "DSD-01 — crearOrden (Caja Blanca)"),
        ("07b-dsd-webhook-pago.svg", "DSD-02 — procesarWebhookPago (Caja Blanca)"),
        ("07c-dsd-reembolso.svg", "DSD-03a — procesarReembolso (Caja Blanca)"),
        ("07d-dsd-eliminar-orden.svg", "DSD-03b — eliminarOrden (Caja Blanca)"),
    ],
    "08-modelo-analisis.md": [
        ("08a-clases-analisis-bce.svg", "Diagrama de Clases de Análisis (BCE) — ElectroStore"),
        ("08b-rca-checkout.svg", "RCA-01 — Checkout y Reserva de Stock (BCE)"),
        ("08c-rca-webhook-alertas.svg", "RCA-02 — Webhook de Pago y Alertas de Stock (BCE)"),
        ("08d-rca-expiracion-ttl.svg", "RCA-03a — Expiración Automática por TTL 30 min (BCE)"),
        ("08e-rca-reembolso.svg", "RCA-03b — Reembolso Administrativo (BCE)"),
        ("08f-rca-eliminar-orden.svg", "RCA-03c — Eliminación Física Administrativa (BCE)"),
    ],
}


def transform_readme(content: str) -> str:
    updated = re.sub(
        r"^#\s+Especificaciones Técnicas SDD — ElectroStore",
        "# Especificaciones Técnicas SDD (Versión SVG UML 2.0) — ElectroStore",
        content,
        flags=re.MULTILINE,
    )
    updated = updated.replace(
        "- [Versión paralela de especificaciones con diagramas SVG](../specs-svg/README.md)",
        "- [Versión fuente de especificaciones con diagramas Mermaid](../specs/README.md)",
    )
    regen_note = (
        "> **Generación automática (UML 2.0 / Craig Larman y BCE en Python puro):** "
        "Esta versión paralela con los 25 diagramas vectoriales SVG (texto `<text>` puro, sin `<foreignObject>` ni Puppeteer) "
        "se regenera a partir de `docs/specs/` ejecutando `python3 scripts/generar_specs_svg_all.py`. "
        "No edites estos archivos manualmente; aplica los cambios en `docs/specs/` y vuelve a ejecutar el generador.\n\n"
    )
    if "## Índice de Especificaciones" in updated:
        updated = updated.replace("## Índice de Especificaciones", f"{regen_note}## Índice de Especificaciones", 1)
    else:
        updated = f"{updated.rstrip()}\n\n{regen_note}"
    return updated


def sync_markdowns() -> None:
    DST_DIR.mkdir(parents=True, exist_ok=True)
    for src_md in sorted(SRC_DIR.glob("*.md")):
        dst_md = DST_DIR / src_md.name
        raw = src_md.read_text(encoding="utf-8")

        if src_md.name == "README.md":
            dst_md.write_text(transform_readme(raw), encoding="utf-8")
            continue

        blocks = list(MERMAID_BLOCK_RE.finditer(raw))
        if not blocks:
            dst_md.write_text(raw, encoding="utf-8")
            continue

        specs = SEMANTIC_MAP[src_md.name]
        assert len(blocks) == len(specs), f"{src_md.name}: esperados {len(specs)} bloques, hallados {len(blocks)}"
        idx = 0

        def _repl(_match: re.Match[str]) -> str:
            nonlocal idx
            svg_file, alt_text = specs[idx]
            idx += 1
            return f"![{alt_text}](./diagramas/{svg_file})"

        dst_md.write_text(MERMAID_BLOCK_RE.sub(_repl, raw), encoding="utf-8")


def main() -> None:
    print("=== Tanda 1 (Análisis: 01, 02, 04a, 04b) ===")
    tanda1.main()
    print("\n=== Tanda 2 (DSS Caja Negra: 05a–05h) ===")
    tanda2.main()
    print("\n=== Tanda 3 (SAD 06a–06c y DSD Caja Blanca 07a–07d) ===")
    tanda3.main()
    print("\n=== Tanda 4 (Modelo de Análisis BCE: 08a–08f) ===")
    tanda4.main()
    print("\n=== Sincronizando Markdowns en docs/specs-svg/ ===")
    sync_markdowns()
    total_svgs = len(list(DIAGRAMS_DIR.glob("*.svg")))
    total_mds = len(list(DST_DIR.glob("*.md")))
    print(f"Listo: {total_svgs} SVGs UML 2.0 y {total_mds} Markdowns generados en docs/specs-svg/.")


if __name__ == "__main__":
    main()
