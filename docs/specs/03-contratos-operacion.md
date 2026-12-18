# 03 — Contratos de Operación del Sistema (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Contratos de Operación formales según **Craig Larman**.  
> **Propósito:** Especificar de forma declarativa el cambio exacto de estado sobre el Modelo de Dominio al ejecutarse las operaciones críticas del sistema, junto con sus garantías de concurrencia y propiedades **ACID**.

---

## Garantías Transaccionales (ACID) y Control de Concurrencia Transversal

Todas las operaciones que alteran el inventario (`Producto.stock`) o el ciclo de vida de una `Orden` deben cumplir las siguientes invariantes transaccionales:

1. **Atomicidad:** El descuento o la restitución de stock de todos los productos involucrados y el cambio de estado de la `Orden` ocurren dentro de una única transacción de base de datos (`BEGIN ... COMMIT`). Ante cualquier falla (ej. stock insuficiente en el último ítem o error de BD), se ejecuta `ROLLBACK` íntegro.
2. **Aislamiento y bloqueo pesimista (`SELECT ... FOR UPDATE`):**
   - Al reservar o restituir inventario, los registros de `Producto` se bloquean exclusivamente mediante `FOR UPDATE`.
   - Para **prevenir interbloqueos (*deadlocks*)** entre compras o cancelaciones concurrentes que comparten productos, los bloqueos se adquieren siempre en **orden ascendente determinista por identificador de producto** (`ORDER BY Producto.id`).
   - Toda transición de estado de `Orden` bloquea previamente la fila de la orden con `FOR UPDATE` y revalida su estado actual dentro de la transacción antes de mutarlo.
3. **Consistencia:** El stock de un producto nunca puede caer por debajo de `0`, los precios unitarios de `ItemOrden` provienen exclusivamente del servidor y las cantidades duplicadas del mismo producto en un mismo pedido se consolidan antes de validar stock.
4. **Durabilidad e Idempotencia:**
   - La creación de órdenes es idempotente mediante una clave única (`Idempotency-Key` con índice único parcial en BD).
   - El procesamiento de webhooks de pago y los reembolsos son idempotentes mediante verificación del estado actual y coincidencia de la referencia de pago aplicada (`Orden.id_pago`).

---

## CO-01: `crearOrden`

- **Operación:** `crearOrden(items, tipoEnvio, direccionEntrega, datosCliente, claveIdempotencia)`
- **Referencias cruzadas:** `CU-01` (Procesar Compra y Checkout)
- **Implementación de referencia:** `POST /api/ordenes` y `crear_orden_con_reserva` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1362-L1727).

### Precondiciones
1. `items` contiene al menos un elemento y cada elemento tiene `cantidad > 0`.
2. `claveIdempotencia` es una cadena no vacía (hasta 100 caracteres) y el solicitante no superó el límite de tasa (`5/min`).
3. La pasarela de pagos (Mercado Pago) y la URL pública HTTPS de notificaciones están correctamente configuradas.
4. Si no existe aún una orden previa con `claveIdempotencia`:
   - Si `tipoEnvio == "envio_domicilio"`, `direccionEntrega` es válida, contiene `codigoPostal` no vacío y la cotización logística con Andreani devuelve una tarifa válida (`>= 0`).
   - Todos los `Producto` referenciados existen, tienen `activo == verdadero` y cumplen `producto.stock >= cantidadTotalSolicitada` para cada producto (consolidando duplicados en `items`).
5. Si ya existe una orden previa con `claveIdempotencia` y sin preferencia creada, su `estadoComercial` debe ser `pendiente`.

### Postcondiciones

#### Creación de instancias
- Si no existía una `Orden` para `claveIdempotencia`:
  - Se crea una instancia `o` de `Orden`.
  - Por cada producto único consolidado en `items`, se crea una instancia `io` de `ItemOrden`.
  - Si `tipoEnvio == "envio_domicilio"`, se crea la instancia `d` de `DireccionEntrega` embebida en `o`.
  - Se crea la instancia lógica `e` de `Envio` y la instancia lógica `p` de `Pago` (preferencia en Mercado Pago con expiración `fechaCreacion + 30 min`).
  - Si se suministró `datosCliente.email` y no existía un `Cliente` con ese correo, se crea una instancia `c` de `Cliente`.

#### Modificación de atributos
- En caso de creación nueva (dentro de transacción ACID con `FOR UPDATE` ordenado por producto):
  - Para cada `Producto` `prod` incluido: `prod.stock` se decrementa en `cantidadConsolidada` (`prod.stock = prod.stock - cantidadConsolidada`), quedando `prod.stock >= 0`.
  - Para cada `ItemOrden` `io`: `io.cantidad = cantidadConsolidada`, `io.precioUnitarioHistorico = prod.precio`.
  - `e.modalidad = tipoEnvio`; `e.costoEnvio = costoCotizado` (o `0` si `retiro_local`); `e.estadoLogistico = nulo`.
  - `o.estadoComercial = "pendiente"`; `o.fechaCreacion = instanteActual`; `o.montoTotal = SUM(io.cantidad * io.precioUnitarioHistorico) + e.costoEnvio`.
  - Si se creó `Cliente` `c`: `c.nombre`, `c.email` y `c.telefono` se inicializan con `datosCliente`.
- Tras la creación exitosa de la preferencia en Mercado Pago:
  - `p.estadoPago = "pendiente"`, `p.moneda = "ARS"`, `p.fechaExpiracion = o.fechaCreacion + 30 min`, y se persisten los metadatos de enlace de pago de la orden.
- Si ya existía una orden con `claveIdempotencia` y enlace de pago vigente: **ningún atributo es modificado** (respuesta idempotente).

#### Formación / Ruptura de asociaciones
- Se forma la composición `o` (1) `*--` (1..*) `io` (`Orden` contiene `ItemOrden`).
- Para cada `io`, se forma la asociación `io` `--` `prod` (`ItemOrden` referencia `Producto`).
- Si existe `Cliente` `c` (nuevo o existente), se forma la asociación `c` `--` `o` (`Cliente` realiza `Orden`).
- Si aplica envío a domicilio, se forma la composición `o` `*--` `d` (`Orden` especifica `DireccionEntrega`).
- Se forman las asociaciones `o` `--` `e` (`Orden` se despacha mediante `Envio`) y `o` `--` `p` (`Orden` se liquida mediante `Pago`).

### Garantías ACID y Concurrencia
- La validación de existencia, estado `activo`, suficiencia de `stock`, descuento de inventario y persistencia de `Orden` + `ItemOrden` se ejecutan en una **única transacción atómica** con bloqueo pesimista `FOR UPDATE` ordenado por `Producto.id`.
- La creación de la preferencia en Mercado Pago ocurre fuera de la transacción de bloqueo de inventario para no mantener locks de base de datos durante I/O de red. Si falla, la reserva persiste y puede reanudarse de forma idempotente con la misma `Idempotency-Key` o ser compensada automáticamente tras 30 minutos (`CO-03`).

---

## CO-02: `procesarWebhookPago`

- **Operación:** `procesarWebhookPago(pagoExternoId, firma, solicitudId)`
- **Referencias cruzadas:** `CU-02` (Confirmar o Rechazar Pago vía Webhook), `CU-07` (Monitorear y Alertar Stock Bajo / Agotado)
- **Implementación de referencia:** `POST /webhook/mercadopago`, `confirmar_orden_pagada` y `cancelar_orden_y_restaurar_stock` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1255-L1360) y [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1730-L2024).

### Precondiciones
1. El secreto de validación de webhooks y el acceso a la API de Mercado Pago están configurados.
2. `firma` (`x-signature`) y `solicitudId` (`x-request-id`) superan la verificación criptográfica HMAC y el `data.id` firmado coincide con `pagoExternoId`.
3. La consulta directa a la API de Mercado Pago por `pagoExternoId` responde con éxito (`200`) devolviendo `estadoPago`, `montoAbonado` y una referencia externa numérica válida correspondiente a un `ordenId`.

### Postcondiciones

#### Creación de instancias
- No se crean instancias persistentes de dominio (solo se encolan mensajes transaccionales efímeros de notificación por correo en caso de aprobación).

#### Modificación de atributos
Según el `estadoPago` informado por Mercado Pago (siempre bajo transacción atómica con `FOR UPDATE` sobre `Orden` `o`):

1. **Caso `estadoPago == "approved"`:**
   - **Si `o` existe, `o.estadoComercial == "pendiente"` y `montoAbonado >= o.montoTotal`:**
     - `o.estadoComercial` cambia a `"pagado"`.
     - `p.estadoPago` cambia a `"aprobado"` y se vincula `pagoExternoId` a la orden.
     - **El stock de los productos NO se vuelve a descontar** (ya fue reservado en `CO-01`).
     - Se evalúa el stock remanente de cada `Producto` de `o` para programar alertas (`stock == 0` → alerta de producto agotado, quedando oculto del catálogo público sin cambiar `activo`; `0 < stock < 5` → alerta de stock bajo; `stock >= 5` → sin alerta) y se programa alerta de nueva venta vía SMTP.
   - **Si `o.estadoComercial == "pagado"` con el mismo `pagoExternoId`:**
     - **Sin modificaciones** (operación idempotente; no reenvía correos ni altera stock).
   - **Si `o` no existe, `o.estadoComercial != "pendiente"` (con distinto pago) o `montoAbonado < o.montoTotal`:**
     - No se confirma `o`; se solicita reembolso automático del `pagoExternoId` en Mercado Pago.

2. **Caso `estadoPago` en `{"rejected", "cancelled", "expired"}`:**
   - **Si `o` existe, `o.estadoComercial == "pendiente"` y el pago es aplicable:**
     - Para cada `Producto` `prod` presente en los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente): `prod.stock = prod.stock + cantidadConsolidadaEnOrden`.
     - `o.estadoComercial` cambia a `"cancelado"`.
     - `e.estadoLogistico` cambia a `nulo`.
     - `p.estadoPago` refleja el rechazo/cancelación/expiración.

3. **Caso `estadoPago` en `{"refunded", "charged_back"}`:**
   - **Si `o` existe, `o.estadoComercial` ∈ `{"pendiente", "pagado"}` y el pago coincide:**
     - Para cada `Producto` `prod` presente en los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente): `prod.stock = prod.stock + cantidadConsolidadaEnOrden`.
     - `o.estadoComercial` cambia a `"reembolsado"`.
     - `e.estadoLogistico` cambia a `nulo`.
     - `p.estadoPago` cambia a `"reembolsado"`.

4. **Caso `estadoPago` en `{"pending", "in_process", "authorized"}`:**
   - **Sin modificaciones**; `o` permanece `"pendiente"` manteniendo su reserva de stock.

#### Formación / Ruptura de asociaciones
- Ninguna asociación estructural se crea ni se rompe (las líneas de pedido y el cliente permanecen intactos para auditoría).

### Garantías ACID y Concurrencia
- El bloqueo `FOR UPDATE` sobre `Orden` serializa webhooks duplicados o concurrentes y una posible ejecución simultánea de `liberarOrdenesExpiradas` (`CO-03`), garantizando que una orden nunca pueda ser confirmada y cancelada a la vez ni que su stock sea restituido dos veces.
- Las tareas SMTP se ejecutan en segundo plano **únicamente después** de confirmarse el `COMMIT` de la transición a `pagado`.

---

## CO-03: `liberarOrdenesExpiradas`

- **Operación:** `liberarOrdenesExpiradas(instanteActual)`
- **Referencias cruzadas:** `CU-03` (Liberar Órdenes Pendientes Expiradas)
- **Implementación de referencia:** `_liberar_ordenes_pendientes_expiradas` y `cancelar_orden_y_restaurar_stock` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1255-L1308) y [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2409-L2442).

### Precondiciones
1. No hay otra instancia simultánea de esta tarea en ejecución (`max_instances=1`).
2. `ORDEN_PENDIENTE_TTL_MINUTOS` está definido (por defecto `30`).

### Postcondiciones

#### Creación de instancias
- No se crean instancias.

#### Modificación de atributos
- Sea `corte = instanteActual - 30 minutos`.
- Para toda `Orden` `o` tal que `o.estadoComercial == "pendiente"` y `o.fechaCreacion < corte` (verificado nuevamente bajo bloqueo `FOR UPDATE`):
  - Para cada `Producto` `prod` referenciado por los `ItemOrden` de `o` (bloqueados con `FOR UPDATE` en orden ascendente): `prod.stock = prod.stock + cantidadConsolidadaEnOrden`.
  - `o.estadoComercial` cambia a `"cancelado"`.
  - `e.estadoLogistico` cambia a `nulo`.

#### Formación / Ruptura de asociaciones
- No se forman ni se rompen asociaciones.

### Garantías ACID y Concurrencia
- Cada orden expirada se compensa en una **transacción atómica independiente**, de modo que un fallo aislado no revierte la liberación de otras órdenes.
- Al adquirir `FOR UPDATE` sobre la orden y revalidar `o.estadoComercial == "pendiente"`, si un webhook de pago (`CO-02`) la confirmó instantes antes, la liberación se omite sin riesgo de sobre-restitución de stock.

---

## CO-04: `actualizarEstadoOrden`

- **Operación:** `actualizarEstadoOrden(ordenId, nuevoEstado)`
- **Referencias cruzadas:** `CU-05` (Gestionar Logística y Emitir Comprobantes PDF)
- **Implementación de referencia:** `PUT /api/admin/ordenes/{orden_id}/estado` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L689-L741).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. `nuevoEstado` pertenece al conjunto `{"pendiente", "pagado", "enviado", "entregado", "cancelado"}`.
3. Existe una `Orden` `o` con identificador `ordenId`.
4. La transición `(o.estadoComercial -> nuevoEstado)` pertenece estrictamente al conjunto permitido:
   - `pendiente -> pagado`
   - `pendiente -> cancelado`
   - `pagado -> enviado`
   - `enviado -> entregado`

### Postcondiciones

#### Creación de instancias
- No se crean instancias.

#### Modificación de atributos
- **Si `nuevoEstado == "cancelado"` (desde `pendiente`):**
  - Para cada `Producto` `prod` en los `ItemOrden` de `o`: `prod.stock = prod.stock + cantidadConsolidadaEnOrden`.
  - `o.estadoComercial` cambia a `"cancelado"`.
  - `e.estadoLogistico` cambia a `nulo`.
- **Para el resto de transiciones válidas (`pagado`, `enviado`, `entregado`):**
  - `o.estadoComercial` cambia a `nuevoEstado`.
  - El stock de los productos no se modifica.

#### Formación / Ruptura de asociaciones
- No se forman ni se rompen asociaciones.

### Garantías ACID y Concurrencia
- Se ejecuta en una transacción atómica con `FOR UPDATE` sobre `Orden` (y sobre los `Producto` ordenados por ID en caso de cancelación), evitando transiciones inválidas concurrentes o restitución duplicada de stock.

> **Nota complementaria (`actualizarEstadoEnvio`):** La operación hermana `PUT /api/admin/ordenes/{orden_id}/estado_envio` requiere `o.estadoComercial ∈ {"pagado", "enviado"}` y `nuevoEstadoEnvio ∈ {"Preparando", "Listo para Retiro", "Enviado", "Entregado"}`, actualizando exclusivamente `e.estadoLogistico` bajo bloqueo `FOR UPDATE`.

---

## CO-05: `procesarReembolso`

- **Operación:** `procesarReembolso(ordenId)`
- **Referencias cruzadas:** `CU-06` (Procesar Reembolso)
- **Implementación de referencia:** `POST /api/ordenes/{orden_id}/reembolso` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2027-L2110).

### Precondiciones
1. El invocador posee autenticación válida de `Administrador`.
2. Existe una `Orden` `o` con identificador `ordenId` y tiene registrado un pago externo (`id_pago` no nulo).
3. `o.estadoComercial == "pagado"` (o bien ya se encuentra en `"reembolsado"` para respuesta idempotente).
4. La API de reembolsos de Mercado Pago responde con éxito (`200` o `201`) al solicitar el reembolso de `id_pago`.

### Postcondiciones

#### Creación de instancias
- No se crean instancias persistentes en el dominio local (se registra la operación de reembolso en Mercado Pago).

#### Modificación de atributos
- **Si `o.estadoComercial == "pagado"`:**
  - Para cada `Producto` `prod` agrupado desde los `ItemOrden` de `o` (en orden ascendente por identificador): `prod.stock = prod.stock + cantidadConsolidadaEnOrden`.
  - `o.estadoComercial` cambia a `"reembolsado"`.
  - `e.estadoLogistico` cambia a `nulo`.
  - `p.estadoPago` cambia a `"reembolsado"`.
- **Si `o.estadoComercial` ya era `"reembolsado"`:**
  - **Sin modificaciones** (idempotente; no vuelve a llamar a Mercado Pago ni a sumar stock).

#### Formación / Ruptura de asociaciones
- No se forman ni se rompen asociaciones.

### Garantías ACID y Concurrencia
- La transacción adquiere bloqueo exclusivo `FOR UPDATE` sobre la `Orden` antes de invocar a Mercado Pago, impidiendo que dos solicitudes simultáneas de reembolso dupliquen la restitución de stock o que la orden cambie de estado a `enviado` durante el proceso.
- Si Mercado Pago rechaza el reembolso o falla la comunicación, se ejecuta `ROLLBACK` dejando intactos tanto `o.estadoComercial` como el inventario.

---

## CO-06: `verificarStockBajo`

- **Operación:** `verificarStockBajo(umbralMinimo)` *(con `umbralMinimo = 5` por regla oficial)*
- **Referencias cruzadas:** `CU-07` (Monitorear y Alertar Stock Bajo / Agotado), `CU-02` (Confirmar Pago vía Webhook)
- **Implementación de referencia:** [verificar_stock.py](file:///home/david/Documentos/ecommerce-project/backend/verificar_stock.py#L27-L122) y `revision_diaria_stock` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L2336-L2407).

### Precondiciones
1. `umbralMinimo` es un entero no negativo (regla oficial: `5`).
2. Existen credenciales SMTP válidas y una dirección destinataria configurada (`ALERT_EMAIL_RECEIVER`).

### Postcondiciones

#### Creación de instancias
- No se crean instancias persistentes en base de datos.
- Si el conjunto de productos activos con `stock < umbralMinimo` no está vacío, se genera y transmite un mensaje de notificación electrónica al destinatario configurado (clasificando `stock == 0` como **agotado** y `0 < stock < 5` como **stock bajo**).

#### Modificación de atributos
- **Ningún atributo persistido es modificado** (operación de solo lectura sobre el inventario; no altera `Producto.activo` ni `Producto.stock`).

#### Formación / Ruptura de asociaciones
- No se forman ni se rompen asociaciones.

### Garantías ACID y Concurrencia
- Opera bajo lectura consistente (sesión de solo lectura). Al no modificar filas ni requerir bloqueos de escritura, no interfiere ni provoca contención con las transacciones concurrentes de compra (`CO-01`) o compensación (`CO-02`, `CO-03`, `CO-05`).
