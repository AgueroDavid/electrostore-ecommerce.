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
- Si ya existía una orden para `claveIdempotencia` con enlace de pago vigente: no se modificó ningún atributo ni se volvió a descontar inventario.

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
- No se crearon instancias persistentes de dominio (ante confirmación de pago, únicamente se encolaron mensajes electrónicos efímeros de notificación de venta y, de corresponder, alertas reactivas de stock).

#### Modificación de atributos
Una vez verificado el estado oficial del pago contra Mercado Pago (respuesta exitosa) y dentro de una transacción atómica con `FOR UPDATE` sobre `Orden` `o`:

1. **Caso pago aprobado (`approved`):**
   - **Si `o` existía, `o.estadoComercial == "pendiente"` y `montoAbonado >= o.montoTotal`:**
     - Se actualizó `o.estadoComercial` a `"pagado"`.
     - Se actualizó `p.estadoPago` a `"aprobado"`, se registró `p.montoAbonado = montoAbonado` y se vinculó la referencia del pago confirmado a `o` (columna técnica `Orden.id_pago`).
     - No se volvió a descontar `Producto.stock` (el inventario ya había sido reservado en `CO-01`).
     - Se evaluó el stock remanente de cada `Producto` de `o` para despachar alertas reactivas en segundo plano: si `stock == 0` se encoló alerta de producto agotado (sin alterar `activo`); si `0 < stock < 5` se encoló alerta de stock bajo; si `stock >= 5` no se encoló alerta de stock. Además, se encoló la notificación de nueva venta vía SMTP.
   - **Si `o.estadoComercial == "pagado"` con la misma referencia de pago:**
     - No se modificó ningún atributo ni se reenviaron correos (procesamiento idempotente).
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

4. **Caso pago aún en curso (`pending`, `in_process`, `authorized`):**
   - No se modificó ningún atributo; `o` permaneció en `"pendiente"` conservando la reserva de stock.

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación estructural (las líneas de pedido y el cliente permanecieron intactos para auditoría).

### Garantías ACID y Concurrencia
- Si la consulta a Mercado Pago falla o devuelve un estado distinto de `200`, no se modifica ningún dato de dominio y el sistema retorna error temporal (`503`) para permitir el reintento del webhook.
- El bloqueo `FOR UPDATE` sobre `Orden` serializa webhooks duplicados o concurrentes y una ejecución simultánea de `liberarOrdenesExpiradas` (`CO-03`), impidiendo confirmaciones y cancelaciones simultáneas o restituciones duplicadas de stock.
- Las notificaciones SMTP en segundo plano se despachan únicamente tras confirmarse el `COMMIT` de la transición a `"pagado"`.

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

## CO-05: `procesarReembolso`

- **Operación:** `procesarReembolso(ordenId)`
- **Referencias cruzadas:** `CU-06` (Procesar Reembolso)
- **Implementación de referencia:** `POST /api/ordenes/{orden_id}/reembolso` en [backend/app/main.py](../../backend/app/main.py).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. Existe una `Orden` `o` con identificador `ordenId` y cuenta con un cobro registrado y confirmado en la pasarela de pagos (columna técnica `Orden.id_pago` no nula).
3. `o.estadoComercial == "pagado"` (o bien ya se encuentra en `"reembolsado"` para respuesta idempotente).
4. El servicio de reembolsos de Mercado Pago está disponible y el cobro asociado a `o` es elegible para reembolso total en la pasarela.

### Postcondiciones

#### Creación de instancias
- No se crearon instancias persistentes en el dominio local (se registró el reembolso total del cobro en Mercado Pago).

#### Modificación de atributos
- **Si `o.estadoComercial == "pagado"` y Mercado Pago aceptó el reembolso (`200`/`201`):**
  - Para cada `Producto` `prod` agrupado desde los `ItemOrden` de `o`, se incrementó `prod.stock` en `cantidadConsolidadaEnOrden`.
  - Se actualizó `o.estadoComercial` a `"reembolsado"`.
  - Se estableció `e.estadoLogistico = nulo`.
  - Se actualizó `p.estadoPago` a `"reembolsado"`.
- **Si `o.estadoComercial` ya era `"reembolsado"`:**
  - No se modificó ningún atributo, no se volvió a invocar a Mercado Pago ni se volvió a sumar inventario (operación idempotente).

#### Formación / Ruptura de asociaciones
- No se formó ni se rompió ninguna asociación.

### Garantías ACID y Concurrencia
- **Trade-off deliberado de bloqueo sobre `Orden`:** La transacción mantiene el bloqueo exclusivo `SELECT ... FOR UPDATE` sobre `Orden` durante la llamada HTTP síncrona a la API de reembolsos de Mercado Pago (`mp_sdk.refund().create`). Aunque retener un lock de base de datos durante I/O de red suele evitarse en rutas de alto tráfico, este trade-off se justifica por la baja concurrencia administrativa de los reembolsos y garantiza estrictamente que dos solicitudes simultáneas no dupliquen el reembolso ni la restitución de stock, ni que la orden avance a `"enviado"` mientras se procesa la devolución.
- **Restitución determinista de inventario:** En la implementación actual (`reembolsar_orden` con `psycopg2`), las cantidades se agregan desde `items_orden` con `GROUP BY producto_id ORDER BY producto_id` y se ejecutan sentencias atómicas `UPDATE productos SET stock = stock + cantidad WHERE id = producto_id` en orden ascendente por identificador (adquiriendo bloqueos implícitos de fila a nivel de PostgreSQL en orden determinista para evitar *deadlocks* y *lost updates*, sin un `SELECT ... FOR UPDATE` explícito previo sobre `Producto`).
- Si Mercado Pago rechaza el reembolso o ocurre una falla de red, se ejecuta `ROLLBACK` dejando intactos tanto `o.estadoComercial` como `Producto.stock`.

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
