# 08 — Modelo de Análisis (BCE — Boundary, Control, Entity) — ElectroStore

> **Metodología:** Proceso Unificado (Ivar Jacobson / RUP) en armonía con **Craig Larman** (*Applying UML and Patterns*) y Spec-Driven Development (SDD).  
> **Nota metodológica:** Aunque Craig Larman trata el **Modelo de Análisis (BCE)** como un artefacto opcional —permitiendo pasar directamente del Modelo de Dominio ([01-modelo-dominio.md](./01-modelo-dominio.md)), los Casos de Uso ([02-casos-de-uso.md](./02-casos-de-uso.md)) y los Contratos ([03-contratos-operacion.md](./03-contratos-operacion.md)) hacia el Diseño de Objetos con patrones GRASP ([07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md))—, se incorpora este documento para completar el puente formal **Análisis → Diseño** del Proceso Unificado.
>
> **Reglas de integridad BCE aplicadas en las Secciones 1 y 2:**
> - **Ningún actor** se comunica directamente con una clase `«control»` ni con una clase `«entity»`: toda interacción externa entra y sale a través de una clase `«boundary»`.
> - **Ninguna clase `«boundary»`** accede directamente a una clase `«entity»`: toda lectura, mutación o regla de negocio pasa obligatoriamente por una clase `«control»`.
> - **Nivel estrictamente conceptual:** las Secciones 1 y 2 omiten tipos SQL, códigos HTTP, nombres de librerías, cabeceras técnicas o detalles de transporte; la correspondencia con la arquitectura de software vive en la Sección 3.

---

## 1. Diagrama de Clases de Análisis (BCE)

El siguiente diagrama organiza las responsabilidades del sistema ElectroStore en los tres estereotipos de análisis del Proceso Unificado:

- **Fronteras (`«boundary»`):** encapsulan la comunicación con actores humanos y sistemas externos (`IU_TiendaYCheckout`, `IU_PanelAdmin`, `InterfazMercadoPago`, `InterfazAndreani`, `InterfazGeoref`, `InterfazSMTP`, `TemporizadorSistema`).
- **Controles (`«control»`):** coordinan la secuencia y las reglas de cada caso de uso (`ControlCheckout`, `ControlWebhookPago`, `ControlExpiracionOrdenes`, `ControlCatalogo`, `ControlGestionOrdenes`, `ControlMetricas`, `ControlReembolso`, `ControlMonitoreoStock`).
- **Entidades (`«entity»`):** representan los conceptos persistentes del negocio heredados de [01-modelo-dominio.md](./01-modelo-dominio.md) (`Categoria`, `Producto`, `ImagenProducto`, `BannerPromocional`, `Cliente`, `Orden`, `ItemOrden`, `Envio`, `DireccionEntrega`, `Pago`).

![Diagrama de Clases de Análisis (BCE) — ElectroStore](./diagramas/08a-clases-analisis-bce.svg)

### Catálogo de responsabilidades BCE

| Estereotipo | Clase de Análisis | Responsabilidad conceptual |
| :--- | :--- | :--- |
| `«boundary»` | `IU_TiendaYCheckout` | Presenta el catálogo público (banners promocionales, filtros facetados, favoritos, Precio sin Impuestos Nacionales), la Ficha de Producto modular (galería multi-imagen, compartir en redes con Open Graph, especificaciones destacadas/acordeones), captura los datos de compra y entrega, solicita cotización de envío, redirige al cobro, muestra el estado mínimo de la orden y permite descargar el comprobante PDF firmado. |
| `«boundary»` | `IU_PanelAdmin` | Permite al administrador operar el catálogo (imágenes locales/URL hasta 6, alícuota IVA, cuotas, editor de especificaciones técnicas), los banners promocionales, las categorías con deshacer (`Ctrl+Z`), la importación masiva `.xlsx`, las órdenes, el ciclo logístico, la emisión/reenvío de comprobantes PDF, los reembolsos y las métricas de ventas. |
| `«boundary»` | `InterfazMercadoPago` | Envía solicitudes de cobro y reembolso a Mercado Pago, recibe notificaciones asíncronas verificando su autenticidad y consulta el estado oficial del cobro. |
| `«boundary»` | `InterfazAndreani` | Solicita y traduce la cotización oficial de costo y plazo estimado de envío a domicilio. |
| `«boundary»` | `InterfazGeoref` | Consulta provincias y localidades normalizadas para asistir la captura del domicilio de entrega. |
| `«boundary»` | `InterfazSMTP` | Despacha alertas por correo electrónico (nueva venta, stock bajo, stock agotado, reporte diario consolidado) y comprobantes PDF adjuntos (pago confirmado, reembolso anulado y reenvío manual). |
| `«boundary»` | `TemporizadorSistema` | Recibe los disparos periódicos del reloj del sistema (cada 5 minutos y diariamente a las 08:00) y activa los controles programados. |
| `«control»` | `ControlCheckout` | Orquesta el proceso de compra (`CU-01`): controla idempotencia, cotiza envío, reserva stock atómicamente, crea la orden pendiente, emite `comprobanteToken` y solicita el cobro. |
| `«control»` | `ControlWebhookPago` | Concilia notificaciones de pago (`CU-02`): valida consistencia, confirma pagos aprobados (despachando comprobante PDF al cliente), restituye stock ante rechazos/contracargos (enviando comprobante anulado si aplica) o dispara reembolsos automáticos por conflicto. |
| `«control»` | `ControlExpiracionOrdenes` | Detecta órdenes pendientes que excedieron la vigencia de 30 minutos (`CU-03`), las cancela y restituye su stock reservado. |
| `«control»` | `ControlCatalogo` | Administra productos, categorías, galería ordenada de imágenes (`0..6`), especificaciones técnicas, alícuota IVA, cuotas, banners promocionales, importación masiva `.xlsx` y filtrado facetado público (`CU-04`, `CU-08`). |
| `«control»` | `ControlGestionOrdenes` | Gestiona transiciones comerciales, ciclo logístico, emisión y reenvío de comprobantes PDF A4 con desglose Ley 27.743 (`CO-13`), etiquetas térmicas y eliminación física con compensación condicional (`CU-05`). |
| `«control»` | `ControlMetricas` | Calcula ingresos diarios y productos más vendidos sobre órdenes confirmadas (`CU-09`). |
| `«control»` | `ControlReembolso` | Valida elegibilidad de reembolso administrativo (`CU-06`), solicita devolución en la pasarela, limpia estado logístico, restituye el stock y despacha el comprobante PDF `ANULADO - REEMBOLSADO` post-confirmación. |
| `«control»` | `ControlMonitoreoStock` | Evalúa los umbrales oficiales (`stock < 5` bajo y `stock == 0` agotado) tanto de forma reactiva tras cada venta confirmada como en el barrido diario (`CU-07`). |
| `«entity»` | `Categoria`, `Producto`, `ImagenProducto`, `BannerPromocional`, `Cliente`, `Orden`, `ItemOrden`, `Envio`, `DireccionEntrega`, `Pago` | Mantienen el estado de negocio e invariantes definidos en [01-modelo-dominio.md](./01-modelo-dominio.md) y [04-estados-y-reglas.md](./04-estados-y-reglas.md). |

---

## 2. Realizaciones de Casos de Uso en Análisis (Nivel Conceptual / BCE)

Cada realización detalla cómo colaboran las instancias `«boundary»`, `«control»` y `«entity»` para cumplir los casos de uso críticos sin introducir detalles de infraestructura.

---

### 2.1 RCA-01 — Checkout y Reserva de Stock (`CU-01`)

Modela la colaboración entre el `Cliente`, las fronteras (`IU_TiendaYCheckout`, `InterfazGeoref`, `InterfazAndreani`, `InterfazMercadoPago`), `ControlCheckout` y las entidades de inventario, cliente y orden.

![RCA-01 — Checkout y Reserva de Stock (BCE)](./diagramas/08b-rca-checkout.svg)

---

### 2.2 RCA-02 — Procesamiento de Webhook y Alertas de Stock `< 5` / `== 0` (`CU-02` y `CU-07`)

Modela la conciliación asíncrona de un pago notificado por `Mercado Pago` y la colaboración entre `ControlWebhookPago` y `ControlMonitoreoStock` para emitir alertas cuando el stock resultante queda estrictamente por debajo de 5 unidades o alcanza 0.

![RCA-02 — Webhook de Pago y Alertas de Stock (BCE)](./diagramas/08c-rca-webhook-alertas.svg)

---

### 2.3 RCA-03a — Expiración Automática por TTL 30 min (`CU-03` / `CO-03`)

Modela el barrido periódico ejecutado cada 5 minutos para cancelar órdenes pendientes vencidas y restituir atómicamente el inventario reservado.

![RCA-03a — Expiración Automática por TTL 30 min (BCE)](./diagramas/08d-rca-expiracion-ttl.svg)

---

### 2.4 RCA-03b — Reembolso Administrativo (`CU-06` / `CO-05`)

Modela la devolución total iniciada por el `Administrador`, respetando el orden estricto UML (consulta y retorno de elegibilidad antes del `alt`) y el puente bidireccional entre `InterfazMercadoPago` y el actor externo `Mercado Pago`.

![RCA-03b — Reembolso Administrativo (BCE)](./diagramas/08e-rca-reembolso.svg)

---

### 2.5 RCA-03c — Eliminación Física Administrativa (`CU-05` / `CO-07`)

Modela la depuración física de órdenes descartadas, retornando primero el estado actual de `Orden` antes del `alt` para garantizar restitución de stock únicamente si la orden seguía `pendiente` y evitando doble restitución cuando ya estaba `cancelado`.

![RCA-03c — Eliminación Física Administrativa (BCE)](./diagramas/08f-rca-eliminar-orden.svg)

---

## 3. Matriz de Trazabilidad (Análisis BCE ↔ Diseño Modular `07`)

La siguiente matriz establece el mapeo directo entre cada clase conceptual del Modelo de Análisis (BCE), su contraparte en la arquitectura modular objetivo definida en [07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md) y su implementación actual en el repositorio.

### 3.1 Fronteras (`«boundary»`)

| Clase de Análisis (`«boundary»`) | Capa / Componente en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `IU_TiendaYCheckout` | Frontend tienda + PDP modular (`ProductGallery`, `ProductShareMenu`, `ProductSpecsAccordion`, `ProductPurchasePanel`, `HeroBannerCarousel`) + `generateMetadata` SSR + `resolveImageUrl` + `routers/catalogo_router.py` + `routers/ordenes_router.py` (rutas públicas de checkout, estado de pago y descarga firmada de comprobante) | [frontend/src/app/](../../frontend/src/app/), [frontend/src/components/pdp/](../../frontend/src/components/pdp/), [frontend/src/components/HeroBannerCarousel.tsx](../../frontend/src/components/HeroBannerCarousel.tsx), [frontend/src/lib/config.ts](../../frontend/src/lib/config.ts) y endpoints públicos de [backend/app/main.py](../../backend/app/main.py) |
| `IU_PanelAdmin` | Frontend panel `/admin` (`AdminBannersTab`, `AdminTechSpecsEditor`, `AdminUndoContext`) + `security/admin_auth.py` + `routers/catalogo_router.py` + `routers/ordenes_router.py` + `routers/metricas_router.py` | [frontend/src/app/admin/](../../frontend/src/app/admin/), [frontend/src/components/AdminBannersTab.tsx](../../frontend/src/components/AdminBannersTab.tsx), [frontend/src/components/AdminTechSpecsEditor.tsx](../../frontend/src/components/AdminTechSpecsEditor.tsx) y rutas protegidas por `X-Admin-Token` en [backend/app/main.py](../../backend/app/main.py) |
| `InterfazMercadoPago` | `routers/webhooks_router.py` + `security/webhook_signature.py` + `gateways/ports.py` (`PasarelaPagoPort`) + `gateways/mercadopago_adapter.py` (`MercadoPagoAdapter`) | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py) e integración `mercadopago.SDK` en [backend/app/main.py](../../backend/app/main.py) |
| `InterfazAndreani` | `gateways/ports.py` (`LogisticaPort`) + `gateways/andreani_adapter.py` (`AndreaniRealAdapter` / `AndreaniMockAdapter`) | [backend/app/andreani.py](../../backend/app/andreani.py) |
| `InterfazGeoref` | Adaptador cliente en frontend para normalización geográfica (API Georef Argentina) | Consumo directo desde el flujo de checkout en [frontend/src/app/checkout/page.tsx](../../frontend/src/app/checkout/page.tsx) |
| `InterfazSMTP` | `gateways/ports.py` (`CorreoPort`) + `gateways/fastmail_adapter.py` (`FastMailAdapter`) | Configuración `FastMail` / `ConnectionConfig` en [backend/app/main.py](../../backend/app/main.py) y [backend/verificar_stock.py](../../backend/verificar_stock.py) |
| `TemporizadorSistema` | `scheduler/jobs.py` (`AsyncIOScheduler`: barrido TTL cada 5 min y stock diario 08:00) | Registro `AsyncIOScheduler` en [backend/app/main.py](../../backend/app/main.py) (y script paralelo [backend/verificar_stock.py](../../backend/verificar_stock.py)) |

### 3.2 Controles (`«control»`)

| Clase de Análisis (`«control»`) | Servicios y Patrones en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `ControlCheckout` | `services/orden_service.py` (`crearOrden`) + `services/inventario_service.py` (`reservarStock`) | `crear_orden` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlWebhookPago` | `services/pago_service.py` (`procesarNotificacionPago`) + `services/orden_service.py` + `services/inventario_service.py` + `services/notificacion_service.py` | `recibir_webhook_mercadopago` y `cancelar_orden_y_restaurar_stock` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlExpiracionOrdenes` | `scheduler/jobs.py` → `services/orden_service.py` (`liberarOrdenesExpiradas`) + `services/inventario_service.py` (`restituirStock`) | `liberar_ordenes_pendientes_expiradas` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlCatalogo` | `services/catalogo_service.py` (CRUD, galería `0..6`, especificaciones técnicas, IVA/cuotas, banners, borrado lógico, importación `.xlsx` multi-imagen, catálogo público con filtros facetados) | Endpoints de productos, categorías, banners e importación en [backend/app/main.py](../../backend/app/main.py) |
| `ControlGestionOrdenes` | `services/orden_service.py` (`actualizarEstadoOrden`, `actualizarEstadoEnvio`, `eliminarOrden`) + `services/inventario_service.py` (`restituirStock`) + `services/documento_service.py` (`comprobante_pdf.py` + etiquetas `fpdf2`) | `actualizar_estado_orden`, `actualizar_estado_envio`, `eliminar_orden`, reenvío/comprobantes en [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) y [backend/app/main.py](../../backend/app/main.py) |
| `ControlMetricas` | `routers/metricas_router.py` + servicio/consulta de métricas de ventas sobre `OrdenRepository` | `obtener_metricas` (`GET /api/metricas`) en [backend/app/main.py](../../backend/app/main.py) |
| `ControlReembolso` | `services/pago_service.py` (`procesarReembolso`) + `services/inventario_service.py` (`restituirStock`) | `reembolsar_orden` y `_restaurar_stock_items` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlMonitoreoStock` | `services/inventario_service.py` (`evaluarAlertasPostVenta`, `verificarStockBajo`) + `services/notificacion_service.py` | Alertas reactivas en webhook, tarea diaria en [backend/app/main.py](../../backend/app/main.py) y [backend/verificar_stock.py](../../backend/verificar_stock.py) |

### 3.3 Entidades (`«entity»`)

| Clase de Análisis (`«entity»`) | Modelos y Repositorios en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `Categoria` | `models/categoria.py` + `repositories/producto_repository.py` | Modelo `Categoria` en [backend/app/main.py](../../backend/app/main.py) |
| `Producto` | `models/producto.py` + `repositories/producto_repository.py` (bloqueo ordenado `FOR UPDATE`, filtro `activo` y `stock < 5`) | Modelo `Producto` en [backend/app/main.py](../../backend/app/main.py) |
| `ImagenProducto` | `models/imagen_producto.py` + `repositories/producto_repository.py` | Modelo `ProductoImagen` en [backend/app/main.py](../../backend/app/main.py) |
| `BannerPromocional` | `models/banner.py` + `routers/catalogo_router.py` | Modelo `Banner` en [backend/app/main.py](../../backend/app/main.py) |
| `Cliente` | `models/usuario.py` + `repositories/cliente_repository.py` | Modelo `Usuario` en [backend/app/main.py](../../backend/app/main.py) |
| `Orden` | `models/orden.py` + `repositories/orden_repository.py` | Modelo `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `ItemOrden` | `models/item_orden.py` + `repositories/orden_repository.py` | Modelo `ItemOrden` en [backend/app/main.py](../../backend/app/main.py) |
| `Envio` | Value Object / subestructura embebida en `models/orden.py` (`tipo_envio`, `costo_envio`, `estado_envio`, plazo y proveedor) | Columnas logísticas embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `DireccionEntrega` | Value Object embebido en `models/orden.py` (domicilio normalizado para envíos a domicilio) | Columnas de dirección embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `Pago` | Value Object / datos de liquidación embebidos en `models/orden.py` (`id_pago`, `preferencia_id`, `init_point`, monto y estado de cobro) | Columnas de pago embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
