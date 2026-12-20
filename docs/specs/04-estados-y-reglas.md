# 04 — Diagramas de Estado, Reglas de Negocio y Deuda Técnica (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de máquinas de estado, invariantes de dominio y brechas identificadas respecto del código actual.

---

## 1. Diagrama de Transición de Estados — Ciclo Comercial (`Orden.estado`)

Refleja el ciclo de vida comercial de una `Orden` y su relación directa con los eventos de **Mercado Pago**, el **TTL de 30 minutos**, la gestión del **Administrador** y las operaciones de reserva/restitución de stock.

```mermaid
stateDiagram-v2
    [*] --> pendiente : Crear orden / reserva atómica de stock, TTL 30 min

    pendiente --> pendiente : Webhook MP (pending, in_process, authorized) / conserva reserva
    pendiente --> pagado : Webhook MP (approved) [monto >= total] / registra pago sin descontar stock
    pendiente --> pagado : Admin actualiza estado manualmente
    pendiente --> cancelado : Webhook MP (rejected, cancelled, expired) / restituye stock
    pendiente --> cancelado : Expiración TTL [antigüedad > 30 min] / restituye stock
    pendiente --> cancelado : Admin cancela manualmente / restituye stock
    pendiente --> reembolsado : Webhook MP (refunded, charged_back) / restituye stock
    pendiente --> [*] : Admin elimina físicamente / restituye stock

    pagado --> enviado : Admin marca como enviado
    pagado --> reembolsado : Admin ejecuta reembolso en MP / restituye stock, limpia estado_envio
    pagado --> reembolsado : Webhook MP (refunded, charged_back) / restituye stock, limpia estado_envio

    enviado --> entregado : Admin confirma entrega

    entregado --> [*]
    cancelado --> [*] : Admin elimina físicamente / sin restituir stock
    reembolsado --> [*]
```

> **Nota sobre eliminación física:** Solo las órdenes en estado `pendiente` o `cancelado` pueden ser eliminadas físicamente por el Administrador (`DELETE /api/admin/ordenes/{orden_id}`). Si se elimina desde `pendiente`, el sistema restituye atómicamente el stock reservado antes de borrarla; si se elimina desde `cancelado`, se borra sin volver a sumar stock.

---

## 2. Diagrama de Transición de Estados — Ciclo Logístico (`Orden.estado_envio`)

El seguimiento logístico depende estrictamente del estado comercial: el sistema solo permite asignar o modificar `estado_envio` cuando `Orden.estado` pertenece a `{"pagado", "enviado"}`. Si ocurre una cancelación o reembolso, `estado_envio` se reinicia a `null` (`Sin gestión logística`).

```mermaid
stateDiagram-v2
    [*] --> SinEstado : Orden creada [estado = pendiente]

    state "Habilitado (Orden.estado en pagado / enviado)" as Habilitado {
        [*] --> Preparando : Admin inicia preparación

        Preparando --> ListoParaRetiro : Modalidad retiro_local
        Preparando --> Enviado : Modalidad envio_domicilio

        ListoParaRetiro --> Entregado : Cliente retira en local
        Enviado --> Entregado : Paquete entregado en domicilio
    }

    SinEstado --> Habilitado : Pago confirmado [estado = pagado]
    SinEstado --> [*] : Orden cancelada, expirada o eliminada
    Habilitado --> [*] : Orden reembolsada / estado_envio = null
    Habilitado --> [*] : Entrega completada [estado = entregado]
```

> **Aclaración de implementación:** En el backend (`PUT /api/admin/ordenes/{orden_id}/estado_envio`), los cuatro valores válidos (`Preparando`, `Listo para Retiro`, `Enviado`, `Entregado`) se aceptan libremente mientras `Orden.estado ∈ {"pagado", "enviado"}`; el diagrama modela el flujo operativo estándar por modalidad de entrega reflejado en [frontend/src/components/OrderStepper.tsx](../../frontend/src/components/OrderStepper.tsx) y [frontend/src/app/mis-pedidos/page.tsx](../../frontend/src/app/mis-pedidos/page.tsx). Además, **`Orden.estado` y `Orden.estado_envio` se sincronizan manualmente**: actualizar `estado_envio` a `Enviado` o `Entregado` no modifica automáticamente `Orden.estado`.

---

## 3. Catálogo de Reglas de Negocio Invariantes

| ID | Categoría | Regla de Negocio Invariante | Respaldo en el Código |
| :--- | :--- | :--- | :--- |
| **RN-01** | Inventario | **Umbral oficial de stock bajo y agotado:** Un producto activo se considera en **stock bajo** cuando `0 < stock < 5` (`LOW_STOCK_THRESHOLD = 5`) y **agotado** cuando `stock == 0` (quedando oculto en el catálogo público sin cambiar `activo = False`). La revisión diaria consolidada incluye todos los productos activos con `stock < 5` (`0 <= stock < 5`). | [backend/verificar_stock.py](../../backend/verificar_stock.py), [backend/app/main.py](../../backend/app/main.py). |
| **RN-02** | Inventario | **No negatividad del inventario:** El `stock` de todo `Producto` debe ser siempre un entero mayor o igual a cero (`stock >= 0`). Ninguna actualización manual, importación o compra puede dejar stock negativo. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-03** | Catálogo | **Borrado lógico (`activo`):** Eliminar un producto del catálogo (`DELETE /api/productos/{id}`) no borra su registro físico sino que establece `activo = False`. Las ediciones (`PUT /api/productos/{id}` y `PUT /api/admin/productos/{id}`) preservan `activo` salvo cambio explícito. Los endpoints públicos del catálogo nunca exponen productos inactivos y ocultan productos con `stock == 0` salvo consulta con `ver_todos=true`. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-04** | Inventario / Ventas | **Reserva atómica y compensación única:** El stock se descuenta atómicamente al crear la `Orden` (`POST /api/ordenes`) con bloqueo `FOR UPDATE` ordenado por ID de producto. Confirmar el pago (`approved`) nunca descuenta nuevamente; cancelar, expirar por TTL, rechazar pago, reembolsar o eliminar físicamente una orden `pendiente` restituye el stock exactamente una vez. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-05** | Órdenes | **TTL de órdenes pendientes:** Toda orden en estado `pendiente` expira a los `30 minutos` (`ORDEN_PENDIENTE_TTL_MINUTOS = 30`). Tanto la preferencia en Mercado Pago como el barrido automático (cada `5 minutos`) aplican esta ventana para liberar stock retenido. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-06** | Órdenes | **Restricción y seguridad de eliminación física de órdenes:** Solo las órdenes en estado `pendiente` o `cancelado` pueden eliminarse físicamente (`DELETE /api/admin/ordenes/{orden_id}`). Al eliminar una orden `pendiente`, sus existencias reservadas se restituyen atómicamente antes del borrado; al eliminar una orden `cancelado`, no se vuelve a sumar stock. Toda orden pagada, enviada, entregada o reembolsada es inmutable frente a borrado. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-07** | Seguridad / Pagos | **Validación criptográfica HMAC del webhook:** Toda notificación de pago entrante debe presentar cabeceras `x-signature` y `x-request-id` válidas firmadas con `MERCADOPAGO_WEBHOOK_SECRET`, coincidir su `data.id` con el cuerpo, y ser verificada en origen contra la API de Mercado Pago. El retorno del navegador (`/api/mp/retorno/*`) nunca confirma pagos. | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py), [backend/app/main.py](../../backend/app/main.py). |
| **RN-08** | Pagos | **Integridad de monto y reembolso automático de pagos no aplicables:** Una orden solo pasa a `pagado` si `montoAbonado >= orden.total` y `orden.estado == "pendiente"`. Si Mercado Pago aprueba un pago insuficiente, duplicado con distinto `id_pago` o sobre una orden ya cancelada/inexistente, el sistema dispara automáticamente un reembolso en Mercado Pago. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-09** | Seguridad / Checkout | **Idempotencia y Rate Limiting en checkout:** `POST /api/ordenes` exige cabecera obligatoria `Idempotency-Key` (única en BD) y restringe la tasa a un máximo de `5 solicitudes por minuto` por dirección IP. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-10** | Ventas / Precios | **Autoridad de precios en el servidor e inmutabilidad histórica:** El cliente envía únicamente `producto_id` y `cantidad`. Los precios unitarios, el costo de envío y el total se calculan siempre en el servidor, congelándose en `ItemOrden.precio_unitario`. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-11** | Envíos | **Reglas de modalidad de entrega:** `retiro_local` tiene `costo_envio = 0` y no exige domicilio; `envio_domicilio` exige `direccion_envio` en JSON válido con `codigo_postal` obligatorio para cotizar la tarifa logística. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-12** | Logística | **Dependencia comercial del estado logístico:** Solo las órdenes en estado `pagado` o `enviado` admiten actualización de `estado_envio`. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-13** | Catálogo | **Formatos admitidos de imágenes de producto:** Las imágenes de `Producto` solo aceptan extensiones `.jpg`, `.jpeg`, `.png`, `.webp` y `.gif`; los archivos con otra extensión se descartan registrando advertencia. *(La integridad de categorías se rige por `RN-16`.)* | [backend/app/main.py](../../backend/app/main.py). |
| **RN-14** | Seguridad / Privacidad | **Protección administrativa y exposición mínima en `/estado-pago`:** Todas las rutas administrativas de escritura y analítica (`POST/PUT/DELETE` de productos y categorías, `POST /api/productos/importar`, `GET /api/metricas`, gestión de órdenes y reembolsos) exigen `X-Admin-Token` válido. Por el contrario, `GET /api/ordenes/{orden_id}/estado-pago` es público para el cliente final y devuelve únicamente `orden_id`, `estado` y `estado_envio` (sin datos personales, direcciones ni montos). | [backend/app/main.py](../../backend/app/main.py). |
| **RN-15** | Analítica / Métricas | **Criterio de contabilización de métricas de ventas:** `GET /api/metricas` calcula los ingresos diarios (últimos 30 días) y el ranking de productos más vendidos (Top 3) considerando exclusivamente órdenes en estado comercial `pagado`, `enviado` o `entregado`, excluyendo órdenes en estado `pendiente`, `cancelado` y `reembolsado`. | [backend/app/main.py](../../backend/app/main.py). |
| **RN-16** | Catálogo / Categorías | **Unicidad *case-insensitive*, reserva de `"General"` y borrado con desvinculación (Opción A):** El nombre de toda `Categoria` (tras recortar espacios en los extremos) debe ser no vacío, distinto del nombre reservado `"General"` y **único sin distinguir mayúsculas ni minúsculas** (`LOWER(TRIM(nombre))`), tanto en creación (`POST /api/categorias`) como en renombrado (`CO-08`, permitiéndose cambiar únicamente la capitalización de la misma categoría) y restauración (`CO-10`). Al eliminar una `Categoria` (`CO-09`), el sistema desvincula atómicamente todos los `Producto` asociados —activos e inactivos por baja lógica— estableciendo `Producto.categoria_id = NULL` (clasificados automáticamente como `"General"`) antes de eliminar el registro de `Categoria`, devolviendo el snapshot de compensación (`orden`, `productos_desvinculados` y `productos_desvinculados_ids`) y evitando bloqueos por productos archivados. | `CO-08`, `CO-09`, `CO-10`, [backend/app/main.py](../../backend/app/main.py). |
| **RN-17** | Panel Admin / Usabilidad (Undo) | **Política global de Deshacer (`Ctrl+Z`) en el Panel de Administración:** (1) **Pilas LIFO aisladas por sección en memoria de sesión:** el panel mantiene pilas independientes para `categorias` (alta, reordenamiento, renombrado y eliminación), `productos` (alta como baja lógica, edición de atributos, ajuste de stock y baja lógica) y `ordenes` (únicamente `estado_envio`), descartadas al recargar o cerrar la sesión; `Ctrl+Z` / `Cmd+Z` actúa exclusivamente sobre la pestaña activa sin cruzar secciones. (2) **Compensación de stock por delta bajo `FOR UPDATE` (`CO-11`):** deshacer cualquier cambio de `stock` en productos aplica exclusivamente un ajuste relativo (`stock_actual + stock_delta`, con `stock_delta = stockAnterior - stockNuevo`) dentro de `SELECT ... FOR UPDATE` —nunca sobrescritura absoluta—, rechazando con `409 Conflict` si ventas concurrentes harían negativo el stock resultante (`< 0`). (3) **Reasociación no destructiva y remapeo de IDs (`CO-10`, `CO-11`):** al restaurar una categoría eliminada solo se reasocian productos con `categoria_id IS NULL` y se remapea `oldId -> newId` en entradas previas de la pila; al revertir un producto cuya categoría previa fue eliminada se conserva `NULL` (`"General"`). (4) **Reversión logística condicionada (`CO-12`):** deshacer `estado_envio` requiere `Orden.estado ∈ {"pagado", "enviado"}`, coincidencia con el estado esperado (`409 Conflict` ante cambios concurrentes) y nunca dispara alertas SMTP. (5) **Exclusiones estrictas (prohibido `Ctrl+Z`):** quedan prohibidos en Undo los **reembolsos** (`CU-06` / `CO-05`), la **eliminación física de órdenes** (`CU-05` / `CO-07`), las **transiciones comerciales de orden** (`CO-04`), las **importaciones masivas `.xlsx`** (`CU-04` Subflujo F) y la recuperación de **imágenes eliminadas físicamente del disco**. (6) **Guardias de interfaz:** supresión automática de `Ctrl+Z` / `Cmd+Z` cuando el foco está en `<input>`, `<textarea>`, `<select>` o `contentEditable`, con `Shift`/`Alt` o con modales abiertos, más bloqueo anti-concurrencia (`isUndoing`) y botón/toast `Deshacer (Ctrl+Z)`. | `CO-08`–`CO-12`, [backend/app/main.py](../../backend/app/main.py), [frontend/src/context/AdminUndoContext.tsx](../../frontend/src/context/AdminUndoContext.tsx), [frontend/src/app/admin/page.tsx](../../frontend/src/app/admin/page.tsx). |
| **RN-18** | Comprobantes PDF / Correo / Seguridad | **Comprobante interno no fiscal A4 y envío automático por correo (`CO-01`, `CO-02`, `CO-05`, `CO-13`):** (1) **Carácter no fiscal y numeración derivada:** todo comprobante PDF emitido por ElectroStore es un documento interno formato A4 que incluye obligatoriamente la leyenda *"Documento interno no válido como factura fiscal"* y numeración derivada determinista (`CMP-{orden_id:06d}`). (2) **Elegibilidad y sello de anulación:** solo se emite o reenvía para órdenes en estado `pagado`, `enviado`, `entregado` o `reembolsado` (`409 Conflict` en `pendiente` o `cancelado`); si `Orden.estado == "reembolsado"`, imprime obligatoriamente un sello destacado `ANULADO - REEMBOLSADO`. (3) **Inmutabilidad histórica de importes:** precios unitarios, costo de envío y total provienen exclusivamente de `ItemOrden.precio_unitario`, `Orden.costo_envio` y `Orden.total` persistidos, nunca del precio actual del catálogo. *(Relevamiento: `ItemOrden` persiste hoy `precio_unitario` pero no `nombre_producto`, leyendo el nombre desde `Producto`; evaluar agregar snapshot de nombre si se requiere inmutabilidad nominal frente a ediciones futuras.)* (4) **Control de acceso sin exposición de PII:** las rutas administrativas (`GET /api/admin/ordenes/{orden_id}/comprobante.pdf` y `POST /api/admin/ordenes/{orden_id}/reenviar-comprobante`) validan `X-Admin-Token` (`401`), y el canal cliente (`GET /api/ordenes/{orden_id}/comprobante.pdf?token=...`) exige un `comprobanteToken` HMAC-SHA256 ligado a `orden_id` (emitido en `CO-01` y propagado en `back_urls` de Mercado Pago) verificado con `hmac.compare_digest` (`403`) **antes** de acceder a la BD, impidiendo enumeración por ID secuencial. (5) **Envío automático post-commit idempotente y no bloqueante:** al concretar `pendiente -> pagado` (`CO-02`) se envía automáticamente al `Cliente.email` el PDF adjunto + enlace firmado de descarga; al concretar `-> reembolsado` (`CO-02` y `CO-05`) se envía el PDF adjunto con sello `ANULADO - REEMBOLSADO` + enlace firmado (retornando `comprobante_enviado: bool` en `CO-05`). El envío ocurre siempre **tras el `COMMIT`**, nunca duplica correos ante webhooks o reembolsos repetidos y una falla SMTP nunca revierte la transición ni devuelve `500`. (6) **Solo lectura y exclusión de `RN-17`:** ni la generación/descarga ni el reenvío manual mutan registros persistidos ni forman parte de la pila de Undo (`Ctrl+Z`). | `CO-01`, `CO-02`, `CO-05`, `CO-13`, [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py), [backend/app/main.py](../../backend/app/main.py). |

---

## 4. Especificación Complementaria (Requisitos No Funcionales y Técnicos)

Resume las restricciones operativas, de seguridad, rendimiento, automatización y calidad transversales a los casos de uso (FURPS+ según Larman):

| Área | Especificación | Referencia |
| :--- | :--- | :--- |
| **Rate Limiting (`slowapi`)** | El endpoint de creación de órdenes (`POST /api/ordenes`) aplica limitación de tasa por dirección IP de **5 solicitudes por minuto** mediante `slowapi` (`Limiter(key_func=get_remote_address)`), devolviendo `429 Too Many Requests` ante excesos para mitigar abusos y agotamiento artificial de reservas de stock. | [backend/app/main.py](../../backend/app/main.py). |
| **Seguridad y Validación HMAC** | Los webhooks de Mercado Pago exigen verificación criptográfica HMAC-SHA256 sobre `x-signature`, `x-request-id` y `data.id` con `MERCADOPAGO_WEBHOOK_SECRET` y tolerancia temporal opcional (`MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS`). Adicionalmente, `POST /api/ordenes` exige `Idempotency-Key` único y `PUBLIC_API_URL` HTTPS no local; las rutas administrativas validan `X-Admin-Token`. | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py), [backend/app/main.py](../../backend/app/main.py). |
| **Generación de Documentos PDF (`fpdf2`)** | Los documentos se generan dinámicamente en memoria con `fpdf2` (`FPDF` + `StreamingResponse` con `application/pdf` y `Content-Disposition: attachment`, sin almacenamiento temporal en disco): **Comprobante/Factura** en formato A4 estándar y **Etiqueta de Envío** en formato térmico `100 × 150 mm` con código de control `*ORDEN-{id}*`. | [backend/app/main.py](../../backend/app/main.py). |
| **Tareas Programadas (`APScheduler`)** | `AsyncIOScheduler` (iniciado en el arranque de FastAPI) ejecuta: (1) `liberar_ordenes_pendientes_expiradas` cada **5 minutos** (`max_instances=1`, `coalesce=True`, TTL `30 min`) usando hilo secundario (`asyncio.to_thread`) para no bloquear el *event loop*; y (2) `revision_diaria_stock` todos los días a las **08:00** con umbral estricto `< 5`. | [backend/app/main.py](../../backend/app/main.py). |
| **Notificaciones SMTP** | Los correos transaccionales HTML (nueva venta, stock bajo, stock agotado, reporte diario y comprobantes PDF adjuntos al Cliente en pago confirmado o reembolso `ANULADO - REEMBOLSADO` más reenvío manual) se despachan mediante `FastMail` (`STARTTLS` puerto `587` o `SSL`, con validación de certificados) estrictamente tras el `COMMIT`, garantizando respuestas HTTP rápidas hacia Mercado Pago (< 22 s) y tolerancia a fallos sin revertir operaciones financieras. | [backend/app/main.py](../../backend/app/main.py). |
| **Cobertura de Pruebas Automatizadas (`pytest`)** | Suite de **50 pruebas automatizadas** en verde (`backend/venv/bin/pytest`): validación de firma HMAC de webhooks (6 tests), endpoints de órdenes y cabeceras (5 tests), seguridad/reglas críticas sobre SQLite en memoria (23 tests: protección `X-Admin-Token`, `PUT` vs `DELETE` de productos, `/estado-pago` público mínimo, métricas con estado `enviado`, alertas de stock `< 5` / `== 0`, restitución atómica de stock al eliminar órdenes, gestión/restauración de categorías `CO-08`–`CO-10` y undo seguro de productos y envíos `CO-11`/`CO-12`/`RN-17`), y comprobantes PDF A4 + envío SMTP (`CO-01`/`CO-02`/`CO-05`/`CO-13`/`RN-18`, 16 tests: autenticación admin y HMAC cliente sin fuga de PII, `409` en `pendiente`/`cancelado`, sello `ANULADO - REEMBOLSADO`, inmutabilidad histórica de precios, propagación de `comprobante_token`, envío post-commit idempotente y resiliente en webhook y reembolso administrativo, y reenvío manual admin). | [backend/tests/test_webhook_signature.py](../../backend/tests/test_webhook_signature.py), [backend/tests/test_security_and_bugs.py](../../backend/tests/test_security_and_bugs.py), [backend/tests/test_comprobante_pdf.py](../../backend/tests/test_comprobante_pdf.py), [backend/test_ordenes.py](../../backend/test_ordenes.py). |

---

## 5. Deuda Técnica Pendiente

A continuación se documentan exclusivamente los puntos técnicos que permanecen abiertos en el estado actual del repositorio:

1. **Coexistencia de `APScheduler` con `verificar_stock.py`:** Aunque ambos aplican ya el mismo umbral estricto (`stock < 5`), coexisten dos mecanismos independientes de barrido periódico (`revision_diaria_stock` en [backend/app/main.py](../../backend/app/main.py) y el script standalone [backend/verificar_stock.py](../../backend/verificar_stock.py)). Conviene consolidarlos en una sola vía de ejecución para evitar alertas duplicadas en despliegues multi-worker.
2. **Acceso directo con `psycopg2` en endpoint paralelo `GET /api/pedidos/mis-pedidos`:** En [backend/app/main.py](../../backend/app/main.py) persiste `GET /api/pedidos/mis-pedidos` abriendo una conexión manual con `psycopg2` fuera de la sesión SQLAlchemy; duplica a `GET /api/ordenes`, omite `estado_envio` y `cliente`, no filtra por cliente autenticado y no es consumido por el frontend actual (conviene deprecarlo o reimplementarlo sobre SQLAlchemy con autenticación de cliente). *(Nota: `POST /api/ordenes/{orden_id}/reembolso` ya fue migrado a SQLAlchemy + `_restaurar_stock_items`.)*
3. **Migración de `@app.on_event("startup")` a `lifespan`:** El inicio del scheduler en [backend/app/main.py](../../backend/app/main.py) utiliza el decorador `@app.on_event("startup")`, marcado como deprecado en FastAPI. Conviene migrarlo a un manejador `lifespan` (`asynccontextmanager`) que además cierre ordenadamente el scheduler al detener la aplicación.
4. **Reemplazo de `datetime.utcnow()` por `datetime.now(datetime.UTC)`:** En `GET /api/metricas` ([backend/app/main.py](../../backend/app/main.py)) se utiliza `datetime.utcnow()`, deprecado en Python 3.13 y sin zona horaria (*naive*). Conviene reemplazarlo por `datetime.now(timezone.utc)` (o `datetime.now(datetime.UTC)`) para mantener consistencia con el resto del módulo.
5. **Sincronización manual entre `Orden.estado` y `Orden.estado_envio`:** Ambos estados se actualizan mediante endpoints independientes sin acoplamiento automático, lo que permite estados asimétricos transitorios (por ejemplo, `estado = pagado` con `estado_envio = Entregado`). Como mejora futura, conviene introducir reglas de sincronización controlada o validación cruzada entre el ciclo comercial y el ciclo logístico.
