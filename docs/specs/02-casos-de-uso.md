# 02 — Especificación de Casos de Uso (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Casos de Uso en estilo esencial según **Craig Larman** (*Applying UML and Patterns*).  
> **Principio de diseño:** Todas las especificaciones se redactan en lenguaje del negocio, independientes de la interfaz gráfica, códigos de protocolo HTTP, cabeceras técnicas o detalles de librerías. Los contratos formales y detalles técnicos se documentan en [03-contratos-operacion.md](./03-contratos-operacion.md) y [04-estados-y-reglas.md](./04-estados-y-reglas.md).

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
        CU04(["CU-04: Gestionar Catálogo, Banners e Importación (.xlsx)"])
        CU05(["CU-05: Gestionar Órdenes, Logística y Comprobantes PDF"])
        CU06(["CU-06: Procesar Reembolso"])
        CU07(["CU-07: Monitorear y Alertar Stock Bajo y Agotado"])
        CU08(["CU-08: Consultar Catálogo, Favoritos y Compartir Producto"])
        CU09(["CU-09: Consultar Métricas de Ventas"])
    end

    subgraph AS["Actores Secundarios / Externos"]
        MP["Mercado Pago"]
        AND["Andreani"]
        SMTP["Servicio de Correo SMTP"]
        GEO["API Georef"]
    end

    CLI --> CU08
    CLI --> CU01

    ADM --> CU04
    ADM --> CU05
    ADM --> CU06
    ADM --> CU09

    SYS --> CU03
    SYS --> CU07
    MP -.->|inicia asíncronamente| CU02

    CU01 --> MP
    CU01 --> AND
    CU01 --> GEO

    CU02 --> MP
    CU02 --> SMTP
    CU02 -.->|dispara evaluación| CU07

    CU05 --> SMTP
    CU06 --> MP
    CU06 --> SMTP
    CU07 --> SMTP
```

### Clasificación de Actores

| Categoría | Actor | Rol en el sistema |
| :--- | :--- | :--- |
| **Primario** | **Cliente** | Explora el catálogo público con filtros facetados y banners, guarda favoritos, consulta la ficha con galería multi-imagen y especificaciones técnicas, comparte productos (WhatsApp, Telegram, enlace con Open Graph), cotiza envío, completa la compra, descarga su comprobante PDF y consulta el estado de sus compras. |
| **Primario** | **Administrador** | Administra el catálogo (imágenes locales/URL hasta 6, alícuota IVA, cuotas, especificaciones técnicas), banners promocionales, categorías con deshacer (`Ctrl+Z`) e importaciones masivas (`.xlsx`), gestiona órdenes, seguimiento logístico, emisión y reenvío de comprobantes PDF, reembolsos y métricas comerciales. |
| **Primario** | **Temporizador / Sistema** | Ejecuta procesos automatizados periódicos: liberación de reservas vencidas cada 5 minutos y revisión diaria de inventario crítico. |
| **Secundario / Externo** | **Mercado Pago** | Provee la pasarela de cobro, verificación oficial de pagos y ejecución de reembolsos; además actúa como **iniciador asíncrono** en `CU-02` al emitir notificaciones de eventos de pago. |
| **Secundario / Externo** | **Andreani** | Cotiza tarifas y plazos estimados de envío a domicilio a partir del código postal de destino. |
| **Secundario / Externo** | **Servicio de Correo SMTP** | Entrega notificaciones electrónicas de nueva venta, stock bajo, producto agotado, reporte diario de inventario y comprobantes PDF adjuntos (pago confirmado, reembolso anulado y reenvío manual). |
| **Secundario / Externo** | **API Georef** | Asiste en la normalización y búsqueda de localidades y municipios argentinos por provincia durante la carga del domicilio de entrega. |

---

## 2. Casos de Uso en Formato Completo

---

### CU-01: Procesar Compra y Checkout

- **Actor principal:** Cliente.
- **Actores secundarios:** Andreani, API Georef, Mercado Pago.
- **Precondiciones:**
  1. Existen productos vigentes con existencias disponibles en el catálogo.
  2. El Cliente ha seleccionado al menos un producto con cantidad positiva.
  3. La pasarela de pagos y la dirección pública segura del sistema para notificaciones están configuradas.
- **Garantías de éxito (Postcondiciones):**
  1. Se registra una orden en estado pendiente junto con sus líneas de detalle congelando los precios vigentes del servidor.
  2. El inventario de cada producto solicitado queda reservado y descontado de forma atómica.
  3. Se crea o reutiliza el perfil del Cliente identificado por su correo electrónico.
  4. Se genera una solicitud de cobro en Mercado Pago con vencimiento a 30 minutos y se entrega al Cliente el enlace de pago correspondiente.
  5. La operación queda protegida contra duplicados mediante una clave única de idempotencia.
  6. Al retornar desde la pasarela, el Cliente puede consultar el estado resumido de su orden (identificador, estado comercial y estado logístico) sin requerir credenciales administrativas ni exponer datos personales.
  7. El sistema emite un token criptográfico de comprobante ligado a la orden (entregado en la respuesta del checkout y propagado en los enlaces de retorno desde la pasarela) que habilita al Cliente a descargar su comprobante interno de compra en PDF una vez confirmado el pago.

#### Escenario principal de éxito
1. El Cliente selecciona uno o más productos con sus cantidades e inicia el proceso de compra.
2. El Cliente suministra sus datos de contacto (nombre, apellido, documento, teléfono y correo electrónico) y elige la modalidad de entrega (retiro en local o envío a domicilio).
3. Si elige envío a domicilio, el Cliente informa su provincia, localidad (asistida mediante consulta a **API Georef**), domicilio y código postal; el sistema consulta a **Andreani** la cotización del costo y plazo estimado de entrega.
4. El Cliente confirma la compra; el sistema recibe la solicitud identificada por una clave de idempotencia única y verifica que no se haya superado el límite de solicitudes permitidas por minuto desde el mismo origen.
5. El sistema comprueba que no exista una orden previa asociada a esa clave de idempotencia.
6. Si la modalidad es envío a domicilio, el sistema valida el código postal y recalcula en el servidor la tarifa oficial con **Andreani**; si es retiro en local, fija el costo de envío en cero.
7. El sistema inicia una transacción atómica, adquiere bloqueo exclusivo sobre los productos solicitados en orden determinista, verifica que todos estén vigentes y cuenten con existencias suficientes, descuenta las cantidades reservadas y calcula el monto total oficial a partir de los precios vigentes en catálogo más el costo de envío.
8. El sistema identifica o registra al Cliente por su correo electrónico, persiste la orden en estado pendiente con sus líneas de detalle y confirma la transacción.
9. El sistema solicita a **Mercado Pago** la creación de la solicitud de cobro con el detalle de artículos, el costo de envío (si corresponde), los datos del pagador, las direcciones de retorno (incorporando el token criptográfico de comprobante) y notificación, la referencia a la orden y un vencimiento a 30 minutos desde la creación.
10. El sistema vincula el enlace de cobro generado a la orden y lo entrega al Cliente junto con el token de comprobante para efectuar el pago en **Mercado Pago**.
11. Al regresar de la pasarela, el Cliente consulta el estado resumido de su orden y recibe únicamente su identificador, estado comercial y estado logístico, sin revelar datos personales ni financieros.
12. Una vez confirmado el pago de la orden (ver **CU-02**), el Cliente descarga su comprobante interno de compra en formato PDF presentando el token criptográfico asociado a la orden (adicionalmente a la copia enviada automáticamente a su correo electrónico al confirmarse el pago).

#### Extensiones (Flujos alternativos y excepciones)
- **4a. Exceso de solicitudes por minuto:** El sistema rechaza temporalmente la solicitud sin crear la orden ni alterar el inventario.
- **5a. Reintento con clave de idempotencia ya registrada:**
  - Si la orden previa ya cuenta con enlace de cobro, el sistema devuelve la misma orden, enlace y token de comprobante sin duplicar registros ni descontar inventario nuevamente.
  - Si la orden previa aún no tiene enlace de cobro y continúa pendiente, el sistema retoma directamente el paso 9.
  - Si la orden previa ya no está pendiente, el sistema rechaza la reanudación por conflicto de estado.
- **6a. Dirección inválida o falla al cotizar envío:** Si falta el código postal para envío a domicilio, el domicilio tiene formato inválido o **Andreani** no devuelve una tarifa válida, el sistema rechaza la compra sin crear la orden ni descontar existencias.
- **7a. Producto no vigente, inexistente o con existencias insuficientes:** El sistema revierte íntegramente la transacción manteniendo intacto el inventario e informa la falta de disponibilidad.
- **8a. Solicitudes concurrentes con la misma clave de idempotencia:** Ante una colisión simultánea por unicidad, el sistema descarta la segunda creación y resuelve la respuesta aplicando el flujo **5a**.
- **9a. Falla o rechazo de Mercado Pago al crear la solicitud de cobro:** El sistema informa un error temporal e indica que el Cliente puede reintentar con la misma clave de idempotencia; la orden conserva su reserva hasta su reanudación o liberación automática por vencimiento (ver **CU-03**).
- **12a. Token de comprobante ausente/inválido o pago aún no confirmado:** Si el token no coincide criptográficamente con la orden, el sistema rechaza la descarga por falta de autorización sin revelar datos personales ni confirmar existencia; si la orden sigue pendiente o fue cancelada, el sistema rechaza la emisión indicando que el comprobante aún no está disponible.

---

### CU-02: Confirmar o Rechazar Pago vía Webhook de Mercado Pago

- **Actor iniciador (externo/secundario):** Mercado Pago *(notificación asíncrona de evento de pago)*.
- **Actores secundarios de apoyo:** Mercado Pago *(verificación oficial del pago y reembolsos)*, Servicio de Correo SMTP.
- **Precondiciones:**
  1. El secreto de verificación criptográfica de notificaciones y las credenciales de acceso a Mercado Pago están configurados.
  2. Mercado Pago emite una notificación correspondiente a un evento de pago.
- **Garantías de éxito (Postcondiciones):**
  1. Se valida criptográficamente la autenticidad e integridad de la notificación y su correspondencia con el pago informado.
  2. El estado real del cobro se consulta directamente en Mercado Pago (el retorno del navegador nunca confirma pagos).
  3. La orden transiciona de forma idempotente a pagada (habilitando la descarga del comprobante PDF para el Cliente con su token y para el Administrador), cancelada (restituyendo existencias), reembolsada (restituyendo existencias y marcando el comprobante con sello `ANULADO - REEMBOLSADO`) o permanece pendiente.
  4. Ante una confirmación efectiva de pago (`pendiente -> pagado`), se despachan en segundo plano (tras confirmar la transacción) la notificación interna de nueva venta, las alertas de stock bajo o agotado cuando corresponda y el comprobante de compra en PDF adjunto al correo electrónico registrado del Cliente; ante una transición efectiva a reembolsada (`-> reembolsado`), se despacha en segundo plano el comprobante PDF adjunto con sello `ANULADO - REEMBOLSADO` al Cliente. Una falla en el servicio de correo nunca revierte la transición ni bloquea la recepción del webhook.

#### Escenario principal de éxito
1. **Mercado Pago** envía una notificación asíncrona sobre una actualización de pago.
2. El sistema analiza el contenido recibido y extrae la identificación del pago notificado.
3. El sistema verifica la firma criptográfica de autenticidad, la integridad del mensaje, su vigencia temporal (cuando esté configurada) y la coincidencia exacta entre el identificador firmado y el pago informado.
4. El sistema consulta el estado oficial del pago directamente en **Mercado Pago** y obtiene la referencia de la orden asociada, el estado actual del cobro y el importe abonado.
5. Al comprobar que el cobro fue aprobado, el sistema inicia una transacción atómica con bloqueo exclusivo sobre la orden, verifica que continúe en estado pendiente y que el importe abonado sea al menos igual al monto total de la orden.
6. El sistema marca la orden como pagada, registra la referencia del pago confirmado sin volver a descontar existencias y confirma la transacción.
7. El sistema evalúa las existencias remanentes de cada producto incluido en la orden y, si corresponde, dispara las alertas de stock bajo o producto agotado (ver **CU-07**).
8. El sistema programa en segundo plano (post-confirmación) el envío del correo de nueva venta al buzón de administración y, si el Cliente posee correo electrónico registrado, el envío de su comprobante de compra en PDF adjunto junto con el enlace de descarga mediante **Servicio de Correo SMTP**, y confirma la recepción de la notificación a **Mercado Pago**.

#### Extensiones (Flujos alternativos y excepciones)
- **2a. Notificación sin evento de pago reconocible:** El sistema ignora el mensaje y confirma recepción para evitar reintentos innecesarios.
- **3a. Firma ausente, inválida, vencida o identificador inconsistente:** El sistema rechaza la notificación por falta de autenticidad sin modificar ningún registro.
- **4a. Error de comunicación al consultar el pago en Mercado Pago:** El sistema informa un error temporal para que **Mercado Pago** reintente la notificación posteriormente.
- **4b. Pago sin referencia válida a una orden:** El sistema registra una advertencia, descarta el evento y confirma recepción.
- **5a. Notificación duplicada de un pago ya aplicado a la orden:** El sistema reconoce que el pago ya fue procesado, no altera datos ni reenvía correos y confirma recepción.
- **5b. Pago aprobado no aplicable** *(orden inexistente, importe abonado insuficiente, orden ya cancelada/vencida o segundo pago distinto sobre una orden ya pagada)*: El sistema solicita automáticamente el reembolso de ese cobro a **Mercado Pago** para no retener fondos indebidamente; si el reembolso falla, responde error temporal para reintento.
- **5c. Pago rechazado, cancelado o expirado:** Si la orden continúa pendiente y el evento corresponde a su cobro, el sistema la marca como cancelada, limpia cualquier seguimiento logístico previo y restituye atómicamente las existencias reservadas.
- **5d. Pago reembolsado o con contracargo:** Si la orden está pendiente o pagada y corresponde al pago registrado, el sistema la marca como reembolsada, limpia el seguimiento logístico y restituye atómicamente las existencias; únicamente si esta transición se concretó efectivamente (evitando reenvíos ante notificaciones duplicadas) y el Cliente posee correo electrónico registrado, programa en segundo plano tras confirmar la transacción el envío del comprobante PDF adjunto con sello `ANULADO - REEMBOLSADO` junto con su enlace de descarga mediante **Servicio de Correo SMTP**.
- **5e. Pago aún en proceso, pendiente o autorizado sin liquidar:** El sistema mantiene la orden en estado pendiente conservando la reserva de inventario y confirma recepción.
- **8a. Cliente sin correo electrónico registrado o falla de entrega SMTP:** El sistema registra la advertencia operativa sin revertir la transición ya confirmada ni impedir la confirmación de recepción hacia **Mercado Pago**.

---

### CU-03: Liberar Órdenes Pendientes Expiradas (TTL 30 min)

- **Actor principal:** Temporizador / Sistema.
- **Actores secundarios:** Ninguno.
- **Precondiciones:**
  1. El planificador interno de tareas periódicas está activo y ejecuta el proceso cada 5 minutos sin solapamiento entre ejecuciones simultáneas.
- **Garantías de éxito (Postcondiciones):**
  1. Todas las órdenes que permanecieron pendientes por más de 30 minutos desde su creación pasan a estado cancelado.
  2. Las existencias reservadas por cada orden vencida quedan restituidas íntegra y atómicamente.
  3. Las órdenes confirmadas como pagadas antes de adquirir el bloqueo no resultan afectadas.

#### Escenario principal de éxito
1. El **Temporizador / Sistema** inicia el ciclo periódico de liberación de reservas vencidas.
2. El sistema determina el instante límite restando 30 minutos al horario actual.
3. El sistema identifica todas las órdenes en estado pendiente cuya fecha de creación sea anterior al instante límite, ordenadas cronológicamente por identificador.
4. Para cada orden expirada, el sistema ejecuta una transacción atómica independiente adquiriendo bloqueo exclusivo sobre la orden y los productos involucrados en orden determinista.
5. Dentro del bloqueo, el sistema revalida que la orden siga pendiente, suma nuevamente las cantidades reservadas al inventario de cada producto, actualiza la orden a estado cancelado y limpia cualquier estado logístico.
6. El sistema registra en el historial operativo el total de órdenes compensadas.

#### Extensiones (Flujos alternativos y excepciones)
- **3a. No existen órdenes pendientes vencidas:** El ciclo concluye normalmente sin modificar registros.
- **5a. La orden fue pagada o cancelada concurrentemente antes del bloqueo:** Al revalidar su estado, el sistema detecta que ya no está pendiente, omite la compensación y continúa con la siguiente orden.
- **5b. Error técnico al compensar una orden puntual:** El sistema revierte únicamente la transacción fallida, registra el incidente y continúa procesando el resto de las órdenes vencidas.

---

### CU-04: Gestionar Catálogo, Banners e Importación Masiva (`.xlsx`)

- **Actor principal:** Administrador.
- **Actores secundarios:** Ninguno.
- **Precondiciones:**
  1. El Administrador cuenta con credenciales válidas de administración para todas las operaciones de escritura sobre productos, galería de imágenes, banners promocionales, importación masiva y categorías.
- **Garantías de éxito (Postcondiciones):**
  1. El catálogo refleja fielmente las altas, modificaciones (incluyendo marca, envío gratis, cuotas sin interés, alícuota de IVA y especificaciones técnicas agrupadas), ajustes de existencias, bajas lógicas, cambios en galería multi-imagen (hasta 6 imágenes con orden explícito), administración de categorías y gestión de banners promocionales ejecutados.
  2. En importaciones masivas, todas las filas válidas quedan persistidas (creando productos nuevos o actualizando productos activos existentes con sus especificaciones técnicas, datos fiscales/comerciales y múltiples imágenes por URL sin duplicados hasta el tope de 6) con sus categorías resueltas o creadas automáticamente, informando el detalle de cada fila rechazada sin descartar las filas correctas.

#### Escenario principal de éxito
1. El Administrador se autentica con credenciales válidas y selecciona la operación de gestión de catálogo o banners deseada (ejecutando uno de los **Subflujos A–H** detallados a continuación).
2. El sistema valida las reglas de negocio aplicables a la operación elegida.
3. El sistema persiste los cambios y devuelve el estado actualizado del catálogo, banners o el resumen de la operación ejecutada.

#### Subflujos de gestión del catálogo y banners

- **Subflujo A — Alta individual de producto:**
  1. El Administrador proporciona nombre, precio, existencias iniciales (10 por defecto), categoría opcional, descripción, atributos comerciales y fiscales opcionales (marca, beneficio de envío gratis, cuotas sin interés permitidas y alícuota de IVA), especificaciones técnicas agrupadas (manualmente o desde plantillas) y hasta **6 imágenes** combinando archivos locales admitidos y/o URLs externas válidas.
  2. El sistema valida las reglas de negocio, registra el producto como vigente y almacena su colección ordenada de imágenes sin duplicados (la primera en índice `0` actúa como imagen principal).

- **Subflujo B — Modificación de producto y gestión de orden/imagen principal de galería:**
  1. El Administrador selecciona un producto existente y suministra los atributos a actualizar (nombre, precio, existencias, categoría o vuelta a `"General"`, descripción, marca, envío gratis, cuotas sin interés, alícuota de IVA, especificaciones técnicas o estado de vigencia), la secuencia ordenada de imágenes existentes a conservar (permitiendo elegir cuál ocupa la posición principal `0` y eliminar descartadas) y eventuales imágenes nuevas (archivos locales y/o URLs externas, sin superar 6 en total).
  2. El sistema actualiza los atributos del producto, elimina las imágenes descartadas (registro y archivo local cuando corresponda), reordena las conservadas asignando índice `0` a la imagen principal y añade las nuevas sin duplicar URLs hasta el límite de 6.

- **Subflujo C — Ajuste directo de existencias:**
  1. El Administrador selecciona un producto e indica la nueva cantidad de inventario disponible (entero mayor o igual a cero).
  2. El sistema actualiza el inventario del producto.

- **Subflujo D — Baja lógica de producto:**
  1. El Administrador solicita retirar un producto del catálogo.
  2. El sistema marca el producto como no vigente sin destruir su registro físico, ocultándolo de la tienda pública y preservando la integridad histórica de las órdenes pasadas.

- **Subflujo E — Gestión de categorías:**
  1. **Alta de categoría:** El Administrador proporciona un nombre no vacío distinto de `"General"`; el sistema verifica que no exista otra categoría con el mismo nombre (sin distinguir mayúsculas ni minúsculas) y la registra asignándole la siguiente posición correlativa única de visualización.
  2. **Renombrar categoría:** El Administrador selecciona una categoría existente e indica el nuevo nombre; el sistema elimina espacios sobrantes en los extremos, valida que no sea vacío, distinto de `"General"` ni duplique el nombre de otra categoría (sin distinguir mayúsculas ni minúsculas) y actualiza el nombre conservando el orden y los productos asociados.
  3. **Reordenar categorías:** El Administrador define el nuevo orden relativo y el sistema persiste la secuencia correlativa actualizada.
  4. **Eliminar categoría:** El Administrador selecciona una categoría existente para eliminarla; el sistema desvincula atómicamente todos los productos asociados (tanto vigentes como dados de baja lógica) para que pasen a la categoría virtual `"General"`, elimina la categoría y entrega los datos mínimos de compensación (nombre, posición de orden y productos desvinculados) para permitir deshacer la operación en la sesión activa.
  5. **Deshacer último cambio de categoría (`Ctrl+Z` / acción Deshacer):** Durante la sesión administrativa activa, el Administrador puede revertir en orden inverso (LIFO) el último alta, reordenamiento, renombrado o eliminación de categoría ejecutado:
     - Si la última acción fue un **renombrado**, el sistema restaura el nombre anterior de la categoría.
     - Si la última acción fue una **eliminación**, el sistema recrea la categoría con su nombre y posición de orden previos y reasocia únicamente los productos que aún permanezcan sin categoría (`"General"`), sin sobreescribir productos que hayan sido reasignados manualmente a otra categoría mientras tanto.

- **Subflujo F — Importación masiva desde planilla `.xlsx` (multi-imagen y especificaciones técnicas):**
  1. El Administrador suministra un archivo de hoja de cálculo en formato `.xlsx`.
  2. El sistema valida que el archivo tenga extensión `.xlsx`, no esté vacío, normaliza las cabeceras y comprueba la presencia obligatoria de las columnas de nombre y precio, admitiendo como columnas opcionales descripción, stock, categoría, marca, envío gratis, cuotas sin interés, alícuota de IVA, especificaciones técnicas (en formato estructurado o texto por grupos) y múltiples URLs de imagen (en la columna principal separadas por barra vertical `|` o salto de línea, además de columnas adicionales de imagen `2` a `6`).
  3. El sistema procesa cada fila con aislamiento transaccional independiente por fila: valida todos los campos obligatorios y opcionales, busca o crea automáticamente la categoría indicada sin distinguir mayúsculas ni minúsculas (dejando sin categoría / `"General"` si se omite o indica `"General"`), y crea el producto vigente o actualiza el producto vigente homónimo incorporando las URLs de imagen nuevas sin duplicados hasta completar el máximo de **6 imágenes** por producto.
  4. Al concluir, el sistema confirma todas las filas válidas y devuelve un resumen con total de filas leídas, productos creados, productos actualizados, cantidad de errores y el detalle de cada fila rechazada (número de fila, nombre y motivo).
  *(Esta operación masiva queda explícitamente excluida del deshacer rápido `Ctrl+Z`.)*

- **Subflujo G — Deshacer último cambio de producto (`Ctrl+Z` / acción Deshacer):**
  1. Durante la sesión administrativa activa y dentro de la sección de inventario de productos (con pila independiente de categorías y órdenes), el Administrador solicita revertir el último cambio de producto (alta como baja lógica, edición de atributos de negocio, ajuste de existencias o baja lógica).
  2. El sistema adquiere bloqueo exclusivo sobre el producto objetivo y aplica la compensación segura:
     - Si la acción incluyó un cambio de **existencias**, aplica la diferencia relativa (*delta*) sobre el stock actual —nunca sobrescritura absoluta— para preservar ventas o restituciones concurrentes.
     - Si la acción fue una **baja lógica**, reactiva la vigencia del producto.
     - Si la acción fue una **edición de atributos**, restaura nombre, precio, descripción, marca, envío gratis, cuotas sin interés, alícuota de IVA, especificaciones técnicas y categoría previa (si la categoría anterior sigue existiendo; en caso contrario mantiene `"General"`). Los archivos de imagen ya eliminados físicamente del almacenamiento no se recuperan.

- **Subflujo H — Gestión de banners promocionales:**
  1. **Alta de banner:** El Administrador proporciona título obligatorio, placa visual panorámica recomendada `4:1` (mediante archivo gráfico admitido de hasta 5 MB o URL válida), enlace de destino opcional (ruta interna de la tienda o enlace externo) y estado inicial (activo por defecto); el sistema asigna el siguiente orden correlativo único y persiste el banner.
  2. **Edición y activación/pausa:** El Administrador actualiza título, enlace, visibilidad (`activo`) o reemplaza la imagen del banner (eliminando el archivo local anterior si fue sustituido).
  3. **Reordenamiento:** El Administrador define el nuevo orden de aparición en el carrusel y el sistema normaliza y persiste la secuencia correlativa.
  4. **Eliminación:** El Administrador elimina un banner existente; el sistema borra el registro, limpia su imagen local del almacenamiento si correspondía y renormaliza el orden restante.

#### Extensiones (Flujos alternativos y excepciones)
- **A1/B1. Imagen con formato no admitido, URL inválida o exceso sobre 6 imágenes:** Los archivos con extensión no permitida se descartan con advertencia; las URLs externas con esquema inválido se rechazan; cualquier imagen que exceda el tope de 6 por producto se omite preservando las 6 primeras.
- **A2/B2. Cuotas sin interés, alícuota de IVA o especificaciones técnicas inválidas:** El sistema rechaza la operación informando el error de validación sin alterar datos persistidos.
- **B3/C1/D1. Producto inexistente:** El sistema rechaza la operación informando que el producto no existe.
- **C2. Existencias negativas:** El sistema rechaza el ajuste por violar la regla de inventario no negativo.
- **E1. Categoría inexistente al renombrar o eliminar:** El sistema rechaza la operación informando que la categoría solicitada no existe.
- **E2. Nombre de categoría vacío, reservado (`"General"`) o duplicado (sin distinguir mayúsculas ni minúsculas) al crear, renombrar o restaurar:** El sistema rechaza la operación sin modificar la estructura de categorías.
- **E3. Conflicto parcial o imposibilidad al deshacer:** Si al restaurar una categoría eliminada su nombre ya fue tomado por otra categoría, el sistema rechaza la restauración; si algunos productos originales ya fueron reasignados a otra categoría, el sistema restaura los restantes e informa cuántos productos se reasociaron y cuántos se omitieron.
- **F1. Archivo inválido, vacío o sin columnas obligatorias:** El sistema rechaza toda la importación sin modificar la base de datos.
- **F2. Fila individual con datos inválidos (nombre vacío, precio o stock negativo/no numérico, cuota o alícuota IVA no permitida, especificaciones malformadas o URL inválida):** El sistema revierte únicamente esa fila, registra el error en el reporte y continúa con las filas restantes.
- **G1. Conflicto de inventario al deshacer cambio de producto:** Si aplicar la compensación relativa (*delta*) de existencias dejaría el stock del producto por debajo de cero debido a ventas concurrentes, el sistema rechaza la reversión sin alterar el producto ni sus existencias.
- **G2. Categoría previa eliminada al revertir edición de producto:** El sistema restaura los restantes atributos del producto, conserva su asignación a `"General"` e informa la omisión de la categoría eliminada.
- **H1. Banner inexistente o archivo de banner fuera de formato/límite de 5 MB:** El sistema rechaza la operación sin modificar los banners existentes.

---

### CU-05: Gestionar Órdenes, Logística y Comprobantes PDF

- **Actor principal:** Administrador.
- **Actores secundarios:** Servicio de Correo SMTP *(para reenvío manual de comprobantes PDF al Cliente)*.
- **Precondiciones:**
  1. El Administrador cuenta con credenciales válidas de administración.
  2. Existe al menos una orden registrada en el sistema.
- **Garantías de éxito (Postcondiciones):**
  1. Las transiciones comerciales y logísticas aplicadas respetan el ciclo de vida válido de la orden (restituyendo existencias cuando se cancela manualmente una orden pendiente).
  2. Los comprobantes de compra (y sus reenvíos manuales por correo al Cliente) y las etiquetas térmicas de despacho se generan dinámicamente en formato PDF con la información fiel de la orden.
  3. Las órdenes no concretadas eliminadas físicamente dejan de existir en el sistema garantizando la restitución previa de sus existencias reservadas cuando aún se encontraban pendientes (sin duplicar la devolución si ya estaban canceladas).

#### Escenario principal de éxito
1. El Administrador se autentica con credenciales válidas, consulta el listado de órdenes registradas y selecciona una orden específica.
2. El Administrador ejecuta alguno de los **Subflujos A–E** según la operación administrativa o logística requerida.
3. El sistema valida las reglas de negocio correspondientes, ejecuta la operación y entrega el resultado o documento generado.

#### Subflujos de gestión de órdenes y comprobantes

- **Subflujo A — Actualización de estado comercial de la orden:**
  1. El Administrador solicita cambiar el estado comercial de la orden a uno de los valores permitidos (pagada, enviada, entregada o cancelada).
  2. El sistema bloquea exclusivamente la orden, verifica que la transición solicitada sea válida (pendiente a pagada, pendiente a cancelada, pagada a enviada o enviada a entregada) y aplica el cambio.
  3. Si la transición es de pendiente a cancelada, el sistema además restituye atómicamente las existencias reservadas y limpia cualquier seguimiento logístico previo.

- **Subflujo B — Actualización y deshacer de estado logístico de envío:**
  1. Para una orden en estado comercial pagada o enviada, el Administrador registra el avance logístico (Preparando, Listo para Retiro, Enviado o Entregado).
  2. El sistema verifica la elegibilidad comercial de la orden bajo bloqueo exclusivo y actualiza su seguimiento logístico.
  3. **Deshacer último cambio logístico (`Ctrl+Z` / acción Deshacer):** Dentro de la sección de órdenes de la sesión activa (pila independiente), el Administrador puede revertir el último cambio de estado logístico; el sistema verifica bajo bloqueo exclusivo que la orden siga siendo elegible (pagada o enviada) y que no haya sido modificada concurrentemente antes de restaurar el estado logístico anterior. *(Ni la eliminación física del Subflujo E ni los reembolsos de `CU-06` admiten deshacer.)*

- **Subflujo C — Emisión y reenvío por correo de comprobante de compra interno no fiscal (PDF A4 con desglose Ley 27.743):**
  1. **Descarga directa:** El Administrador solicita el comprobante de compra en formato PDF de una orden elegible (pagada, enviada, entregada o reembolsada).
  2. El sistema verifica la elegibilidad comercial de la orden, recupera los datos del cliente, modalidad y dirección de entrega, líneas de detalle con precios históricos congelados, costo de envío, total y referencia de pago, y genera dinámicamente un documento PDF A4 descargable con numeración derivada, importes en formato monetario argentino (`ARS`), bloque informativo de **Transparencia Fiscal (Ley 27.743)** (`Subtotal sin Impuestos Nacionales` e `IVA contenido estimado`), leyenda obligatoria de comprobante interno no fiscal y sello `ANULADO - REEMBOLSADO` cuando la orden se encuentre reembolsada (sin modificar registros persistidos).
  3. **Reenvío manual por correo al Cliente:** Alternativamente, el Administrador solicita reenviar el comprobante de una orden elegible al correo electrónico registrado del Cliente. El sistema verifica la elegibilidad comercial de la orden y la presencia de correo electrónico del Cliente, genera dinámicamente el PDF (con desglose Ley 27.743 y sello `ANULADO - REEMBOLSADO` si la orden está reembolsada), lo despacha adjunto junto con el enlace de descarga mediante **Servicio de Correo SMTP** y confirma el envío al Administrador sin modificar registros persistidos.

- **Subflujo D — Emisión de etiqueta térmica de envío (PDF 100 × 150 mm):**
  1. El Administrador solicita la etiqueta logística de despacho para una orden.
  2. El sistema genera dinámicamente un documento PDF en formato térmico de 100 × 150 mm con número y fecha de orden, modalidad de entrega, destinatario, teléfono, domicilio completo (o leyenda de retiro en local), código postal, indicaciones y código de control de envío.

- **Subflujo E — Eliminación física de órdenes no concretadas:**
  1. El Administrador solicita eliminar definitivamente una orden en estado pendiente o cancelado.
  2. El sistema adquiere bloqueo exclusivo sobre la orden y verifica que su estado sea pendiente o cancelado.
  3. Si la orden se encuentra en estado pendiente, el sistema restituye atómicamente las existencias reservadas a cada producto involucrado antes de eliminarla.
  4. Si la orden ya se encontraba en estado cancelado, el sistema omite la devolución de inventario (ya realizada al cancelarse) para evitar una doble restitución.
  5. El sistema elimina físicamente la orden junto con sus líneas de detalle en cascada dentro de la misma transacción.

#### Extensiones (Flujos alternativos y excepciones)
- **A1. Estado desconocido o transición prohibida** *(ej. cancelar una orden ya pagada, retroceder desde entregada o modificar una orden cancelada o reembolsada)*: El sistema rechaza el cambio sin alterar la orden.
- **B1. Estado logístico inválido u orden no elegible** *(orden pendiente, cancelada, reembolsada o entregada)*: El sistema rechaza la actualización indicando que la orden no admite gestión logística.
- **B2. Orden modificada concurrentemente o ya no elegible al deshacer estado logístico:** Si la orden dejó de estar en estado pagada o enviada (por ejemplo, fue reembolsada o entregada) o su seguimiento logístico cambió por otra operación concurrente, el sistema rechaza la reversión sin alterar la orden.
- **C1/D1/E1. Orden inexistente:** El sistema informa que la orden solicitada no existe.
- **C2. Orden en estado pendiente o cancelado al emitir o reenviar comprobante:** El sistema rechaza la operación por conflicto de estado comercial al no existir un pago confirmado.
- **C3. Cliente sin correo electrónico registrado o falla del servicio de correo al reenviar comprobante:** Si la orden no posee correo de destinatario o el envío falla en **Servicio de Correo SMTP**, el sistema rechaza la solicitud informando el motivo al Administrador sin modificar datos de la orden.
- **E2. Intento de eliminar una orden pagada, enviada, entregada o reembolsada:** El sistema rechaza la eliminación para preservar la integridad contable y de auditoría.

---

### CU-06: Procesar Reembolso

- **Actor principal:** Administrador.
- **Actores secundarios:** Mercado Pago, Servicio de Correo SMTP.
- **Precondiciones:**
  1. El Administrador cuenta con credenciales válidas de administración.
  2. La orden existe, posee un pago registrado en Mercado Pago y se encuentra en estado comercial pagada.
- **Garantías de éxito (Postcondiciones):**
  1. Mercado Pago aprueba y ejecuta el reembolso total del cobro asociado.
  2. Las existencias de todos los productos incluidos en la orden quedan restituidas atómicamente.
  3. La orden pasa a estado reembolsada y su seguimiento logístico se limpia.
  4. Tras confirmarse definitivamente el reembolso, el sistema intenta enviar de forma no bloqueante al correo electrónico registrado del Cliente el comprobante PDF adjunto con sello `ANULADO - REEMBOLSADO` junto con su enlace de descarga, informando al Administrador si el correo pudo entregarse (una falla del servicio de correo nunca revierte el reembolso).

#### Escenario principal de éxito
1. El Administrador solicita el reembolso de una orden pagada.
2. El sistema inicia una transacción atómica y adquiere bloqueo exclusivo sobre la orden.
3. El sistema verifica que la orden exista, tenga un pago asociado registrado y se encuentre en estado pagada.
4. El sistema solicita el reembolso total del cobro a **Mercado Pago** y verifica su aceptación.
5. El sistema agrupa las cantidades por producto de todas las líneas de la orden en orden determinista y restituye dichas cantidades al inventario disponible de cada producto.
6. El sistema marca la orden como reembolsada, limpia cualquier seguimiento logístico y confirma la transacción.
7. Una vez confirmada la transacción, si el Cliente posee correo electrónico registrado, el sistema genera el comprobante PDF con sello `ANULADO - REEMBOLSADO` y lo despacha adjunto junto con el enlace de descarga mediante **Servicio de Correo SMTP**, informando al Administrador tanto el éxito del reembolso como si el comprobante fue enviado por correo.

#### Extensiones (Flujos alternativos y excepciones)
- **3a. Orden inexistente o sin pago registrado:** El sistema revierte la transacción e informa que no es posible reembolsar la orden.
- **3b. Orden ya reembolsada anteriormente:** El sistema responde de manera idempotente confirmando que la orden ya estaba reembolsada, sin invocar nuevamente a **Mercado Pago**, sin sumar existencias por duplicado y sin reenviar el correo automáticamente.
- **3c. Orden en estado no reembolsable** *(pendiente, enviada, entregada o cancelada)*: El sistema rechaza la operación por conflicto de estado.
- **4a. Falla de comunicación o rechazo del reembolso por Mercado Pago:** El sistema revierte íntegramente la transacción manteniendo intactos tanto el estado de la orden como el inventario e informa el error de la pasarela.
- **7a. Cliente sin correo registrado o falla de entrega en Servicio de Correo SMTP:** El reembolso permanece confirmado y definitivo; el sistema registra el incidente e informa al Administrador que el comprobante no pudo enviarse por correo (pudiendo reintentarlo posteriormente mediante el reenvío manual de **CU-05**).

---

### CU-07: Monitorear y Alertar Stock Bajo (`< 5`) y Agotado (`== 0`)

- **Actor principal:** Temporizador / Sistema *(y evaluación reactiva tras confirmar un pago en **CU-02**)*.
- **Actores secundarios:** Servicio de Correo SMTP.
- **Precondiciones:**
  1. Existen credenciales válidas de correo electrónico y un buzón destinatario de alertas configurado.
  2. El umbral mínimo oficial de inventario está definido en 5 unidades (stock bajo estrictamente menor a 5 unidades; producto agotado exactamente en 0 unidades).
- **Garantías de éxito (Postcondiciones):**
  1. Se identifican todos los productos vigentes cuyas existencias se encuentren por debajo del umbral oficial.
  2. El Administrador recibe la notificación electrónica correspondiente (reporte consolidado diario o alerta individual en tiempo real) sin alterar el inventario ni el estado de vigencia de los productos.

#### Escenario principal de éxito (Modo periódico — Revisión diaria)
1. El **Temporizador / Sistema** inicia el control diario de existencias (programado a las 08:00 o ejecutado mediante tarea programada externa).
2. El sistema consulta todos los productos vigentes cuyas existencias sean estrictamente menores a 5 unidades (abarcando tanto productos con 1 a 4 unidades como productos agotados con 0 unidades), ordenados de menor a mayor disponibilidad.
3. Al detectar uno o más productos críticos, el sistema compone un reporte consolidado con identificador, nombre, categoría y existencias actuales, resaltando como críticos aquellos sin existencias.
4. El sistema envía el reporte al buzón de alertas mediante **Servicio de Correo SMTP** y registra el resultado.

#### Escenario alternativo principal (Modo reactivo — Tras confirmación de pago en CU-02)
1. Al confirmarse un pago aprobado en **CU-02**, el sistema inspecciona las existencias remanentes de cada producto de la orden.
2. Si un producto quedó con 0 unidades disponibles, el sistema despacha en segundo plano una alerta crítica de **Producto Agotado** mediante **Servicio de Correo SMTP**, informando que el artículo permanecerá oculto del catálogo público hasta reponer existencias sin darlo de baja lógica.
3. Si un producto quedó entre 1 y 4 unidades disponibles, el sistema despacha en segundo plano una alerta individual de **Stock Bajo** mediante **Servicio de Correo SMTP**.
4. Si el producto conserva 5 o más unidades, no se emite ninguna alerta.

#### Extensiones (Flujos alternativos y excepciones)
- **2a. Ningún producto vigente por debajo del umbral:** El control finaliza normalmente sin emitir correo electrónico.
- **4a. Credenciales de correo ausentes o falla de entrega SMTP:** El sistema registra el error operativo sin interrumpir el procesamiento de ventas ni modificar datos del catálogo.

---

## 3. Casos de Uso en Formato Breve

### CU-08: Consultar Catálogo, Filtrado Facetado y Compartir Producto
- **Actor principal:** Cliente.
- **Descripción breve:** El Cliente explora la tienda pública encabezada por el **carrusel de banners promocionales activos** (oculto durante búsquedas por texto) y el catálogo de productos vigentes con existencias disponibles. Puede filtrar mediante **facetas combinables** —categoría física o categoría virtual `"General"`, término de búsqueda, rango de precios (`Min`/`Max`), toggles (*Cuotas sin interés*, *Envío gratis*, *Retiro inmediato*), multiselección de cuotas (`3`, `6`, `9`, `12`, `18`) y multiselección de marcas con contadores dinámicos `(N)`— y ordenar por relevancia, precio ascendente/descendente o últimos ingresos. Cada tarjeta y ficha exhibe el precio final en ARS, el **Precio sin Impuestos Nacionales** (Ley 27.743) y las cuotas sin interés calculadas cuando correspondan. Al abrir la ficha detallada del producto (PDP), visualiza su **galería ordenada de hasta 6 imágenes** (con miniaturas, zoom y lightbox), especificaciones técnicas destacadas en tarjetas y acordeones desplegables (con fallback a Descripción abierta si no hay especificaciones cargadas), estimador de envío y **menú para compartir el producto** (WhatsApp, Telegram o copiar enlace) respaldado por metadatos sociales (Open Graph) con foto principal, nombre y precio. Los productos dados de baja lógica nunca se exhiben y los productos sin existencias permanecen ocultos en el catálogo estándar.

### CU-09: Consultar Métricas de Ventas
- **Actor principal:** Administrador.
- **Descripción breve:** El Administrador autenticado consulta los indicadores comerciales del negocio para evaluar el desempeño de ventas. El sistema agrega únicamente las órdenes en estados comerciales efectivos (pagadas, enviadas o entregadas) y devuelve dos resúmenes: la evolución de ingresos diarios durante los últimos 30 días y el ranking de los 3 productos más vendidos por cantidad de unidades acumuladas, excluyendo órdenes pendientes, canceladas o reembolsadas.

### CU-10: Gestionar Lista de Favoritos
- **Actor principal:** Cliente.
- **Descripción breve:** El Cliente puede marcar o desmarcar productos como favoritos directamente desde el catálogo, la sección de productos relacionados o la ficha detallada del producto, sin requerir autenticación. La selección de identificadores favoritos se persiste localmente en el dispositivo del Cliente. Al consultar su lista de favoritos, el sistema contrasta los identificadores guardados contra el catálogo vigente para exhibir precios y existencias actualizados en tiempo real, descartando automáticamente productos inexistentes o dados de baja lógica, y permitiendo quitar favoritos, limpiar la lista o agregar productos disponibles directamente al carrito de compras. *(En la tienda orientada al Cliente, la vista de historial y seguimiento se presenta bajo la denominación **"Mis Compras"**, manteniéndose **"Pedidos"** exclusivamente para el panel de administración.)*
