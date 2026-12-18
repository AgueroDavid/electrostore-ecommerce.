# 02 — Especificación de Casos de Uso (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Casos de Uso en formato completo según **Craig Larman**.  
> **Principio de diseño:** Todas las especificaciones se redactan en lenguaje del negocio, independientes de la interfaz gráfica o tecnología de presentación.

---

## 1. Diagrama de Casos de Uso

```mermaid
flowchart LR
    subgraph AP["Actores Primarios"]
        CLI["Cliente"]
        ADM["Administrador"]
        SYS["Temporizador / Sistema"]
    end

    subgraph ES["Sistema ElectroStore"]
        CU01(["CU-01: Procesar Compra y Checkout"])
        CU02(["CU-02: Confirmar o Rechazar Pago vía Webhook"])
        CU03(["CU-03: Liberar Órdenes Pendientes Expiradas"])
        CU04(["CU-04: Gestionar Catálogo e Importación Masiva"])
        CU05(["CU-05: Gestionar Logística y Emitir Comprobantes PDF"])
        CU06(["CU-06: Procesar Reembolso"])
        CU07(["CU-07: Monitorear y Alertar Stock Bajo / Agotado"])
    end

    subgraph AS["Actores Secundarios"]
        MP["Mercado Pago"]
        AND["Andreani"]
        SMTP["Servicio de Correo (SMTP)"]
        GEO["API Georef"]
    end

    CLI --> CU01
    CLI --> CU05

    ADM --> CU04
    ADM --> CU05
    ADM --> CU06

    SYS --> CU03
    SYS --> CU07
    MP -.->|notifica evento| CU02

    CU01 --> MP
    CU01 --> AND
    CU01 --> GEO

    CU02 --> MP
    CU02 --> SMTP
    CU02 -.->|dispara verificación| CU07

    CU06 --> MP
    CU07 --> SMTP
```

### Clasificación de Actores

| Categoría | Actor | Rol en el sistema |
| :--- | :--- | :--- |
| **Primario** | **Cliente** | Consulta el catálogo, cotiza envío, completa el proceso de compra, efectúa el pago y consulta sus pedidos/comprobantes. |
| **Primario** | **Administrador** | Administra el inventario, categorías, importación masiva de productos, estados comerciales y logísticos de órdenes, emisión de etiquetas/facturas y reembolsos. |
| **Primario** | **Temporizador / Sistema** | Ejecuta tareas automatizadas periódicas: liberación de reservas vencidas (cada 5 minutos) y monitoreo de stock bajo. |
| **Secundario** | **Mercado Pago** | Crea preferencias de cobro, procesa pagos, emite notificaciones webhook firmadas, responde consultas de verificación de pago y ejecuta reembolsos. |
| **Secundario** | **Andreani** | Cotiza tarifas y plazos de envío a domicilio a partir del código postal de destino. |
| **Secundario** | **Servicio de Correo (SMTP)** | Entrega correos electrónicos transaccionales y de alerta (nueva venta, stock bajo, stock agotado, reporte diario). |
| **Secundario** | **API Georef** | Provee normalización y búsqueda de localidades y municipios argentinos por provincia durante la carga del domicilio. |

---

## 2. Especificaciones en Formato Completo

---

### CU-01: Procesar Compra y Checkout

- **Actor principal:** Cliente.
- **Actores secundarios:** Andreani, API Georef, Mercado Pago.
- **Precondiciones:**
  1. Existen productos activos con stock disponible en el catálogo.
  2. El Cliente seleccionó al menos un producto con cantidad positiva.
  3. La pasarela de pagos (Mercado Pago) y la URL pública HTTPS del sistema están configuradas.
- **Garantías de éxito (Postcondiciones):**
  1. Se crea una `Orden` en estado `pendiente` junto con sus `ItemOrden` con los precios vigentes del servidor.
  2. El stock de cada producto incluido queda reservado/descontado de forma atómica.
  3. Se registra o reutiliza el perfil del `Cliente` identificado por correo electrónico.
  4. Se genera una preferencia de pago con vencimiento a 30 minutos (`TTL`) y se entrega al Cliente el enlace de pago (`init_point`) junto con el identificador de la orden.
  5. La solicitud queda registrada bajo su clave de idempotencia única para evitar cobros u órdenes duplicadas.

#### Escenario principal de éxito
1. El Cliente selecciona uno o más productos con sus cantidades e inicia el proceso de compra.
2. El Cliente ingresa sus datos de contacto (nombre, apellido, documento, teléfono y correo electrónico) y elige la modalidad de entrega (`retiro_local` o `envio_domicilio`).
3. Si elige `envio_domicilio`, el Cliente indica su provincia, localidad (asistida mediante consulta a **API Georef**), domicilio y código postal; el sistema consulta a **Andreani** la cotización del costo y plazo estimado de envío.
4. El Cliente confirma la compra y el sistema recibe la solicitud acompañada de una clave de idempotencia única y sujeta a control de tasa máxima (`5 solicitudes/minuto` por origen).
5. El sistema verifica que no exista una orden previa para la clave de idempotencia recibida.
6. Si la modalidad es `envio_domicilio`, el sistema valida el código postal y recalcula en el servidor el costo de envío con **Andreani**; si es `retiro_local`, fija el costo de envío en `0`.
7. El sistema inicia una transacción atómica, bloquea los registros de los productos solicitados en orden determinista, verifica que todos estén activos y tengan stock suficiente, descuenta las cantidades del stock disponible y calcula el monto total oficial a partir de los precios vigentes en base de datos más el costo de envío.
8. El sistema busca o crea al `Cliente` por correo electrónico, persiste la `Orden` en estado `pendiente` con sus `ItemOrden`, y confirma la transacción.
9. El sistema solicita a **Mercado Pago** la creación de la preferencia de pago incluyendo ítems, costo de envío (si aplica), datos del pagador, URLs de retorno, URL de notificación webhook, referencia externa igual al identificador de la orden y fecha de expiración (`fechaCreacion + 30 min`).
10. El sistema guarda el identificador de preferencia y el enlace de pago en la orden y entrega dicho enlace al Cliente para completar el abono en **Mercado Pago**. Al retornar del pago, el Cliente puede consultar el estado resumido de su orden (`orden_id`, `estado`, `estado_envio`, sin datos sensibles) sin requerir credenciales administrativas.

#### Extensiones (Flujos alternativos y excepciones)
- **4a. Exceso de solicitudes por minuto:** Si el Cliente supera el límite de `5/min`, el sistema rechaza la operación temporalmente sin crear orden ni descontar stock.
- **5a. Reintento con clave de idempotencia existente:**
  - Si la orden previa ya posee enlace de pago, el sistema devuelve inmediatamente la misma orden y enlace sin crear duplicados ni descontar stock nuevamente.
  - Si la orden previa existe sin enlace y sigue `pendiente`, el sistema retoma directamente el paso 9 para crear la preferencia.
  - Si la orden previa ya no está `pendiente`, el sistema rechaza la reanudación indicando conflicto (`409`).
- **6a. Dirección inválida o error en cotización de envío:** Si el formato de dirección es inválido, falta el código postal para envío a domicilio o **Andreani** no devuelve una tarifa válida, el sistema rechaza la solicitud sin crear orden ni descontar stock.
- **7a. Producto inactivo, inexistente o stock insuficiente:** El sistema aborta y revierte íntegramente la transacción, manteniendo intacto el inventario de todos los productos e informando la falta de disponibilidad.
- **8a. Concurrencia sobre la misma clave de idempotencia:** Si dos solicitudes idénticas compiten simultáneamente y se produce violación de unicidad, el sistema revierte la segunda y consulta la orden existente aplicando el flujo **5a**.
- **9a. Falla o rechazo de Mercado Pago al crear preferencia:** El sistema responde error temporal (`503`) o error de pasarela (`502`) indicando que puede reintentarse con la misma clave de idempotencia; la orden permanece `pendiente` con su stock reservado hasta su reintento o liberación por expiración (ver **CU-03**).

---

### CU-02: Confirmar o Rechazar Pago vía Webhook de Mercado Pago

- **Actor principal:** Mercado Pago *(notificación asíncrona de evento externo)*.
- **Actores secundarios:** Mercado Pago (API de verificación y reembolsos), Servicio SMTP.
- **Precondiciones:**
  1. Se ha configurado el secreto de firma de webhooks y el token de acceso de Mercado Pago.
  2. Existe una notificación de evento de pago (`type=payment`, `topic=payment`, o `action=payment.created|payment.updated`) enviada por Mercado Pago.
- **Garantías de éxito (Postcondiciones):**
  1. Se valida la autenticidad e integridad criptográfica de la notificación.
  2. El estado real del pago se verifica directamente contra la API de Mercado Pago (nunca confiando únicamente en el payload recibido ni en la redirección del navegador).
  3. Según el estado del pago, la orden pasa de forma idempotente a `pagado`, `cancelado` (con restitución de stock), `reembolsado` (con restitución de stock) o permanece `pendiente`.
  4. Ante un pago aprobado recién confirmado, se despachan en segundo plano la notificación de nueva venta y, de corresponder, las alertas de stock bajo o agotado.

#### Escenario principal de éxito
1. **Mercado Pago** envía una notificación webhook indicando un evento sobre un pago (`payment_id`).
2. El sistema valida la estructura del cuerpo y extrae el identificador del pago.
3. El sistema verifica la firma HMAC (`x-signature`, `x-request-id` y parámetro `data.id`) usando el secreto configurado y la tolerancia temporal (si aplica), y comprueba que el `data.id` firmado coincida exactamente con el `payment_id` del cuerpo.
4. El sistema consulta el detalle oficial del pago directamente en la API de **Mercado Pago** y extrae `external_reference` (identificador de la orden), `status` y `transaction_amount`.
5. Al verificar `status == "approved"`, el sistema inicia una transacción atómica con bloqueo exclusivo sobre la `Orden`, comprueba que se encuentre en estado `pendiente` y que `montoAbonado >= orden.montoTotal`.
6. El sistema actualiza la `Orden` a estado `pagado`, registra la referencia del pago confirmado sin volver a descontar stock, y confirma la transacción.
7. El sistema evalúa el stock remanente de cada producto de la orden: si un producto quedó agotado (`stock == 0`) o en stock bajo (`stock < 5`, regla oficial), programa las alertas correspondientes (ver **CU-07**).
8. El sistema programa el envío del correo de notificación de nueva venta al administrador vía **Servicio SMTP** y responde aceptación (`200 OK`) a **Mercado Pago**.

#### Extensiones (Flujos alternativos y excepciones)
- **2a. Evento irrelevante o sin identificador de pago:** El sistema ignora la notificación y responde `200 OK` para evitar reintentos innecesarios.
- **3a. Firma ausente, inválida, expirada o `data.id` inconsistente:** El sistema rechaza la notificación con error de autorización (`403`) y no modifica ningún dato.
- **4a. Error consultando a Mercado Pago:** El sistema responde error temporal (`503`) para que **Mercado Pago** reintente la entrega del webhook.
- **4b. Pago sin referencia externa válida:** El sistema registra una advertencia, ignora el evento y responde `200 OK`.
- **5a. Notificación duplicada sobre orden ya pagada con el mismo pago:** El sistema reconoce la idempotencia (`already_paid`), no modifica datos ni reenvía correos y responde `200 OK`.
- **5b. Pago aprobado no aplicable** *(orden inexistente, monto abonado menor al total, orden ya cancelada/expirada, o segundo pago distinto sobre una orden ya pagada)*: El sistema solicita automáticamente el reembolso de ese pago a **Mercado Pago** para no retener fondos del cliente; si el reembolso falla, responde `503` para reintento.
- **5c. Pago rechazado, cancelado o expirado (`rejected`, `cancelled`, `expired`):** Si la orden sigue `pendiente` (y el pago coincide o aún no había pago aplicado), el sistema la transiciona a `cancelado`, limpia cualquier estado logístico y restituye atómicamente el stock reservado.
- **5d. Pago reembolsado o con contracargo (`refunded`, `charged_back`):** Si la orden está `pendiente` o `pagado` y corresponde al pago registrado, el sistema la transiciona a `reembolsado`, limpia el estado logístico y restituye atómicamente el stock.
- **5e. Pago en curso (`pending`, `in_process`, `authorized`):** El sistema mantiene la orden en estado `pendiente` conservando la reserva de stock y responde `200 OK`.

---

### CU-03: Liberar Órdenes Pendientes Expiradas (TTL 30 min)

- **Actor principal:** Temporizador / Sistema.
- **Actores secundarios:** Ninguno.
- **Precondiciones:**
  1. El planificador interno de tareas del sistema está activo y ejecuta el proceso cada `5 minutos` sin solapamiento (`max_instances=1`, `coalesce=True`).
- **Garantías de éxito (Postcondiciones):**
  1. Todas las órdenes que permanecieron en estado `pendiente` por más de `30 minutos` desde su creación pasan a estado `cancelado`.
  2. El stock reservado por cada orden expirada queda restituido íntegra y atómicamente a sus productos correspondientes.
  3. Las órdenes ya confirmadas como `pagado` durante la ventana de ejecución no se ven afectadas.

#### Escenario principal de éxito
1. El **Temporizador / Sistema** dispara la ejecución periódica de liberación de reservas.
2. El sistema calcula el instante de corte (`instanteActual - 30 minutos`).
3. El sistema identifica todas las órdenes cuyo estado sea `pendiente` y cuya `fechaCreacion` sea anterior al instante de corte, ordenadas por identificador.
4. Para cada orden expirada, el sistema ejecuta una transacción atómica independiente con bloqueo exclusivo sobre la orden y los productos involucrados (en orden determinista).
5. El sistema revalida dentro del bloqueo que la orden continúe en estado `pendiente`, suma nuevamente las cantidades de sus `ItemOrden` al `stock` de cada producto, actualiza `Orden.estado = "cancelado"` y establece `Orden.estadoLogistico = nulo`.
6. El sistema registra la cantidad total de órdenes compensadas.

#### Extensiones (Flujos alternativos y excepciones)
- **3a. No existen órdenes pendientes expiradas:** El proceso finaliza normalmente sin modificar registros.
- **5a. La orden fue pagada o cancelada concurrentemente antes de adquirir el bloqueo:** Al revalidar el estado bajo bloqueo exclusivo, el sistema detecta que ya no está `pendiente`, omite la compensación y continúa con la siguiente orden.
- **5b. Falla técnica al compensar una orden puntual:** El sistema revierte únicamente la transacción fallida, registra el error en el log y continúa procesando el resto de las órdenes expiradas.

---

### CU-04: Gestionar Catálogo e Importación Masiva (`.xlsx`)

- **Actor principal:** Administrador.
- **Actores secundarios:** Ninguno.
- **Precondiciones:**
  1. El Administrador cuenta con credenciales válidas de administración (`X-Admin-Token`) para todas las operaciones de escritura sobre productos, importación masiva y categorías.
- **Garantías de éxito (Postcondiciones):**
  1. El catálogo refleja las altas, modificaciones, ajustes de stock, bajas lógicas, gestión de imágenes o cambios de categorías solicitados.
  2. En importaciones masivas, todas las filas válidas quedan persistidas como productos activos con sus categorías resueltas o creadas automáticamente, y se reporta el detalle de cualquier fila con error sin abortar las válidas.

#### Escenario principal de éxito (Gestión individual y categorías)
1. El Administrador selecciona la operación de catálogo deseada:
   - **Alta de producto:** Suministra nombre, precio, stock inicial (por defecto `10`), categoría opcional, descripción e imágenes con extensiones permitidas (`.jpg`, `.jpeg`, `.png`, `.webp`, `.gif`). El sistema crea el producto con `activo = verdadero` y guarda las imágenes ordenadas.
   - **Modificación de producto:** Actualiza atributos de negocio del producto, define qué imágenes existentes se conservan y en qué orden, elimina las descartadas (registro y archivo físico) y agrega nuevas imágenes a continuación.
   - **Ajuste directo de stock:** Actualiza el stock del producto a un valor entero no negativo (`>= 0`).
   - **Baja lógica de producto:** El sistema marca `activo = falso` sin eliminar físicamente el registro para conservar la integridad histórica de ventas.
   - **Gestión de categorías:** Crea una nueva categoría con nombre único (asignándole el siguiente orden), reordena las categorías existentes o elimina una categoría que no tenga productos asociados.
2. El sistema persiste los cambios y devuelve el estado actualizado del recurso.

#### Escenario alternativo principal — Importación masiva desde planilla `.xlsx`
1. El Administrador suministra un archivo en formato `.xlsx`.
2. El sistema verifica que la extensión sea `.xlsx`, que el archivo no esté vacío y normaliza las cabeceras (minúsculas, sin acentos ni espacios).
3. El sistema verifica la presencia obligatoria de las columnas `nombre` y `precio` (siendo opcionales `descripcion`, `stock` y `categoria`).
4. El sistema recorre cada fila utilizando un punto de guardado transaccional independiente (*savepoint*) por fila:
   - Valida que `nombre` no esté vacío, `precio >= 0` y `stock >= 0` (por defecto `0` si se omite).
   - Si se indica `categoria`, busca una coincidencia insensible a mayúsculas/minúsculas; si no existe, la crea automáticamente y la almacena en caché para filas subsiguientes.
   - Inserta el `Producto` con `activo = verdadero`.
5. Al concluir el archivo, el sistema confirma todas las filas válidas y retorna un resumen con total de filas procesadas, cantidad de productos creados, cantidad de errores y el detalle (número de fila, nombre y motivo) de cada fila rechazada.

#### Extensiones (Flujos alternativos y excepciones)
- **Alta/Edición 1a. Extensión de imagen no permitida:** El sistema omite el archivo no permitido, registra advertencia y procesa el resto de la operación.
- **Edición/Stock/Baja 1b. Producto inexistente:** El sistema rechaza la operación informando recurso no encontrado (`404`).
- **Stock 1c. Stock negativo:** El sistema rechaza la actualización de stock por violar la restricción `stock >= 0`.
- **Categorías 1d. Categoría duplicada o con productos asociados al eliminar:** El sistema rechaza la operación (`400`) preservando la integridad del catálogo.
- **Importación 2a/3a. Archivo inválido, vacío o sin columnas obligatorias (`nombre`, `precio`):** El sistema rechaza la importación completa (`400`) sin modificar la base de datos.
- **Importación 4a. Fila con datos inválidos (nombre vacío, precio o stock negativo/no numérico):** El sistema revierte únicamente el *savepoint* de esa fila, acumula el error en el reporte y continúa con las filas siguientes.

---

### CU-05: Gestionar Logística y Emitir Comprobantes PDF (Factura y Etiqueta Térmica 100×150 mm)

- **Actor principal:** Administrador *(y Cliente en el subflujo de consulta de pedidos y descarga de factura)*.
- **Actores secundarios:** Ninguno.
- **Precondiciones:**
  1. Existe al menos una `Orden` registrada en el sistema.
  2. El solicitante cuenta con autorización válida para la operación requerida.
- **Garantías de éxito (Postcondiciones):**
  1. El estado comercial o logístico de la orden queda actualizado respetando las transiciones válidas (y restituyendo stock si se canceló una orden pendiente).
  2. Se generan y entregan dinámicamente los documentos PDF solicitados (comprobante de compra o etiqueta térmica de despacho de 100×150 mm) con los datos fieles de la orden.

#### Escenario principal de éxito
1. **Actualización de estado comercial (Administrador):**
   - El Administrador solicita cambiar `Orden.estado` a un nuevo estado permitido (`pagado`, `enviado`, `entregado` o `cancelado`).
   - El sistema bloquea la orden exclusivamente, valida que la transición sea legal (`pendiente -> pagado`, `pendiente -> cancelado`, `pagado -> enviado`, `enviado -> entregado`) y aplica el cambio.
   - Si el nuevo estado es `cancelado` desde `pendiente`, el sistema además restituye atómicamente el stock reservado y limpia `estadoLogistico`.
2. **Actualización de estado logístico (Administrador):**
   - Para una orden en estado comercial `pagado` o `enviado`, el Administrador registra el avance logístico (`Preparando`, `Listo para Retiro`, `Enviado` o `Entregado`).
   - El sistema valida la elegibilidad comercial de la orden y persiste el nuevo `estadoLogistico`.
3. **Emisión de comprobante de compra / Factura PDF (Cliente o Administrador):**
   - El solicitante requiere el comprobante de una orden.
   - El sistema recupera la orden, sus `ItemOrden` (con nombres de producto y precios históricos), el costo de envío y la dirección formateada (si aplica), y genera un archivo PDF con el detalle completo y el total.
4. **Emisión de etiqueta térmica de envío PDF 100×150 mm (Administrador):**
   - El Administrador solicita la etiqueta logística de una orden.
   - El sistema construye un PDF en formato térmico `100 × 150 mm` conteniendo: número y fecha de orden, modalidad de envío, nombre y teléfono del destinatario, domicilio completo (o leyenda `"Retiro en local"`), código postal, indicaciones de entrega y código de control `*ORDEN-{id}*`.
5. **Eliminación física de intentos no concretados (Administrador):**
   - Para una orden en estado `pendiente` o `cancelado`, el Administrador puede eliminar definitivamente el registro y sus ítems asociados.

#### Extensiones (Flujos alternativos y excepciones)
- **1a. Estado inválido o transición prohibida** *(ej. cancelar una orden ya pagada, retroceder de `entregado` a `enviado`, o modificar una orden `cancelado`/`reembolsado`)*: El sistema rechaza la operación (`400` o `409`) sin modificar la orden.
- **2a. Gestión logística sobre orden no pagada/enviada** *(ej. `pendiente`, `cancelado`, `reembolsado`, `entregado`)*: El sistema rechaza el cambio (`409`) indicando que la orden no admite gestión logística.
- **3a/4a. Orden inexistente:** El sistema responde error `404`.
- **5a. Intento de eliminar orden en estado distinto a `pendiente` o `cancelado`:** El sistema rechaza la eliminación (`400`) para preservar la auditoría contable de ventas pagadas, enviadas, entregadas o reembolsadas.

---

### CU-06: Procesar Reembolso

- **Actor principal:** Administrador.
- **Actores secundarios:** Mercado Pago.
- **Precondiciones:**
  1. El Administrador está autenticado con credenciales válidas.
  2. La `Orden` existe, posee un identificador de pago registrado en **Mercado Pago** y se encuentra en estado comercial `pagado`.
- **Garantías de éxito (Postcondiciones):**
  1. **Mercado Pago** aprueba y registra el reembolso total del pago asociado.
  2. El stock de todos los productos incluidos en la orden es restituido atómicamente.
  3. La orden transiciona a estado `reembolsado` y su `estadoLogistico` se restablece a nulo.

#### Escenario principal de éxito
1. El Administrador solicita el reembolso de una orden específica.
2. El sistema inicia una transacción y adquiere bloqueo exclusivo (`FOR UPDATE`) sobre la `Orden`.
3. El sistema verifica que la orden exista, cuente con un pago registrado y se encuentre en estado `pagado`.
4. El sistema invoca la API de reembolsos de **Mercado Pago** para el pago registrado y verifica respuesta exitosa (`200` o `201`).
5. El sistema agrupa las cantidades por producto de todos los `ItemOrden` de la orden (en orden determinista) y suma cada cantidad de vuelta al `stock` de los productos correspondientes.
6. El sistema actualiza la orden a `estado = "reembolsado"` y `estadoLogistico = nulo`, confirma la transacción y devuelve confirmación de éxito al Administrador.

#### Extensiones (Flujos alternativos y excepciones)
- **3a. Orden no encontrada o sin pago registrado:** El sistema revierte y responde `404`.
- **3b. Orden ya reembolsada (`reembolsado` / `refunded`):** El sistema responde éxito idempotente sin invocar nuevamente a Mercado Pago ni volver a sumar stock.
- **3c. Orden en estado no reembolsable** *(ej. `pendiente`, `enviado`, `entregado`, `cancelado`)*: El sistema rechaza la solicitud con conflicto (`409`).
- **4a. Error de comunicación con Mercado Pago o rechazo del reembolso:** El sistema revierte la transacción sin alterar el estado de la orden ni el stock, y responde `503` (falla de comunicación) o `502` (rechazo de la pasarela).

---

### CU-07: Monitorear y Alertar Stock Bajo / Agotado

- **Actor principal:** Temporizador / Sistema *(y disparo reactivo tras la confirmación de pago en **CU-02**)*.
- **Actores secundarios:** Servicio SMTP.
- **Precondiciones:**
  1. El buzón destinatario de alertas (`ALERT_EMAIL_RECEIVER`) y las credenciales SMTP están configurados.
  2. El umbral oficial de stock bajo está definido (`LOW_STOCK_THRESHOLD = 5`, regla oficial: `stock < 5` y `stock == 0` para agotado).
- **Garantías de éxito (Postcondiciones):**
  1. Todos los productos activos por debajo del umbral oficial de inventario son detectados.
  2. El Administrador recibe un correo de alerta (individual en tiempo real o consolidado en barrido periódico) detallando los productos afectados y sus existencias actuales.

#### Escenario principal de éxito (Modo periódico — Barrido programado)
1. El **Temporizador / Sistema** inicia el control periódico de inventario (ejecución diaria programada a las `08:00` o invocación vía cron externo de monitoreo).
2. El sistema consulta todos los productos con `activo = verdadero` cuyo `stock < 5` (regla oficial), ordenados ascendentemente por stock disponible.
3. Al detectar uno o más productos críticos, el sistema compone un reporte consolidado con el identificador, nombre, categoría y stock actual de cada producto (destacando especialmente aquellos con `stock == 0`).
4. El sistema transmite el correo al buzón configurado mediante **Servicio SMTP** y registra el resultado del envío.

#### Escenario alternativo principal (Modo reactivo — Tras confirmación de pago en CU-02)
1. Al confirmarse un pago aprobado en **CU-02**, el sistema inspecciona el stock remanente de cada producto perteneciente a los ítems de la orden.
2. Si `producto.stock == 0`, el sistema despacha en segundo plano una alerta crítica de **Producto Agotado** mediante **Servicio de Correo (SMTP)** indicando que el producto permanece oculto del catálogo público hasta reponer inventario (sin modificar `activo = False`).
3. Si `0 < producto.stock < 5`, el sistema despacha en segundo plano una alerta de **Stock Bajo** mediante **Servicio de Correo (SMTP)**.

#### Extensiones (Flujos alternativos y excepciones)
- **2a. Ningún producto activo por debajo del umbral:** El sistema finaliza el barrido sin enviar correo electrónico.
- **4a. Credenciales SMTP ausentes o error de conexión con el servidor de correo:** El sistema registra el error en los logs (o devuelve código de salida `1` en el script cron) sin afectar la disponibilidad de las ventas ni el estado de la base de datos.
