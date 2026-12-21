# Especificaciones Técnicas SDD (Versión SVG UML 2.0) — ElectroStore

Documentación de análisis, arquitectura y diseño del sistema **ElectroStore** elaborada bajo **Spec-Driven Development (SDD)** y el Proceso Unificado de **Craig Larman** (*Applying UML and Patterns*), sincronizada con el estado actual del repositorio y su suite de pruebas automatizadas (`50 passed` en `pytest`).

> **Generación automática (UML 2.0 / Craig Larman y BCE en Python puro):** Esta versión paralela con los 23 diagramas vectoriales SVG (texto `<text>` puro, sin `<foreignObject>` ni Puppeteer) se regenera a partir de `docs/specs/` ejecutando `python3 scripts/generar_specs_svg_all.py`. No edites estos archivos manualmente; aplica los cambios en `docs/specs/` y vuelve a ejecutar el generador.

## Índice de Especificaciones

| # | Fase (Larman) | Documento | Contenido principal |
| :---: | :--- | :--- | :--- |
| **01** | Análisis | [01-modelo-dominio.md](./01-modelo-dominio.md) | Diagrama de clases conceptuales en Mermaid (`classDiagram`), glosario de entidades del negocio y reglas fundamentales del dominio. |
| **02** | Análisis | [02-casos-de-uso.md](./02-casos-de-uso.md) | Diagrama de actores primarios/secundarios y especificación en estilo esencial de `CU-01` a `CU-07` (formato completo) y `CU-08`–`CU-09` (formato breve). |
| **03** | Análisis | [03-contratos-operacion.md](./03-contratos-operacion.md) | Contratos formales (`CO-01` a `CO-13`) con precondiciones, postcondiciones declarativas en tiempo pasado y garantías ACID / control de concurrencia. |
| **04** | Análisis | [04-estados-y-reglas.md](./04-estados-y-reglas.md) | Diagramas `stateDiagram-v2` (ciclo comercial y logístico), catálogo de reglas invariantes (`RN-01` a `RN-18`), especificación complementaria y deuda técnica pendiente. |
| **05** | Análisis | [05-diagramas-secuencia-sistema.md](./05-diagramas-secuencia-sistema.md) | Diagramas de Secuencia del Sistema (DSS — Caja Negra) para los flujos críticos (`DSS-01` a `DSS-04`) y matriz de trazabilidad `DSS ↔ CU ↔ CO`. |
| **06** | Arquitectura | [06-arquitectura-y-despliegue.md](./06-arquitectura-y-despliegue.md) | Documento de Arquitectura del Software (SAD): Vista Lógica e invariantes físicas, Vista de Procesos y Concurrencia, Vista de Despliegue y Decisiones Arquitectónicas (`ADR-01` a `ADR-06`). |
| **07** | Diseño | [07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md) | Diagnóstico del monolito actual vs. arquitectura modular objetivo, catálogo de los 9 patrones **GRASP** y **GoF** (*Adapter*) y Diagramas de Secuencia de Diseño (`DSD-01` a `DSD-03b` — Caja Blanca). |
| **08** | Análisis (Puente UP) | [08-modelo-analisis.md](./08-modelo-analisis.md) | Modelo de Análisis **BCE** (*Boundary, Control, Entity*): diagrama de clases de análisis, realizaciones conceptuales de casos de uso (`RCA-01` a `RCA-03`) y matriz de trazabilidad `BCE ↔ Diseño Modular 07`. |
| **09** | Diseño UI/UX | [09-ui-ux-ficha-producto.md](./09-ui-ux-ficha-producto.md) | Especificación de la Ficha de Producto (PDP): layout desktop 2 columnas + mobile sticky bar, galería interactiva con zoom/lightbox, badges dinámicos de stock (`< 5`), CTAs, mini-estimador de envío, relacionados, estados y criterios de aceptación. |
| **10** | Diseño UI/UX | [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md) | Estándar global de escala raíz responsiva (`14px` en desktop / `16px` en mobile), contenedores acotados (`max-w-6xl` / `max-w-5xl`) y densidad compacta en Navbar, Catálogo, PDP y `/admin`. |
| **11** | Análisis + UI/UX | [11-filtros-y-cuotas-catalogo.md](./11-filtros-y-cuotas-catalogo.md) | Etapa 2: nuevos atributos de `Producto` (`marca`, `envio_gratis`, `cuotas_sin_interes` ∈ `{0, 3, 6, 9, 12, 18}`), cálculo de cuotas, compatibilidad `CO-11` y sidebar de filtros facetados del catálogo. |
| **12** | Análisis + UI/UX | [12-carrusel-banners-promocionales.md](./12-carrusel-banners-promocionales.md) | Carrusel de banners promocionales: modelo `Banner`, endpoints públicos y admin con subida/reordenamiento, pestaña `/admin -> Banners` y componente `HeroBannerCarousel`. |
| **13** | Análisis + UI/UX | [13-precio-sin-impuestos-nacionales.md](./13-precio-sin-impuestos-nacionales.md) | Régimen de Transparencia Fiscal (Ley 27.743): `alicuota_iva` (`21.0`, `10.5`, `0.0`), cálculo de `precio_sin_impuestos`, desglose en PDF/checkout, `CO-11`, Excel y visualización en tienda. |
| **14** | Análisis + UI/UX | [14-especificaciones-tecnicas-pdp.md](./14-especificaciones-tecnicas-pdp.md) | Características técnicas agrupadas (`especificaciones_tecnicas` JSONB), validación/sanitización, Excel, `CO-11`, editor visual con plantillas en `/admin` y vista agrupada `ProductTechSpecs` en PDP. |
| **15** | Diseño UI/UX | [15-compartir-producto-redes.md](./15-compartir-producto-redes.md) | Botón flotante de compartir en la PDP (`ProductShareMenu`: WhatsApp, Telegram, Copiar link), accesibilidad (clic afuera / `Escape`) y metadatos Open Graph / Twitter Cards en `generateMetadata`. |

## Guía de Orden de Lectura (Proceso Unificado de Craig Larman)

1. **Análisis (Qué debe hacer el sistema — Caja Negra):** Comienza por el vocabulario del negocio en [01-modelo-dominio.md](./01-modelo-dominio.md) y los flujos funcionales en [02-casos-de-uso.md](./02-casos-de-uso.md); continúa con las interacciones actor–sistema en [05-diagramas-secuencia-sistema.md](./05-diagramas-secuencia-sistema.md) y precisa sus efectos exactos y máquinas de estado en [03-contratos-operacion.md](./03-contratos-operacion.md) y [04-estados-y-reglas.md](./04-estados-y-reglas.md).
2. **Modelo de Análisis (Puente Análisis → Diseño — BCE):** Revisa [08-modelo-analisis.md](./08-modelo-analisis.md) para ver la descomposición lógica en fronteras (`«boundary»`), controles (`«control»`) y entidades (`«entity»`), sus realizaciones conceptuales (`RCA-01` a `RCA-03`) y su trazabilidad directa hacia el diseño modular.
3. **Arquitectura (Cómo se organiza y despliega hoy):** Revisa [06-arquitectura-y-despliegue.md](./06-arquitectura-y-despliegue.md) para comprender las capas actuales, el modelo de concurrencia (`Uvicorn`, `APScheduler`, `FOR UPDATE`), el despliegue físico y las decisiones técnicas (`ADR-01` a `ADR-06`).
4. **Diseño (Cómo colaboran los objetos — Caja Blanca):** Consulta [07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md) para la asignación de responsabilidades con patrones GRASP/GoF y el plano modular objetivo para futuras refactorizaciones.

## Documentación relacionada

- [Guía de integración Checkout Pro (Mercado Pago)](../mercadopago-checkout-pro.md)
- [Versión fuente de especificaciones con diagramas Mermaid](../specs/README.md)
