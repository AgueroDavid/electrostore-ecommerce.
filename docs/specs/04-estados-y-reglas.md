# 04 — Diagramas de Estado, Reglas de Negocio y Deuda Técnica (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de máquinas de estado, invariantes de dominio y brechas identificadas respecto del código actual.

---

## 1. Diagrama de Transición de Estados — Ciclo Comercial (`Orden.estado`)

Refleja el ciclo de vida comercial de una `Orden` y su relación directa con los eventos de **Mercado Pago**, el **TTL de 30 minutos**, la gestión del **Administrador** y las operaciones de reserva/restitución de stock.

```mermaid
stateDiagram-v2
    [*] --> pendiente : Crear orden (reserva atómica de stock / TTL 30 min)

    pendiente --> pendiente : Webhook MP (pending / in_process / authorized) [conserva reserva]
    pendiente --> pagado : Webhook MP (approved, monto >= total) [sin volver a descontar stock]
    pendiente --> pagado : Admin actualiza estado manualmente
    pendiente --> cancelado : Webhook MP (rejected / cancelled / expired) [restituye stock]
    pendiente --> cancelado : Expiración TTL > 30 min (cron cada 5 min) [restituye stock]
    pendiente --> cancelado : Admin cancela manualmente [restituye stock]
    pendiente --> reembolsado : Webhook MP (refunded / charged_back) [restituye stock]

    pagado --> enviado : Admin marca como enviado
    pagado --> reembolsado : Admin ejecuta reembolso en MP [restituye stock y limpia estado_envio]
    pagado --> reembolsado : Webhook MP (refunded / charged_back) [restituye stock y limpia estado_envio]

    enviado --> entregado : Admin confirma entrega

    entregado --> [*]
    cancelado --> [*] : Eliminable físicamente por Admin
    reembolsado --> [*]
```

> **Nota sobre eliminación física:** Solo las órdenes en estado `pendiente` o `cancelado` pueden ser eliminadas físicamente por el Administrador (`DELETE /api/admin/ordenes/{orden_id}`).

---

## 2. Diagrama de Transición de Estados — Ciclo Logístico (`Orden.estado_envio`)

El seguimiento logístico depende estrictamente del estado comercial: el sistema solo permite asignar o modificar `estado_envio` cuando `Orden.estado` pertenece a `{"pagado", "enviado"}`. Si ocurre una cancelación o reembolso, `estado_envio` se reinicia a `null` (`Sin gestión logística`).

```mermaid
stateDiagram-v2
    [*] --> SinEstado : Orden creada (pendiente)

    state "Habilitado (Orden.estado en pagado / enviado)" as Habilitado {
        [*] --> Preparando : Admin inicia preparación

        Preparando --> ListoParaRetiro : Modalidad retiro_local
        Preparando --> Enviado : Modalidad envio_domicilio

        ListoParaRetiro --> Entregado : Cliente retira en local
        Enviado --> Entregado : Paquete entregado en domicilio
    }

    SinEstado --> Habilitado : Pago confirmado (Orden.estado = pagado)
    Habilitado --> SinEstado : Orden reembolsada (estado_envio = null)
    Habilitado --> [*] : Entrega completada (Orden.estado = entregado)
```

> **Aclaración de implementación:** En el backend (`PUT /api/admin/ordenes/{orden_id}/estado_envio`), los cuatro valores válidos (`Preparando`, `Listo para Retiro`, `Enviado`, `Entregado`) se aceptan libremente mientras `Orden.estado ∈ {"pagado", "enviado"}`; el diagrama modela el flujo operativo estándar por modalidad de entrega reflejado en [OrderStepper.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/components/OrderStepper.tsx#L8-L25) y [mis-pedidos/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/mis-pedidos/page.tsx#L140-L157).

---

## 3. Catálogo de Reglas de Negocio Invariantes

| ID | Categoría | Regla de Negocio Invariante | Respaldo en el Código |
| :--- | :--- | :--- | :--- |
| **RN-01** | Inventario | **Umbral oficial de stock bajo y agotado:** Un producto activo se considera en **stock bajo** cuando `0 < stock < 5` (`LOW_STOCK_THRESHOLD = 5`) y **agotado** cuando `stock == 0` (quedando oculto en el catálogo público sin cambiar `activo = False`). | [verificar_stock.py](file:///home/david/Documentos/ecommerce-project/backend/verificar_stock.py#L24-L35), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1871-L1890), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2348-L2352). |
| **RN-02** | Inventario | **No negatividad del inventario:** El `stock` de todo `Producto` debe ser siempre un entero mayor o igual a cero (`stock >= 0`). Ninguna actualización manual, importación o compra puede dejar stock negativo. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1043-L1044), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1196), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1409-L1419). |
| **RN-03** | Catálogo | **Borrado lógico (`activo`):** Eliminar un producto del catálogo (`DELETE /api/productos/{id}`) no borra su registro físico sino que establece `activo = False`. Las ediciones (`PUT /api/productos/{id}` y `PUT /api/admin/productos/{id}`) preservan `activo` salvo cambio explícito. Los endpoints públicos del catálogo nunca exponen productos inactivos y ocultan productos con `stock == 0` salvo consulta con `ver_todos=true`. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L346), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L864-L876), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1104-L1142). |
| **RN-04** | Inventario / Ventas | **Reserva atómica y compensación única:** El stock se descuenta atómicamente al crear la `Orden` (`POST /api/ordenes`) con bloqueo `FOR UPDATE` ordenado por ID de producto. Confirmar el pago (`approved`) nunca descuenta nuevamente; cancelar, expirar por TTL, rechazar pago o reembolsar restituye el stock exactamente una vez. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1255-L1308), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1387-L1427). |
| **RN-05** | Órdenes | **TTL de órdenes pendientes:** Toda orden en estado `pendiente` expira a los `30 minutos` (`ORDEN_PENDIENTE_TTL_MINUTOS = 30`). Tanto la preferencia en Mercado Pago como el barrido automático (cada `5 minutos`) aplican esta ventana para liberar stock retenido. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L81), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1681-L1684), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2409-L2460). |
| **RN-06** | Órdenes | **Restricción de eliminación física de órdenes:** Solo las órdenes en estado `pendiente` o `cancelado` pueden eliminarse físicamente (`DELETE /api/admin/ordenes/{orden_id}`). Toda orden pagada, enviada, entregada o reembolsada es inmutable frente a borrado. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L785-L787). |
| **RN-07** | Seguridad / Pagos | **Validación criptográfica HMAC del webhook:** Toda notificación de pago entrante debe presentar cabeceras `x-signature` y `x-request-id` válidas firmadas con `MERCADOPAGO_WEBHOOK_SECRET`, coincidir su `data.id` con el cuerpo, y ser verificada en origen contra la API de Mercado Pago. El retorno del navegador (`/api/mp/retorno/*`) nunca confirma pagos. | [webhook_signature.py](file:///home/david/Documentos/ecommerce-project/backend/app/security/webhook_signature.py#L15-L39), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1497-L1509), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1730-L1764). |
| **RN-08** | Pagos | **Integridad de monto y reembolso automático de pagos no aplicables:** Una orden solo pasa a `pagado` si `montoAbonado >= orden.total` y `orden.estado == "pendiente"`. Si Mercado Pago aprueba un pago insuficiente, duplicado con distinto `id_pago` o sobre una orden ya cancelada/inexistente, el sistema dispara automáticamente un reembolso en Mercado Pago. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1336-L1359), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1836-L1863). |
| **RN-09** | Seguridad / Checkout | **Idempotencia y Rate Limiting en checkout:** `POST /api/ordenes` exige cabecera obligatoria `Idempotency-Key` (única en BD) y restringe la tasa a un máximo de `5 solicitudes por minuto` por dirección IP. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1511-L1553). |
| **RN-10** | Ventas / Precios | **Autoridad de precios en el servidor e inmutabilidad histórica:** El cliente envía únicamente `producto_id` y `cantidad`. Los precios unitarios, el costo de envío y el total se calculan siempre en el servidor, congelándose en `ItemOrden.precio_unitario`. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L444-L450), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1418-L1429). |
| **RN-11** | Envíos | **Reglas de modalidad de entrega:** `retiro_local` tiene `costo_envio = 0` y no exige domicilio; `envio_domicilio` exige `direccion_envio` en JSON válido con `codigo_postal` obligatorio para cotizar la tarifa logística. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1372-L1386), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1573-L1587). |
| **RN-12** | Logística | **Dependencia comercial del estado logístico:** Solo las órdenes en estado `pagado` o `enviado` admiten actualización de `estado_envio`. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L763-L765). |
| **RN-13** | Catálogo | **Integridad de categorías e imágenes:** Los nombres de `Categoria` son únicos y no puede eliminarse una categoría con productos asociados. Las imágenes de producto solo aceptan extensiones `.jpg`, `.jpeg`, `.png`, `.webp` y `.gif`. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L537), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L809-L835). |
| **RN-14** | Seguridad / Privacidad | **Principio de exposición mínima en consulta pública de pago:** `GET /api/ordenes/{orden_id}/estado-pago` es accesible por el cliente final sin `X-Admin-Token` y devuelve únicamente `orden_id`, `estado` y `estado_envio` (sin exponer datos personales, direcciones ni montos). | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L657-L678). |

---

## 4. Especificación Complementaria (Requisitos No Funcionales y Técnicos)

Resume las restricciones operativas, de seguridad, rendimiento y automatización transversales a los casos de uso (FURPS+ según Larman):

| Área | Especificación | Referencia |
| :--- | :--- | :--- |
| **Rate Limiting** | El endpoint de creación de órdenes (`POST /api/ordenes`) aplica limitación de tasa por dirección IP de **5 solicitudes por minuto** mediante `SlowAPI` (`Limiter(key_func=get_remote_address)`), devolviendo `429 Too Many Requests` ante excesos para mitigar abusos y agotamiento artificial de reservas de stock. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L52), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1512). |
| **Seguridad y Validación HMAC** | Los webhooks de Mercado Pago exigen verificación criptográfica HMAC-SHA256 sobre `x-signature`, `x-request-id` y `data.id` con `MERCADOPAGO_WEBHOOK_SECRET` y tolerancia temporal opcional (`MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS`). Adicionalmente, `POST /api/ordenes` exige `Idempotency-Key` único y `PUBLIC_API_URL` HTTPS no local; todos los endpoints administrativos de escritura y métricas (`POST/PUT/DELETE` de productos y categorías, `POST /api/productos/importar`, `GET /api/metricas`, gestión de órdenes y reembolsos) validan `X-Admin-Token`. | [webhook_signature.py](file:///home/david/Documentos/ecommerce-project/backend/app/security/webhook_signature.py#L15-L39), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L59-L66), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1556-L1568). |
| **Generación de Documentos PDF** | Los documentos se generan dinámicamente en memoria (`FPDF` + `StreamingResponse` con `application/pdf` y `Content-Disposition: attachment`, sin almacenamiento temporal en disco): **Comprobante/Factura** en formato A4 estándar y **Etiqueta de Envío** en formato térmico `100 × 150 mm` con código de control `*ORDEN-{id}*`. | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2112-L2330). |
| **Tareas Programadas (Cron / Scheduler)** | `AsyncIOScheduler` (iniciado en el arranque de FastAPI) ejecuta: (1) `liberar_ordenes_pendientes_expiradas` cada **5 minutos** (`max_instances=1`, `coalesce=True`, TTL `30 min`) usando hilo secundario (`asyncio.to_thread`) para no bloquear el *event loop*; y (2) `revision_diaria_stock` todos los días a las **08:00** con umbral `< 5`. En paralelo existe el script cron externo [verificar_stock.py](file:///home/david/Documentos/ecommerce-project/backend/verificar_stock.py) (también con umbral `< 5`). | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2336-L2461), [verificar_stock.py](file:///home/david/Documentos/ecommerce-project/backend/verificar_stock.py#L1-L129). |
| **Notificaciones SMTP** | Los correos transaccionales HTML (nueva venta, stock bajo, stock agotado y reporte diario) se despachan mediante `FastMail` (`STARTTLS` puerto `587` o `SSL`, con validación de certificados) en `BackgroundTasks` tras el `COMMIT`, garantizando respuestas HTTP rápidas hacia Mercado Pago (< 22 s). | [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L74-L328), [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1866-L1918). |

---

## 5. Deuda Técnica y Bugs Detectados

### 5.1 Deuda técnica remanente (abierta)

#### DT-01 — Duplicación de ejecución periódica entre `APScheduler` y `verificar_stock.py`
- **Hallazgo:** Aunque el umbral ya fue unificado a `< 5` en ambos componentes, siguen coexistiendo dos mecanismos independientes de barrido periódico: `revision_diaria_stock` dentro de `APScheduler` ([main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2336-L2407)) y el script externo [verificar_stock.py](file:///home/david/Documentos/ecommerce-project/backend/verificar_stock.py). En despliegues multi-worker o si ambos se activan simultáneamente, pueden enviarse alertas duplicadas.
- **Acción recomendada:** Consolidar la verificación periódica en una única función de servicio invocada exclusivamente desde un cron externo o un worker dedicado.

#### DT-02 — Autenticación de cliente en `/mis-pedidos` y `/factura` y migración a JWT
- **Hallazgo:** Si bien `GET /api/ordenes/{orden_id}/estado-pago` ya es público con payload mínimo, los endpoints `GET /api/ordenes` ([main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L575-L583)) y `GET /api/ordenes/{orden_id}/factura` ([main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2112-L2117)) continúan requiriendo `X-Admin-Token` mientras son consumidos desde vistas orientadas al cliente ([mis-pedidos/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/mis-pedidos/page.tsx#L20-L59) y el botón de descarga de comprobante en [pago-exitoso/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/pago-exitoso/page.tsx#L73-L78)). Asimismo, la autenticación administrativa sigue basada en token estático (`# TODO` de migración a JWT).
- **Acción recomendada:** Implementar sesiones de cliente / JWT basado en roles para `/mis-pedidos` y tokens firmados de acceso temporal por orden para la descarga de facturas PDF.

#### DT-03 — Duplicidad y divergencia de `GET /api/pedidos/mis-pedidos`
- **Hallazgo:** `GET /api/pedidos/mis-pedidos` ([main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L586-L654)) duplica a `GET /api/ordenes` utilizando SQL crudo (`psycopg2`) en lugar de SQLAlchemy, devuelve todas las órdenes sin filtrar por cliente autenticado, omite `estado_envio` y `cliente`, y no es consumido por el frontend actual.
- **Acción recomendada:** Deprecar y eliminar el endpoint duplicado o reimplementarlo sobre SQLAlchemy con filtrado por cliente autenticado.

#### DT-04 — Migraciones de esquema manuales
- **Hallazgo:** El proyecto aplica parches DDL mediante `ALTER TABLE` manuales al arrancar [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L418-L438) y scripts aislados ([migracion.py](file:///home/david/Documentos/ecommerce-project/backend/migracion.py), [migracion_direccion.py](file:///home/david/Documentos/ecommerce-project/backend/migracion_direccion.py)), sin un historial versionado formal.
- **Acción recomendada:** Adoptar **Alembic** para migraciones versionadas y reproducibles.

---

### 5.2 Brechas y bugs resueltos (verificados con `pytest`)

| Ítem | Corrección aplicada | Verificación automatizada |
| :--- | :--- | :--- |
| **Decorador `PUT` en productos** | Se movió `@app.put("/api/admin/productos/{producto_id}")` a `actualizar_producto` y se habilitó la asignación de `activo`; `DELETE /api/productos/{producto_id}` conserva el borrado lógico (`activo = False`). | `TestProductosPutYDelete` en [test_security_and_bugs.py](file:///home/david/Documentos/ecommerce-project/backend/tests/test_security_and_bugs.py). |
| **Filtro de estado en `GET /api/metricas`** | Se reemplazó `"en camino"` por `"enviado"` en `estados_incluidos = ("pagado", "enviado", "entregado")`. | `TestMetricasEstadoEnviado` en [test_security_and_bugs.py](file:///home/david/Documentos/ecommerce-project/backend/tests/test_security_and_bugs.py). |
| **Protección `X-Admin-Token`** | Se protegió `POST /api/productos/importar`, `POST/DELETE/PUT /api/categorias*` y `GET /api/metricas` con `Depends(verificar_admin)` y se agregó el header faltante en [admin/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/admin/page.tsx#L272-L280). | `TestProteccionAdminToken` en [test_security_and_bugs.py](file:///home/david/Documentos/ecommerce-project/backend/tests/test_security_and_bugs.py). |
| **Acceso público seguro en `/estado-pago`** | `GET /api/ordenes/{orden_id}/estado-pago` pasó a ser público con respuesta mínima (`orden_id`, `estado`, `estado_envio`) y se eliminó el envío de `X-Admin-Token` desde [pago-exitoso/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/pago-exitoso/page.tsx#L35-L41). | `TestEstadoPagoPublico` en [test_security_and_bugs.py](file:///home/david/Documentos/ecommerce-project/backend/tests/test_security_and_bugs.py). |
| **Umbral de stock bajo y correo de agotado** | Se unificó `< LOW_STOCK_THRESHOLD` (`< 5`) en webhook, `revision_diaria_stock` y `verificar_stock.py`, y se corrigió el texto del correo de stock agotado para indicar ocultamiento en catálogo público sin cambiar `activo = False`. | `TestAlertasStockUmbral` en [test_security_and_bugs.py](file:///home/david/Documentos/ecommerce-project/backend/tests/test_security_and_bugs.py). |
