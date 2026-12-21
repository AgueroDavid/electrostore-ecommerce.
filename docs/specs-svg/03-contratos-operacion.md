# 03 — Contratos de Operación del Sistema (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Contratos de Operación formales según **Craig Larman** (*Applying UML and Patterns*).  
> **Propósito:** Especificar de forma declarativa (en tiempo pasado) el cambio exacto de estado sobre el Modelo de Dominio al ejecutarse las operaciones críticas del sistema, junto con sus garantías de concurrencia y propiedades **ACID**.

---

## Garantías Transaccionales (ACID) y Control de Concurrencia Transversal

Todas las operaciones que alteran el inventario (`Producto.stock`) o el ciclo de vida de una `Orden` cumplen las siguientes invariantes transaccionales:

1. **Atomicidad:** El descuento o la restitución de stock de todos los productos involucrados y el cambio o eliminación de la `Orden` ocurren dentro de una única transacción de base de datos (`BEGIN ... COMMIT`). Ante cualquier falla (ej. stock insuficiente en el último ítem o error de BD), se ejecuta `ROLLBACK` íntegro.
2. **Aislamiento y control de bloqueos:**
   - Al reservar o restituir inventario mediante el ORM (`crearOrden`, `procesarWebhookPago`, `liberarOrdenesExpiradas`, `actualizarEstadoOrden`, `eliminarOrden`), los registros de `Producto` se bloquean explícitamente con `SELECT ... FOR UPDATE`.
   - Para **prevenir interbloqueos (*deadlocks*)** entre compras, cancelaciones, eliminaciones o reembolsos concurrentes que comparten productos, el acceso y bloqueo de los productos ocurre siempre en **orden ascendente determinista por identificador de producto** (`ORDER BY Producto.id`).
   - Toda transición o eliminación de una `Orden` bloquea previamente la fila de la orden con `FOR UPDATE` y revalida su estado actual dentro de la transacción antes de mutarlo.
3. **Consistencia:** El stock de un producto nunca puede caer por debajo de `0`, los precios unitarios de `ItemOrden` provienen exclusivamente del servidor y las cantidades duplicadas del mismo producto en un mismo pedido se consolidan antes de validar stock.
4. **Durabilidad e Idempotencia:**
   - La creación de órdenes es idempotente mediante una clave única (`Idempotency-Key` con índice único parcial en BD).
   - El procesamiento de webhooks de pago y los reembolsos son idempotentes mediante verificación del estado actual y coincidencia de la referencia de cobro aplicada a la orden (columna técnica `Orden.id_pago`).

---

## CO-01: `crearOrden`

- **Operación:** `crearOrden(items, tipoEnvio, direccionEntrega, datosCliente, claveIdempotencia)`
- **Referencias cruzadas:** `CU-01` (Procesar Compra y Checkout)
- **Implementación de referencia:** `POST /api/ordenes` y `crear_orden_con_reserva` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. `items` contiene al menos un elemento y cada elemento tiene `cantidad > 0`.
2. `claveIdempotencia` es una cadena no vacía (hasta 100 caracteres) y el solicitante no ha superado el límite de tasa (`5/min`).
3. La pasarela de pagos (Mercado Pago) y la URL pública HTTPS de notificaciones están correctamente configuradas y disponibles.
4. Si no existe aún una orden previa asociada a `claveIdempotencia`:
   - Si `tipoEnvio == "envio_domicilio"`, `direccionEntrega` es válida, contiene `codigoPostal` no vacío y el servicio logístico (Andreani) está disponible para cotizar una tarifa válida (`>= 0`).
   - Todos los `Producto` referenciados existen, tienen `activo == verdadero` y cumplen `producto.stock >= cantidadTotalSolicitada` (consolidando duplicados en `items`).
5. Si ya existe una orden previa para `claveIdempotencia` sin enlace de pago generado, su `estadoComercial` es `"pendiente"`.

### Postcondiciones

#### Creación de instancias
- Si no existía una `Orden` para `claveIdempotencia`:
  - Se creó una instancia `o` de `Orden`.
  - Por cada producto único consolidado en `items`, se creó una instancia `io` de `ItemOrden`.
  - Se creó la instancia lógica `e` de `Envio` (compuesta en `o`) y la instancia lógica `p` de `Pago` (solicitud de cobro/preferencia en Mercado Pago con vencimiento `fechaCreacion + 30 min`).
  - Si `tipoEnvio == "envio_domicilio"`, se creó la instancia `d` de `DireccionEntrega` compuesta en `e`.
  - Si se suministró `datosCliente.email` y no existía un `Cliente` con ese correo, se creó una instancia `c` de `Cliente`.

#### Modificación de atributos
- En caso de creación nueva (dentro de la transacción ACID con `FOR UPDATE` ordenado por producto):
  - Para cada `Producto` `prod` incluido, se decrementó `prod.stock` en `cantidadConsolidada` (`prod.stock = prod.stock - cantidadConsolidada`), manteniéndose `prod.stock >= 0`.
  - Para cada `ItemOrden` `io`, se asignó `io.cantidad = cantidadConsolidada` y `io.precioUnitarioHistorico = prod.precio`.
  - Se inicializó `e.modalidad = tipoEnvio`, `e.costoEnvio = costoCotizado` (o `0` si `tipoEnvio == "retiro_local"`) y `e.estadoLogistico = nulo`; si `tipoEnvio == "envio_domicilio"`, se registraron también `e.proveedorLogistico = "Andreani"` y `e.plazoEstimadoDias` según la cotización obtenida.
  - Se estableció `o.estadoComercial = "pendiente"`, `o.fechaCreacion = instanteActual` y `o.montoTotal = SUM(io.cantidad * io.precioUnitarioHistorico) + e.costoEnvio`.
  - Si se creó `Cliente` `c`, se asignaron `c.nombre`, `c.email` y `c.telefono` a partir de `datosCliente`.
- Tras generarse la solicitud de cobro en Mercado Pago:
  - Se asignó `p.estadoPago = "pendiente"`, `p.moneda = "ARS"`, `p.fechaExpiracion = o.fechaCreacion + 30 min`, y se persistió el enlace de pago en la orden.
  - Se calculó y emitió el `comprobanteToken` (firma HMAC-SHA256 ligada a `o.id` con secreto del servidor, sin requerir columna adicional en BD), incluyéndolo en la respuesta del checkout y en las `back_urls` de retorno de Mercado Pago (`success` y `pending`, propagado en la redirección hacia `/pago-exitoso`) para habilitar posteriormente `CO-13` en el canal cliente.
- Si ya existía una orden para `claveIdempotencia` con enlace de pago vigente: no se modificó ningún atributo ni se volvió a descontar inventario, devolviendo igualmente el `comprobanteToken` correspondiente a esa orden.

#### Formación / Ruptura de asociaciones
- Se formó la composición `o` (1) `*--` (1..*) `io` (`Orden` contiene `ItemOrden`).
- Para cada `io`, se formó la asociación `io` `--` `prod` (`ItemOrden` referencia `Producto`).
- Si existió `Cliente` `c` (nuevo o existente), se formó la asociación `c` `--` `o` (`Cliente` realiza `Orden`).
- Se formó la composición `o` (1) `*--` (1) `e` (`Orden` se despacha mediante `Envio`) y la asociación `o` (1) `--` (1) `p` (`Orden` se liquida mediante `Pago`).
- Si aplicó envío a domicilio, se formó la composición `e` (1) `*--` (0..1) `d` (`Envio` entrega en `DireccionEntrega`).

### Garantías ACID y Concurrencia
- La validación de existencia, vigencia (`activo`), suficiencia de `stock`, descuento de inventario y persistencia de `Orden` + `ItemOrden` se ejecutan en una **única transacción atómica** con bloqueo pesimista `FOR UPDATE` ordenado ascendentemente por `Producto.id`.
- La creación de la solicitud de cobro en Mercado Pago ocurre fuera de la transacción de bloqueo de inventario para no retener locks de base de datos durante I/O de red. Si falla la comunicación o Mercado Pago rechaza la solicitud, la reserva persiste y puede reanudarse de forma idempotente con la misma `Idempotency-Key` o ser compensada automáticamente al expirar el TTL (`CO-03`).

---

## CO-02: `procesarWebhookPago`

- **Operación:** `procesarWebhookPago(pagoExternoId, firma, solicitudId)`
- **Referencias cruzadas:** `CU-02` (Confirmar o Rechazar Pago vía Webhook), `CU-07` (Monitorear y Alertar Stock Bajo y Agotado)
- **Implementación de referencia:** `POST /webhook/mercadopago`, `confirmar_orden_pagada` y `cancelar_orden_y_restaurar_stock` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El secreto de validación criptográfica de webhooks y las credenciales de acceso a Mercado Pago están configurados.
2. `firma` y `solicitudId` superan la verificación criptográfica HMAC y el identificador firmado coincide con `pagoExternoId`.
3. El servicio externo de Mercado Pago está disponible y `pagoExternoId` corresponde a un pago existente en la pasarela asociado a una referencia numérica de orden válida.

### Postcondiciones

#### Creación de instancias
- No se crearon instancias persistentes de dominio (ante una confirmación efectiva de pago `pendiente -> pagado`, únicamente se encolaron mensajes electrónicos efímeros de notificación de nueva venta, alertas reactivas de stock cuando correspondió y el correo al Cliente con su comprobante PDF adjunto; ante una transición efectiva a `reembolsado`, se encoló únicamente el correo al Cliente con el comprobante PDF adjunto llevando el sello `ANULADO - REEMBOLSADO`).

#### Modificación de atributos
Una vez verificado el estado oficial del pago contra Mercado Pago (respuesta exitosa) y dentro de una transacción atómica con `FOR UPDATE` sobre `Orden` `o`:

1. **Caso pago aprobado (`approved`):**
   - **Si `o` existía, `o.estadoComercial == "pendiente"` y `montoAbonado >= o.montoTotal`:**
     - Se actualizó `o.estadoComercial` a `"pagado"`.
     - Se actualizó `p.estadoPago` a `"aprobado"`, se registró `p.montoAbonado = montoAbonado` y se vinculó la referencia del pago confirmado a `o` (columna técnica `Orden.id_pago`).
     - No se volvió a descontar `Producto.stock` (el inventario ya había sido reservado en `CO-01`).
     - Se evaluó el stock remanente de cada `Producto` de `o` para despachar alertas reactivas en segundo plano: si `stock == 0` se encoló alerta de producto agotado (sin alterar `activo`); si `0 < stock < 5` se encoló alerta de stock bajo; si `stock >= 5` no se encoló alerta de stock. Además, se encoló la notificación de nueva venta vía SMTP hacia administración.
     - Si existía `Cliente` asociado a `o` con correo electrónico válido (`Cliente.email`), se encoló de forma post-commit y no bloqueante el envío SMTP al Cliente del comprobante PDF interno A4 adjunto (generado en memoria según `CO-13` / `RN-18`) junto con su enlace de descarga firmado con `comprobanteToken`.
   - **Si `o.estadoComercial == "pagado"` con la misma referencia de pago:**
     - No se modificó ningún atributo ni se reenviaron correos a administración ni al Cliente (procesamiento idempotente).
   - **Si `o` no existía, `o.estadoComercial != "pendiente"` (con una referencia de pago distinta) o `montoAbonado < o.montoTotal`:**
     - No se confirmó `o`; se solicitó automáticamente el reembolso de `pagoExternoId` en Mercado Pago.

2. **Caso pago rechazado, cancelado o expirado (`rejected`, `cancelled`, `expired`):**
   - **Si `o` existía, `o.estadoComercial == "pendiente"` y el evento correspondía al cobro de `o`:**
     - Para cada `Producto` `prod` presente en los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente), se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
     - Se actualizó `o.estadoComercial` a `"cancelado"`.
     - Se estableció `e.estadoLogistico = nulo`.
     - Se actualizó `p.estadoPago` al estado de rechazo/cancelación/expiración correspondiente.

3. **Caso pago reembolsado o con contracargo (`refunded`, `charged_back`):**
   - **Si `o` existía, `o.estadoComercial` ∈ `{"pendiente", "pagado"}` y el evento coincidía con la referencia de pago registrada:**
     - Para cada `Producto` `prod` presente en los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente), se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
     - Se actualizó `o.estadoComercial` a `"reembolsado"`.
     - Se estableció `e.estadoLogistico = nulo`.
     - Se actualizó `p.estadoPago` a `"reembolsado"`.
     - Únicamente al haberse concretado esta transición hacia `"reembolsado"` (no ante webhooks repetidos sobre una orden ya reembolsada), si existía `Cliente.email` válido, se encoló de forma post-commit y no bloqueante el envío SMTP al Cliente del comprobante PDF adjunto llevando el sello `ANULADO - REEMBOLSADO` junto con su enlace de descarga firmado con `comprobanteToken`.

4. **Caso pago aún en curso (`pending`, `in_process`, `authorized`):**
   - No se modificó ningún atributo; `o` permaneció en `"pendiente"` conservando la reserva de stock.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación estructural (las líneas de pedido y el cliente permanecieron intactos para auditoría).

### Garantías ACID y Concurrencia
- Si la consulta a Mercado Pago falla o devuelve un estado distinto de `200`, no se modifica ningún dato de dominio y el sistema retorna error temporal (`503`) para permitir el reintento del webhook.
- El bloqueo `FOR UPDATE` sobre `Orden` serializa webhooks duplicados o concurrentes y una ejecución simultánea de `liberarOrdenesExpiradas` (`CO-03`), impidiendo confirmaciones y cancelaciones simultáneas o restituciones duplicadas de stock.
- Todas las notificaciones SMTP en segundo plano (venta a administración, alertas reactivas de stock, comprobante PDF normal al Cliente en `pendiente -> pagado` y comprobante PDF con sello `ANULADO - REEMBOLSADO` en `-> reembolsado`) se despachan **estrictamente tras confirmarse el `COMMIT` de una transición efectiva** (garantizando idempotencia frente a notificaciones duplicadas). Un fallo del servidor SMTP o la ausencia de correo en `Cliente` se registra en logs pero nunca revierte la transición ni hace fallar la respuesta hacia Mercado Pago.

---

## CO-03: `liberarOrdenesExpiradas`

- **Operación:** `liberarOrdenesExpiradas(instanteActual)`
- **Referencias cruzadas:** `CU-03` (Liberar Órdenes Pendientes Expiradas)
- **Implementación de referencia:** `_liberar_ordenes_pendientes_expiradas` y `cancelar_orden_y_restaurar_stock` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. No existe otra instancia simultánea de esta tarea en ejecución (`max_instances=1`).
2. El tiempo de vida máximo para órdenes pendientes está configurado (`ORDEN_PENDIENTE_TTL_MINUTOS = 30`).

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- Sea `corte = instanteActual - 30 minutos`.
- Para toda `Orden` `o` que cumplía `o.estadoComercial == "pendiente"` y `o.fechaCreacion < corte` (revalidado bajo bloqueo `FOR UPDATE`):
  - Para cada `Producto` `prod` referenciado por los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente), se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
  - Se actualizó `o.estadoComercial` a `"cancelado"`.
  - Se estableció `e.estadoLogistico = nulo`.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- Cada orden expirada se compensa en una **transacción atómica independiente**, evitando que una falla aislada revierta las compensaciones exitosas de otras órdenes.
- Al adquirir `FOR UPDATE` sobre cada `Orden` y revalidar `o.estadoComercial == "pendiente"`, si un webhook de pago (`CO-02`) confirmó la orden instantes antes, la liberación se omite sin riesgo de sobre-restitución de stock.

---

## CO-04: `actualizarEstadoOrden`

- **Operación:** `actualizarEstadoOrden(ordenId, nuevoEstado)`
- **Referencias cruzadas:** `CU-05` (Gestionar Órdenes, Logística y Comprobantes PDF)
- **Implementación de referencia:** `PUT /api/admin/ordenes/{orden_id}/estado` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. `nuevoEstado` pertenece al conjunto `{"pagado", "enviado", "entregado", "cancelado"}`.
3. Existe una `Orden` `o` con identificador `ordenId`.
4. La transición `(o.estadoComercial -> nuevoEstado)` pertenece estrictamente al conjunto permitido:
   - `pendiente -> pagado`
   - `pendiente -> cancelado`
   - `pagado -> enviado`
   - `enviado -> entregado`

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- **Si `nuevoEstado == "cancelado"` (desde `"pendiente"`):**
  - Para cada `Producto` `prod` referenciado en los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente), se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
  - Se actualizó `o.estadoComercial` a `"cancelado"`.
  - Se estableció `e.estadoLogistico = nulo`.
- **Para el resto de transiciones válidas (`"pagado"`, `"enviado"`, `"entregado"`):**
  - Se actualizó `o.estadoComercial` a `nuevoEstado`.
  - No se modificó el stock de ningún producto.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- Se ejecuta en una única transacción atómica con `FOR UPDATE` sobre `Orden` (y sobre los `Producto` ordenados ascendentemente por identificador en caso de cancelación), evitando transiciones inválidas concurrentes o restitución duplicada de stock.

> **Nota complementaria (`actualizarEstadoEnvio`):** La operación hermana `PUT /api/admin/ordenes/{orden_id}/estado_envio` requiere `o.estadoComercial ∈ {"pagado", "enviado"}` y `nuevoEstadoEnvio ∈ {"Preparando", "Listo para Retiro", "Enviado", "Entregado"}`, actualizando exclusivamente `e.estadoLogistico` bajo bloqueo `FOR UPDATE`.

---

## CO-05: `procesarReembolso` (`reembolsarOrden`)

- **Operación:** `procesarReembolso(ordenId)`
- **Referencias cruzadas:** `CU-06` (Procesar Reembolso), `CO-13` y `RN-18` (Comprobante PDF con sello `ANULADO - REEMBOLSADO`)
- **Implementación de referencia:** `POST /api/ordenes/{orden_id}/reembolso` (`reembolsar_orden`) en [backend/app/main.py](../../backend/app/main.py) y [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. Existe una `Orden` `o` con identificador `ordenId` y cuenta con un cobro registrado y confirmado en la pasarela de pagos (columna técnica `Orden.id_pago` no nula).
3. `o.estadoComercial == "pagado"` (o bien ya se encuentra en `"reembolsado"` para respuesta idempotente).
4. El servicio de reembolsos de Mercado Pago está disponible y el cobro asociado a `o` es elegible para reembolso total en la pasarela.

### Postcondiciones

#### Creación de instancias
- No se crearon instancias persistentes en el dominio local (se registró el reembolso total del cobro en Mercado Pago y, si la transición `pagado -> reembolsado` se concretó y existía `Cliente.email`, se generó en memoria el mensaje electrónico efímero con el comprobante PDF adjunto llevando el sello `ANULADO - REEMBOLSADO`).

#### Modificación de atributos
- **Si `o.estadoComercial == "pagado"` y Mercado Pago aceptó el reembolso (`200`/`201`):**
  - Para cada `Producto` `prod` agrupado desde los `ItemOrden` de `o`, se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
  - Se actualizó `o.estadoComercial` a `"reembolsado"`.
  - Se estableció `e.estadoLogistico = nulo`.
  - Se actualizó `p.estadoPago` a `"reembolsado"`.
  - Tras confirmarse el `COMMIT` de la transacción, se intentó de forma no bloqueante el envío SMTP al `Cliente.email` (cuando exista) del comprobante PDF adjunto llevando el sello `ANULADO - REEMBOLSADO` junto con su enlace de descarga firmado con `comprobanteToken`, devolviendo en la respuesta `comprobante_enviado: bool` (`true` si el envío se realizó con éxito; `false` si el cliente carece de correo o ocurrió un error SMTP).
- **Si `o.estadoComercial` ya era `"reembolsado"`:**
  - No se modificó ningún atributo, no se volvió a invocar a Mercado Pago, no se volvió a sumar inventario ni se reenvió correo automáticamente, devolviendo respuesta idempotente con `comprobante_enviado: false`.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- **Trade-off deliberado de bloqueo sobre `Orden`:** La transacción mantiene el bloqueo exclusivo `SELECT ... FOR UPDATE` sobre `Orden` durante la llamada HTTP síncrona a la API de reembolsos de Mercado Pago (`mp_sdk.refund().create`). Aunque retener un lock de base de datos durante I/O de red suele evitarse en rutas de alto tráfico, este trade-off se justifica por la baja concurrencia administrativa de los reembolsos y garantiza estrictamente que dos solicitudes simultáneas no dupliquen el reembolso ni la restitución de stock, ni que la orden avance a `"enviado"` mientras se procesa la devolución.
- **Restitución determinista de inventario:** En la implementación actual (`reembolsar_orden` vía SQLAlchemy + `_restaurar_stock_items`), las cantidades se consolidan por producto y se bloquean explícitamente con `SELECT ... FROM productos ... ORDER BY id FOR UPDATE` antes de sumar stock, previniendo *deadlocks* y *lost updates* con la misma garantía que `CO-01`, `CO-02`, `CO-03`, `CO-04` y `CO-07`.
- **Aislamiento del envío SMTP post-commit:** El envío por correo del comprobante `ANULADO - REEMBOLSADO` se ejecuta estrictamente **después del `COMMIT` y fuera de cualquier bloqueo de base de datos**. Si falla SMTP o el cliente no tiene correo electrónico registrado, el error se captura y registra devolviendo respuesta exitosa (`200`) con `comprobante_enviado: false`: un error SMTP **nunca revierte el reembolso ni devuelve error `500`**.
- Si Mercado Pago rechaza el reembolso o ocurre una falla de red antes del `COMMIT`, se ejecuta `ROLLBACK` dejando intactos tanto `o.estadoComercial` como `Producto.stock`.

---

## CO-06: `verificarStockBajo`

- **Operación:** `verificarStockBajo(umbralMinimo)` *(barrido global periódico con `umbralMinimo = 5`)*
- **Referencias cruzadas:** `CU-07` (Monitorear y Alertar Stock Bajo y Agotado)
- **Implementación de referencia:** [backend/verificar_stock.py](../../backend/verificar_stock.py) y `revision_diaria_stock` en [backend/app/main.py](../../backend/app/main.py).

> **Alcance del contrato:** Este contrato especifica el **barrido global periódico** sobre todo el catálogo activo (diario a las 08:00 en `APScheduler` o ejecutado mediante el script externo `verificar_stock.py`), a diferencia de la **evaluación reactiva por orden** que dispara alertas individuales en tiempo real dentro de `CO-02` (`procesarWebhookPago`).

### Precondiciones
1. `umbralMinimo` es un entero no negativo (regla oficial: `5`).
2. Existen credenciales SMTP válidas y una dirección destinataria configurada para alertas.

### Postcondiciones

#### Creación de instancias
- No se crearon instancias persistentes en base de datos.
- Si existió al menos un `Producto` con `activo == verdadero` y `stock < umbralMinimo` (`0 <= stock < 5`), se generó y transmitió un correo consolidado al destinatario configurado (incluyendo tanto productos con stock bajo `1..4` como productos agotados con `stock == 0`, destacados visualmente como críticos).

#### Modificación de atributos
- No se modificó ningún atributo persistido (operación estrictamente de solo lectura; no altera `Producto.activo` ni `Producto.stock`).

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- Opera bajo lectura consistente (sesión de solo lectura). Al no modificar filas ni requerir bloqueos de escritura, no interfiere ni provoca contención con las transacciones concurrentes de compra (`CO-01`) o compensación (`CO-02`, `CO-03`, `CO-05`, `CO-07`).

---

## CO-07: `eliminarOrden`

- **Operación:** `eliminarOrden(ordenId)`
- **Referencias cruzadas:** `CU-05` (Gestionar Órdenes, Logística y Comprobantes PDF — Subflujo E)
- **Implementación de referencia:** `DELETE /api/admin/ordenes/{orden_id}` (`eliminar_orden` y `_restaurar_stock_items`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. Existe una `Orden` `o` con identificador `ordenId`.
3. `o.estadoComercial` pertenece estrictamente al conjunto `{"pendiente", "cancelado"}` (las órdenes en estado `"pagado"`, `"enviado"`, `"entregado"` o `"reembolsado"` no son eliminables).

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- **Si `o.estadoComercial` era `"pendiente"`:**
  - Para cada `Producto` `prod` referenciado por los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente), se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`, restituyendo exactamente las existencias reservadas antes del borrado.
- **Si `o.estadoComercial` era `"cancelado"`:**
  - No se modificó `Producto.stock` de ningún producto (el inventario ya había sido restituido al cancelarse, evitando una doble restitución).

#### Destrucción de instancias
- Se destruyó la instancia `o` de `Orden`.
- Se destruyeron en cascada todas las instancias `io` de `ItemOrden` pertenecientes a `o`.
- Se destruyó la instancia lógica `e` de `Envio` asociada por composición a `o` y, si existía (`tipoEnvio == "envio_domicilio"`), la instancia `d` de `DireccionEntrega` compuesta en `e`.

#### Formación / Ruptura de asociaciones
- Se rompieron las composiciones `o` `*--` `io` (`Orden` contiene `ItemOrden`), `o` `*--` `e` (`Orden` se despacha mediante `Envio`) y, si existía, `e` `*--` `d` (`Envio` entrega en `DireccionEntrega`).
- Se rompieron las asociaciones `io` `--` `prod` (`ItemOrden` referencia `Producto`), `o` `--` `p` (`Orden` se liquida mediante `Pago`) y, si `o` tenía un cliente vinculado, `c` `--` `o` (`Cliente` realiza `Orden`), conservándose intactas las instancias de `Producto` y `Cliente`.

### Garantías ACID y Concurrencia
- Toda la operación se ejecuta dentro de una **única transacción atómica** con bloqueo pesimista `SELECT ... FOR UPDATE` sobre `Orden` (cargando sus `items`) y, únicamente cuando `o.estadoComercial == "pendiente"`, bloqueo `FOR UPDATE` en orden ascendente por `Producto.id` mediante `_restaurar_stock_items` antes de invocar `db.delete(orden)`.
- Si un webhook (`CO-02`) o el cron de expiración (`CO-03`) compite concurrentemente sobre la misma orden, el bloqueo `FOR UPDATE` serializa las operaciones: si la orden pasó a `"pagado"`, la eliminación se rechaza (`400`) preservando orden e inventario; si pasó a `"cancelado"`, la eliminación procede sin volver a sumar stock.

---

## CO-08: `renombrarCategoria`

- **Operación:** `renombrarCategoria(categoriaId, nuevoNombre)`
- **Referencias cruzadas:** `CU-04` (Gestionar Catálogo e Importación Masiva — Subflujo E)
- **Implementación de referencia:** `PUT /api/categorias/{categoria_id}` (`renombrar_categoria`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. Existe una `Categoria` `cat` con identificador `categoriaId`.
3. El nombre normalizado (`nuevoNombreNormalizado = trim(nuevoNombre)`) no es vacío (`longitud >= 1`) ni coincide con el nombre reservado `"General"` (sin distinguir mayúsculas ni minúsculas).
4. No existe ninguna otra instancia `otra` de `Categoria` (`otra.id != cat.id`) cuyo nombre normalizado coincida sin distinguir mayúsculas ni minúsculas (`lower(trim(otra.nombre)) == lower(nuevoNombreNormalizado)`). Renombrar `cat` modificando únicamente su capitalización (por ejemplo, `"cables"` a `"Cables"`) está permitido.

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- Se actualizó `cat.nombre = nuevoNombreNormalizado`.
- Se preservó inalterado `cat.orden`.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación (todos los `Producto` asociados a `cat` conservaron su vínculo y pasaron a reflejar el nuevo nombre de categoría).

### Garantías ACID y Concurrencia
- La operación se ejecuta dentro de una **única transacción atómica** con bloqueo pesimista `SELECT ... FOR UPDATE` sobre la fila de `Categoria` objetivo antes de validar unicidad *case-insensitive* y persistir el cambio.
- En caso de condición de carrera con otra creación o renombrado simultáneo hacia el mismo nombre normalizado, la restricción de unicidad en base de datos provoca `ROLLBACK` íntegro y respuesta de conflicto (`409`), preservando el nombre anterior.

---

## CO-09: `eliminarCategoria`

- **Operación:** `eliminarCategoria(categoriaId)`
- **Referencias cruzadas:** `CU-04` (Gestionar Catálogo e Importación Masiva — Subflujo E)
- **Implementación de referencia:** `DELETE /api/categorias/{categoria_id}` (`eliminar_categoria`, devolviendo snapshot de compensación: `id`, `nombre`, `orden`, `productos_desvinculados` y `productos_desvinculados_ids`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. Existe una `Categoria` `cat` con identificador `categoriaId`.

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia persistente.
- Se generó y devolvió el snapshot de compensación en memoria de respuesta conteniendo `id`, `nombre`, `orden`, `productos_desvinculados` y la lista ordenada `productos_desvinculados_ids` con los identificadores de todos los productos desvinculados (habilitando una eventual compensación vía `CO-10`).

#### Modificación de atributos
- No se modificaron el `stock`, el `precio` ni el estado de vigencia (`activo`) de ningún `Producto`.
- A nivel de persistencia, todos los `Producto` asociados a `cat` (tanto activos como inactivos por borrado lógico) quedaron desvinculados (`categoria_id = NULL`), pasando a resolverse automáticamente bajo la categoría por defecto `"General"`.

#### Destrucción de instancias
- Se destruyó la instancia `cat` de `Categoria`.

#### Formación / Ruptura de asociaciones
- Para todo `Producto` `prod` (activo o inactivo) previamente agrupado por `cat`, se rompió la asociación `cat` `--` `prod` (`Categoria` agrupa `Producto`), conservándose intactas las instancias de `Producto`, `ImagenProducto` e `ItemOrden`.

### Garantías ACID y Concurrencia
- La desvinculación masiva de productos asociados (`UPDATE productos SET categoria_id = NULL WHERE categoria_id = :categoria_id`) y la eliminación física de la categoría (`DELETE FROM categorias WHERE id = :categoria_id`) se ejecutan dentro de una **única transacción atómica** bajo bloqueo `SELECT ... FOR UPDATE` sobre la fila de `Categoria`.
- El bloqueo serializa la eliminación frente a operaciones concurrentes de renombrado (`CO-08`) o asignación de categoría en productos; ante cualquier error técnico se aplica `ROLLBACK` íntegro preservando la categoría y sus vínculos.

---

## CO-10: `restaurarCategoria`

- **Operación:** `restaurarCategoria(nombre, orden, productoIds)`
- **Referencias cruzadas:** `CU-04` (Gestionar Catálogo e Importación Masiva — Subflujo E, acción Deshacer)
- **Implementación de referencia:** `POST /api/categorias/restaurar` (`restaurar_categoria`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. El nombre normalizado (`nombreNormalizado = trim(nombre)`) cumple `RN-16`: no es vacío (`longitud >= 1`) y es distinto del nombre reservado `"General"` (sin distinguir mayúsculas ni minúsculas).
3. No existe actualmente ninguna `Categoria` `otra` tal que `lower(trim(otra.nombre)) == lower(nombreNormalizado)` (en caso contrario se rechaza con conflicto `409`).
4. `orden` es un entero no negativo (si se omite, se asigna la siguiente posición disponible) y `productoIds` es una lista de identificadores enteros (posiblemente vacía).

### Postcondiciones

#### Creación de instancias
- Se creó una nueva instancia `cat` de `Categoria` con `cat.nombre = nombreNormalizado` y `cat.orden = orden`.

#### Modificación de atributos
- No se modificaron el `stock`, el `precio` ni el estado de vigencia (`activo`) de ningún `Producto`.
- Para cada `Producto` `prod` cuyo identificador figura en `productoIds` (sin duplicados) y cuya categoría actual sigue siendo `NULL` (`"General"`), se estableció `prod.categoria_id = cat.id` (reasociación no destructiva).
- Todo `Producto` en `productoIds` que haya sido eliminado físicamente o ya reasignado manualmente a otra categoría (`prod.categoria_id IS NOT NULL`) se omitió sin sobrescribir su categoría actual.
- Se devolvió la categoría restaurada junto con los contadores `productos_restaurados` y `productos_omitidos`.

#### Formación / Ruptura de asociaciones
- Se formó la asociación `cat` `--` `prod` (`Categoria` agrupa `Producto`) únicamente para los `Producto` de `productoIds` que permanecían sin categoría (`categoria_id IS NULL`).

### Garantías ACID y Concurrencia
- Toda la recreación de la categoría y la reasociación selectiva de productos se ejecutan dentro de una **única transacción atómica**:
  1. Se valida unicidad *case-insensitive* (`LOWER(TRIM(nombre))`) y se inserta `cat` (ejecutando `flush()` para obtener `cat.id`; ante colisión concurrente `IntegrityError`, se aplica `ROLLBACK` y se responde `409`).
  2. Si `productoIds` no está vacío, se bloquean los productos candidatos mediante `SELECT ... FROM productos WHERE id IN (:ids) ORDER BY id ASC FOR UPDATE` (orden ascendente determinista para prevenir *deadlocks*), actualizando exclusivamente aquellos donde `categoria_id IS NULL`.
  3. Se confirma la transacción (`COMMIT`) devolviendo `cat`, `productos_restaurados` y `productos_omitidos`. Ante cualquier fallo se realiza `ROLLBACK` íntegro sin dejar categorías huérfanas ni reasociaciones parciales.

---

## CO-11: `revertirCambioProducto`

- **Operación:** `revertirCambioProducto(productoId, atributosAnteriores, stockDelta)`
- **Referencias cruzadas:** `CU-04` (Gestionar Catálogo e Importación Masiva — Subflujo G, acción Deshacer)
- **Implementación de referencia:** `POST /api/admin/productos/{producto_id}/revertir` (`revertir_cambio_producto`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. Existe un `Producto` `prod` con identificador `productoId`.
3. Si `atributosAnteriores` incluye `nombre`, su valor recortado no es vacío; si incluye `precio`, satisface `precio >= 0`.
4. Si `stockDelta` es informado (entero positivo, negativo o cero; `stockDelta = stockAnterior - stockNuevo`), el stock resultante bajo bloqueo exclusivo satisface `prod.stock + stockDelta >= 0` (`RN-02`). Si `prod.stock + stockDelta < 0` debido a ventas concurrentes, la operación se rechaza con conflicto (`409 Conflict`).

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- **Compensación de inventario por delta:** Si `stockDelta != 0`, se actualizó `prod.stock = prod.stock + stockDelta` (nunca mediante sobrescritura absoluta del valor anterior), preservando íntegramente las ventas, reservas o restituciones ocurridas entre la edición original y el deshacer.
- **Restauración de vigencia (deshacer baja lógica):** Si `atributosAnteriores` incluye `activo`, se actualizó `prod.activo = atributosAnteriores.activo` (reactivando un producto dado de baja lógica cuando `activo = verdadero`).
- **Restauración de atributos de negocio:** Para cada campo provisto en `atributosAnteriores` (detectado explícitamente vía `model_fields_set`: `nombre`, `precio`, `descripcion`, `marca`, `envio_gratis`, `cuotas_sin_interes`, `alicuota_iva`, `especificaciones_tecnicas`), se validó y restauró su valor anterior en `prod`.
- **Resolución defensiva de categoría previa:** Si `atributosAnteriores` solicita restaurar una categoría (`actualizarCategoria = verdadero`):
  - Si `categoriaIdAnterior` es `NULL` o corresponde a una `Categoria` existente `cat`, se actualizó `prod.categoria_id = categoriaIdAnterior` (`categoria_omitida = falso`).
  - Si `categoriaIdAnterior` ya no existe (categoría eliminada en el ínterin), se conservó `prod.categoria_id = NULL` (`"General"`) y se informó `categoria_omitida = verdadero`.
- No se recuperaron archivos de `ImagenProducto` que hubieran sido eliminados físicamente del almacenamiento en la edición original.

#### Formación / Ruptura de asociaciones
- Si cambió `prod.categoria_id`, se rompió la asociación `Categoria -- prod` anterior (si existía) y se formó la asociación con la `Categoria` previa (si seguía vigente).

### Garantías ACID y Concurrencia
- Toda la reversión se ejecuta en una **única transacción atómica** con bloqueo pesimista `SELECT ... FROM productos WHERE id = :producto_id FOR UPDATE`, serializándola frente a `crearOrden` (`CO-01`), compensaciones (`CO-02`, `CO-03`, `CO-05`, `CO-07`) y ediciones concurrentes.
- Si `prod.stock + stockDelta < 0`, la transacción aborta (`ROLLBACK`) y devuelve `409 Conflict` sin modificar `stock` ni ningún otro atributo del producto.

---

## CO-12: `revertirEstadoEnvio`

- **Operación:** `revertirEstadoEnvio(ordenId, estadoEnvioAnterior, estadoEnvioEsperado)`
- **Referencias cruzadas:** `CU-05` (Gestionar Órdenes, Logística y Comprobantes PDF — Subflujo B, acción Deshacer)
- **Implementación de referencia:** `POST /api/admin/ordenes/{orden_id}/revertir-estado-envio` (`revertir_estado_envio`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. Existe una `Orden` `o` con identificador `ordenId`.
3. `o.estadoComercial` pertenece al conjunto `{"pagado", "enviado"}` (`RN-12`); si la orden pasó a `"entregado"`, `"reembolsado"` o `"cancelado"`, la reversión se rechaza con conflicto (`409 Conflict`).
4. `estadoEnvioAnterior` es `NULL` o pertenece al conjunto válido `{"Preparando", "Listo para Retiro", "Enviado", "Entregado"}`.
5. Si se informa `estadoEnvioEsperado`, el estado logístico actual bajo bloqueo coincide exactamente (`o.estadoEnvio == estadoEnvioEsperado`); si otro operador o proceso ya lo modificó concurrentemente, la operación se rechaza con conflicto (`409 Conflict`).

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia.

#### Modificación de atributos
- Se restauró `o.estadoEnvio = estadoEnvioAnterior`.
- Se preservaron inalterados `o.estadoComercial`, `Pago`, `ItemOrden` y `Producto.stock`.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- La validación de `o.estadoComercial`, la comprobación optimista contra `estadoEnvioEsperado` y la restauración de `o.estadoEnvio` se ejecutan dentro de una **única transacción atómica** con `SELECT ... FROM ordenes WHERE id = :orden_id FOR UPDATE`, previniendo carreras frente a reembolsos (`CO-05`), webhooks (`CO-02`) o cambios logísticos concurrentes.

---

## CO-13: `generarComprobantePDF`

- **Operación:** `generarComprobantePDF(ordenId, canal, credencial)`
- **Referencias cruzadas:** `CU-01` (Procesar Compra y Checkout — paso 12), `CU-02` (Confirmar o Rechazar Pago vía Webhook), `CU-05` (Gestionar Órdenes, Logística y Comprobantes PDF — Subflujo C) y `CU-06` (Procesar Reembolso)
- **Implementación actual:**
  - Canal Administrador (descarga): `GET /api/admin/ordenes/{orden_id}/comprobante.pdf` (autenticado vía `X-Admin-Token`)
  - Canal Cliente (descarga): `GET /api/ordenes/{orden_id}/comprobante.pdf?token={token}` (autenticado vía firma HMAC-SHA256 con `hmac.compare_digest`)
  - Canal Administrador (reenvío manual por correo): `POST /api/admin/ordenes/{orden_id}/reenviar-comprobante` (autenticado vía `X-Admin-Token`)
  - Módulos: [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) y [backend/app/main.py](../../backend/app/main.py) *(unifica además el alias legado `GET /api/ordenes/{orden_id}/factura`)*.

### Precondiciones
1. `canal` pertenece al conjunto `{"admin", "cliente", "admin_reenvio"}`.
2. **Autorización previa a cualquier consulta de datos personales (PII):**
   - Si `canal ∈ {"admin", "admin_reenvio"}`: `credencial` corresponde a un `X-Admin-Token` válido (`401 Unauthorized` si está ausente o no coincide).
   - Si `canal == "cliente"`: `credencial` es un `token` no vacío cuya firma HMAC-SHA256 calculada sobre `ordenId` con el secreto del servidor coincide en tiempo constante (`hmac.compare_digest`) (`403 Forbidden` si está ausente o es inválido, sin revelar existencia de la orden ni PII).
3. Existe una `Orden` `o` con identificador `ordenId` (`404 Not Found` si no existe).
4. `o.estadoComercial` pertenece al conjunto `{"pagado", "enviado", "entregado", "reembolsado"}` (`409 Conflict` si `o.estadoComercial ∈ {"pendiente", "cancelado"}`).
5. Si `canal == "admin_reenvio"`: la orden tiene un `Cliente` asociado con dirección de correo electrónico no vacía (`Cliente.email`) (`400 Bad Request` si no posee destinatario) y el servicio SMTP está disponible para despachar el mensaje (`502`/`503` si falla la entrega explícita).

### Postcondiciones

#### Creación de instancias
- No se creó ninguna instancia persistente en base de datos.
- Se generó dinámicamente en memoria con `fpdf2` un documento binario PDF A4 conteniendo:
  - Encabezado de **ElectroStore**, numeración derivada (`CMP-{ordenId:06d}`), fecha de compra/emisión, estado comercial y referencia de pago confirmada (`id_pago` cuando exista).
  - Leyenda obligatoria visible: *"Documento interno no válido como factura fiscal"*.
  - Sello prominente de anulación (`ANULADO - REEMBOLSADO`) cuando `o.estadoComercial == "reembolsado"`.
  - Tarjetas paralelas de igual altura con datos del comprador (`Cliente.nombre`, `Cliente.email`, `Cliente.telefono` cuando exista) y datos de entrega (`Retiro en local` o dirección formateada a partir de `Orden.direccion_envio`).
  - Tabla de líneas de `ItemOrden` (sin fila duplicada de costo de envío) con cantidad, `ItemOrden.precio_unitario` histórico congelado y subtotal por ítem, seguida del bloque de totales (`Subtotal productos`, `Costo de envío`, `TOTAL ABONADO (ARS)`), todos formateados en moneda argentina con punto de miles y coma decimal (`$ 1.234,56`).
  - Recuadro informativo de **Régimen de Transparencia Fiscal al Consumidor (Ley 27.743)** con `Subtotal sin Impuestos Nacionales` (calculado por ítem según `Producto.alicuota_iva`, o `21,0%` por defecto) e `IVA contenido estimado` (`max(0, subtotal_productos - subtotal_sin_impuestos)`), en formato ARS.
- **Si `canal ∈ {"admin", "cliente"}`:** se entregó el PDF como respuesta descargable (`Content-Type: application/pdf`, `Content-Disposition: attachment; filename="comprobante_orden_{ordenId}.pdf"`, `Cache-Control: no-store`).
- **Si `canal == "admin_reenvio"`:** se generó y transmitió mediante SMTP un correo electrónico efímero dirigido a `Cliente.email` adjuntando `comprobante_orden_{ordenId}.pdf` (con sello `ANULADO - REEMBOLSADO` si corresponde) e incluyendo el enlace directo de descarga con `comprobanteToken`, devolviendo confirmación al Administrador (`comprobante_enviado: true` y correo destinatario).

#### Modificación de atributos
- No se modificó ningún atributo persistido en base de datos (operación estrictamente de solo lectura).

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- Opera bajo lectura consistente (sin mutaciones de BD ni bloqueos de escritura `FOR UPDATE`) y genera el PDF completamente en memoria (`BytesIO` / `StreamingResponse` o adjunto en memoria) sin escribir archivos temporales persistentes en disco.
- En el canal cliente, la verificación criptográfica HMAC en tiempo constante (`hmac.compare_digest`) se ejecuta **antes** de consultar la orden en base de datos, impidiendo la enumeración de órdenes o exposición de PII mediante identificadores secuenciales.
- Al no modificar estado persistido ni tener efectos secundarios sobre el dominio, tanto la descarga como el reenvío manual quedan fuera del alcance de `RN-17` (Undo / `Ctrl+Z`).

---

## CO-14: `guardarProductoYGaleria`

- **Operación:** `guardarProductoYGaleria(productoId?, datosProducto, especificacionesTecnicas, imagenesExistentesOrdenadas, archivosImagen, urlsExternas)`
- **Referencias cruzadas:** `CU-04` (Subflujos A y B), `RN-02`, `RN-13`, `RN-19`, `RN-20`, `RN-21`, `RN-22`
- **Implementación de referencia:** `POST /api/productos`, `PUT /api/admin/productos/{producto_id}` y `PUT /api/productos/{producto_id}` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. En edición (`productoId` informado), existe un `Producto` `prod` con identificador `productoId` (`404` si no existe).
3. Si se informa `categoriaId` no vacío/no nulo, existe una `Categoria` con ese identificador (`404` si no existe); si se envía vacío/`null`/`general`, desvincula hacia la categoría virtual `"General"`.
4. Si se informan los atributos enriquecidos: `marca` tiene longitud `<= 80`; `cuotas_sin_interes ∈ {0, 3, 6, 9, 12, 18}`; `alicuota_iva ∈ {0.0, 10.5, 21.0}`; `especificaciones_tecnicas` cumple el esquema `list[{ grupo, items: [{ clave, valor }] }]` sin grupos sin nombre con ítems ni ítems incompletos (`422` en caso contrario).
5. Toda URL externa suministrada en `imagen_url` o `imagenes_urls` (separadas por `|` o salto de línea `\n`) comienza con `http://` o `https://` (`400` si el esquema es inválido).

### Postcondiciones

#### Creación de instancias
- En alta (`POST`): se creó una instancia `prod` de `Producto` con `prod.activo = verdadero`.
- Por cada archivo gráfico admitido (`.jpg`, `.jpeg`, `.png`, `.webp`, `.gif`) y cada URL externa válida no duplicada agregada hasta completar el tope `MAX_IMAGENES_POR_PRODUCTO = 6`, se creó una instancia `img` de `ImagenProducto` asociada a `prod`.

#### Modificación de atributos
- Se persistieron los atributos actualizados en `prod` (`nombre`, `precio`, `stock`, `categoria_id`, `descripcion`, `marca`, `envio_gratis`, `cuotas_sin_interes`, `alicuota_iva`, `especificaciones_tecnicas`, `activo`), devolviendo el campo derivado `precio_sin_impuestos` según `RN-19`.
- En edición (`PUT`), cuando se envió `imagenes_existentes`, se asignó `img.orden = posicionEnArray` a las imágenes conservadas (quedando el índice `0` como imagen principal) y las nuevas imágenes (archivos y luego URLs externas no duplicadas) se anexaron correlativamente a continuación sin superar **6 imágenes** en total.

#### Destrucción de instancias
- En edición (`PUT`), toda `ImagenProducto` de `prod` cuyo identificador no figuró en `imagenes_existentes` (cuando el campo fue enviado explícitamente) fue destruida en BD y, si correspondía a un archivo local bajo `/static/images/`, su archivo fue eliminado del disco.

#### Formación / Ruptura de asociaciones
- Se actualizaron las composiciones `prod (1) *-- (0..6) img` y, si cambió la categoría, la asociación `Categoria (0..1) -- (0..*) prod`.

### Garantías ACID y Concurrencia
- La actualización del `Producto`, el reordenamiento/eliminación de registros `ProductoImagen` y la inserción de nuevas imágenes se confirman en una única transacción (`COMMIT`), previniendo URLs duplicadas dentro de la misma galería y respetando estrictamente el límite máximo de 6 imágenes.

---

## CO-15: `importarCatalogoExcel`

- **Operación:** `importarCatalogoExcel(archivoXlsx)`
- **Referencias cruzadas:** `CU-04` (Subflujo F), `RN-02`, `RN-16`, `RN-19`, `RN-20`, `RN-21`, `RN-22`
- **Implementación de referencia:** `POST /api/productos/importar` (`importar_productos_excel`) en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. `archivoXlsx` tiene extensión `.xlsx`, contenido no vacío y es legible como libro Excel (`400` en caso contrario).
3. Tras normalizar cabeceras (minúsculas, sin acentos, espacios a guiones bajos), existen al menos las columnas obligatorias `nombre` y `precio` (`400` si falta alguna).

### Postcondiciones

#### Creación y modificación de instancias (aisladas por fila)
- Cada fila del archivo se procesó dentro de un `savepoint` independiente (`db.begin_nested()`):
  - Si la fila incumplió cualquier validación (`nombre` vacío, `precio` vacío o `< 0`, `stock < 0`, `marca > 80`, `cuotas_sin_interes ∉ {0, 3, 6, 9, 12, 18}`, `alicuota_iva ∉ {0.0, 10.5, 21.0}`, `especificaciones_tecnicas` malformadas o URL externa inválida), se revirtió únicamente ese `savepoint`, registrándose `{ fila, nombre, error }` en `detalle_errores`.
  - Para cada fila válida:
    - Si informó `categoria` distinta de vacío y `"General"`, se reutilizó la `Categoria` existente (*case-insensitive*) o se creó una nueva con el siguiente `orden` correlativo.
    - Se extrajeron y deduplicaron las URLs de imagen válidas desde la columna principal (`imagen_url` o alias `imagenes_urls`, `url_imagen`, `imagen`, `foto`, separando múltiples URLs por `|` o `\n`, **nunca por coma**) seguidas de las columnas opcionales `imagen_url_2`..`imagen_url_6`, acotando al máximo de **6 URLs**.
    - **Si ya existía un `Producto` activo con igual `LOWER(TRIM(nombre))` (*upsert*):** se actualizaron los campos cuyas columnas vinieron presentes en la planilla y se agregaron las URLs de imagen aún no presentes en su galería hasta completar un máximo de **6 imágenes** (`actualizados += 1`).
    - **Si no existía:** se creó una nueva instancia `prod` de `Producto` con `activo = verdadero` (aplicando defaults: `stock = 0`, `marca = None`, `envio_gratis = False`, `cuotas_sin_interes = 0`, `alicuota_iva = 21.0`, `especificaciones_tecnicas = []`) junto con sus `ImagenProducto` ordenadas desde `0` (`creados += 1`).
- Se devolvió el resumen `{ total_filas, creados, actualizados, errores, detalle_errores }`.

### Garantías ACID y Concurrencia
- El uso de `savepoint` por fila (`BEGIN NESTED`) garantiza que un error de validación en una fila jamás corrompa ni descarte las filas válidas de la misma planilla; al finalizar el bucle se ejecuta un único `COMMIT` global (o `ROLLBACK` íntegro ante error de persistencia). Operación explícitamente excluida de `RN-17` (`Ctrl+Z`).

---

## CO-16: `gestionarBannersPromocionales`

- **Operación:** `gestionarBannersPromocionales` (`crearBanner`, `actualizarBanner`, `reordenarBanners`, `eliminarBanner`)
- **Referencias cruzadas:** `CU-04` (Subflujo H), `RN-23` y [12-carrusel-banners-promocionales.md](./12-carrusel-banners-promocionales.md)
- **Implementación de referencia:** `POST /api/admin/banners`, `PUT /api/admin/banners/{banner_id}`, `PUT /api/admin/banners/reordenar` y `DELETE /api/admin/banners/{banner_id}` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador` (`X-Admin-Token` válido).
2. En alta/edición: `titulo` recortado es no vacío (`<= 120` chars); en alta debe suministrarse un archivo gráfico admitido (`.jpg`, `.jpeg`, `.png`, `.webp`, tamaño `<= 5 MB`) o una `imagen_url` válida (`/static/...`, `http://` o `https://`).
3. En edición o eliminación: existe un `Banner` con `banner_id` (`404` si no existe).

### Postcondiciones
- **Alta (`201`):** se creó una nueva instancia `b` de `BannerPromocional` con `orden = max(orden) + 1` (o `0` si la tabla estaba vacía) y `activo` (`true` por defecto).
- **Edición (`200`):** se actualizaron `titulo`, `enlace_url`, `activo` y/o la imagen (eliminando del disco la imagen local anterior si fue reemplazada).
- **Reordenamiento (`200`):** se persistieron las nuevas posiciones y se devolvió la lista completa normalizada correlativamente `0, 1, 2, ...`.
- **Eliminación (`204`):** se destruyó físicamente `b`, se eliminó su archivo local en `/static/images/` si correspondía y se renormalizó el orden de los banners restantes.
