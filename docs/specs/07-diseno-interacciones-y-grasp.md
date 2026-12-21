# 07 — Diseño de Interacciones, Patrones GRASP y GoF (Caja Blanca — ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Diseño de Objetos, los 9 Patrones **GRASP** y Diagramas de Secuencia de Diseño (DSD — Caja Blanca) según **Craig Larman** (*Applying UML and Patterns*), complementados con patrones **GoF**.  
> **Propósito:** Diagnosticar las tensiones estructurales del diseño actual y definir el plano modular objetivo (capas, responsabilidades y colaboraciones entre objetos) para guiar futuras refactorizaciones sin perder ninguna invariante ni garantía ACID definida en [03-contratos-operacion.md](./03-contratos-operacion.md) y [04-estados-y-reglas.md](./04-estados-y-reglas.md).

---

## 1. Diagnóstico del Diseño Actual vs. Diseño Modular Objetivo

### 1.1 Tensiones GRASP en el estado actual
Actualmente, [backend/app/main.py](../../backend/app/main.py) concentra **~4.237 líneas** (7 modelos ORM y 43 endpoints), aunque la emisión de comprobantes PDF A4 con `fpdf2`, formato ARS, desglose Ley 27.743 y tokens HMAC ya fue extraída a [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py). Aún coexisten en `main.py` responsabilidades ortogonales: definición de modelos ORM, esquemas Pydantic, endpoints HTTP, reglas de negocio transaccionales, integraciones externas (Mercado Pago, `FastMail`) y programación de tareas (`AsyncIOScheduler`). Esto tensiona directamente los siguientes principios de Larman:

- **Baja Cohesión (*High Cohesion* vulnerado):** Un único módulo cambia tanto si se altera una plantilla HTML de correo, una etiqueta térmica PDF, un filtro de métricas, un banner o una regla de bloqueo `FOR UPDATE` sobre stock.
- **Alto Acoplamiento (*Low Coupling* tensionado):** Los controladores HTTP invocan directamente al SDK concreto `mercadopago.SDK`, a `psycopg2.connect(...)` (aún presente en el endpoint legado `mis-pedidos`, aunque `reembolsar_orden` ya fue unificado sobre SQLAlchemy) y al singleton `fm` (`FastMail`), dificultando pruebas unitarias puras sin *monkeypatching* sobre el módulo principal.
- **Protección frente a variaciones (*Protected Variations* parcial):** Si bien [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py), [backend/app/andreani.py](../../backend/app/andreani.py) y [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) ya encapsulan la firma HMAC, la cotización logística y los comprobantes PDF A4, Mercado Pago y el envío SMTP siguen acoplados directamente dentro de la lógica de órdenes, y `andreani.py` resuelve el modo *mock* vs. API real mediante condicionales internos en vez de despacho polimórfico.
- **Riesgo de divergencia en reglas críticas:** La coexistencia de `APScheduler` con [backend/verificar_stock.py](../../backend/verificar_stock.py) favorece regresiones si no existe un único servicio dueño de cada invariante (como ya evidenció la unificación en `_restaurar_stock_items` y `comprobante_pdf.py`).

### 1.2 Arquitectura modular objetivo (Backend) y arquitectura modular ya aplicada (Frontend)

Para resolver estas tensiones preservando intacto el contrato externo de la API y la suite de pruebas (`96 passed` en [backend/tests/](../../backend/tests/)), el diseño objetivo organiza `backend/app/` en capas cohesionadas con inversión de dependencias sobre puertos, complementando la modularización ya existente en `frontend/src/`:

```text
backend/app/
├── main.py                        # Ensamblaje FastAPI, middlewares, lifespan (composition root)
├── comprobante_pdf.py             # [Ya extraido] Comprobante A4 fpdf2 (ARS + Ley 27.743 + ANULADO) y HMAC comprobanteToken
├── core/
│   └── config.py                  # Settings tipados y variables de entorno
├── db/
│   └── session.py                 # Engine SQLAlchemy, pool de conexiones y SessionLocal
├── scheduler/
│   └── jobs.py                    # AsyncIOScheduler: liberacion TTL (30 min) y stock diario (08:00)
├── security/
│   ├── admin_auth.py              # Dependencia verificar_admin (evolutivo a JWT)
│   └── webhook_signature.py       # WebhookSignatureVerifier (HMAC Mercado Pago)
├── models/                        # Entidades SQLAlchemy (Categoria, Producto, ProductoImagen, Orden, ItemOrden, Usuario, Banner)
├── schemas/                       # DTOs Pydantic de entrada/salida (OrdenCreate, EstadoPagoOut, BannerOut, etc.)
├── routers/                       # Controladores HTTP (GRASP Controller): delgados, sin SQL ni reglas
│   ├── catalogo_router.py         # Productos, galeria 0..6, categorias, banners, importacion .xlsx
│   ├── ordenes_router.py          # Checkout, estado-pago, gestion admin, comprobantes PDF, reembolsos
│   ├── webhooks_router.py         # Recepcion y delegacion de webhooks firmados
│   └── metricas_router.py         # Dashboard de ingresos y top productos
├── services/                      # Pure Fabrication: coordinacion transaccional ACID y flujos
│   ├── orden_service.py           # Ciclo de vida de Orden (crearOrden, transiciones, eliminarOrden)
│   ├── inventario_service.py      # Unico dueno de reserva y restitucion FOR UPDATE + monitoreo < 5
│   ├── pago_service.py            # Confirmacion idempotente de pagos, reembolso automatico y manual
│   ├── catalogo_service.py        # Alta/edicion/baja logica, galeria 0..6, banners, specs JSONB, Excel upsert
│   ├── documento_service.py       # Fachada sobre comprobante_pdf.py (A4 Ley 27.743) + etiqueta 100x150 mm (fpdf2)
│   └── notificacion_service.py    # Orquestacion de alertas de venta, stock bajo/agotado y comprobantes PDF adjuntos
├── repositories/                  # Acceso a datos y bloqueos pesimistas (SQLAlchemy)
│   ├── orden_repository.py        # CRUD de Orden/ItemOrden, idempotencia, consultas FOR UPDATE
│   ├── producto_repository.py     # Bloqueo ordenado por Producto.id, filtros facetados, stock < 5
│   ├── banner_repository.py       # Listado publico/admin y reordenamiento correlativo de Banner
│   └── cliente_repository.py      # Busqueda y alta idempotente de Cliente por email
└── gateways/                      # Puertos (Protocol) y Adaptadores GoF polimorficos
    ├── ports.py                   # PasarelaPagoPort, LogisticaPort, CorreoPort
    ├── mercadopago_adapter.py     # MercadoPagoAdapter (implementa PasarelaPagoPort)
    ├── andreani_adapter.py        # AndreaniRealAdapter / AndreaniMockAdapter (LogisticaPort)
    └── fastmail_adapter.py        # FastMailAdapter (implementa CorreoPort)

frontend/src/ (modularizacion real vigente en PDP, Portada y Admin)
├── app/productos/[id]/page.tsx    # Server Component: SSR + generateMetadata (Open Graph / Twitter Cards)
├── lib/config.ts                  # resolveImageUrl (carga hibrida /static local + CDNs externos https://)
├── lib/format.ts                  # formatoARS, calcularPrecioSinImpuestos (Ley 27.743), calcularMontoCuota
└── components/
    ├── ProductoDetalle.tsx        # Contenedor coordinador PDP (breadcrumbs, grid 7/5, Buy Box sticky)
    ├── HeroBannerCarousel.tsx     # Carrusel panoramico 4:1 con autoplay, swipe y ocultamiento ante ?q=
    ├── AdminBannersTab.tsx        # Gestion CRUD + drag-and-drop de banners en /admin
    ├── AdminTechSpecsEditor.tsx   # Editor visual agrupado de especificaciones tecnicas con plantillas
    └── pdp/
        ├── ProductGallery.tsx     # Visor multi-imagen (0..6), zoom hover, lightbox, miniaturas + ShareMenu
        ├── ProductShareMenu.tsx   # Popover flotante aislado (WhatsApp, Telegram, Copiar link)
        ├── ProductSpecsAccordion.tsx # 6 tarjetas destacadas azules + Caracteristicas generales + Descripcion fallback
        ├── ProductTechSpecs.tsx   # Tabla agrupada completa con zebra striping
        ├── ProductPurchasePanel.tsx # Buy Box sticky (precio, Ley 27.743, cuotas, stock, CTAs, envio)
        └── RelatedProducts.tsx    # Grilla de hasta 4 productos relacionados
```

---

## 2. Catálogo de los 9 Patrones GRASP y Patrón GoF Aplicados

| Tipo | Patrón | Responsabilidad asignada en ElectroStore | Justificación de diseño |
| :--- | :--- | :--- | :--- |
| **GRASP** | **Controller** | `OrdenesRouter`, `WebhookRouter`, `CatalogoRouter` (incluye banners e importación `.xlsx`), `MetricasRouter`; y en la capa UI de la PDP, `ProductoDetalle` coordinando `ProductGallery`, `ProductSpecsAccordion` y `ProductPurchasePanel`. | Reciben eventos HTTP o de interfaz, aplican dependencias transversales (`slowapi`, `verificar_admin`, validación Pydantic) y delegan en servicios/componentes especializados sin concentrar lógica acoplada. |
| **GRASP** | **Information Expert** | Entidades de dominio: `Orden` (reglas puras de transiciones válidas, elegibilidad logística/eliminación y cálculo de `montoTotal`), `Producto` (vigencia `activo`, suficiencia de stock, clasificación `< 5` / `== 0`, categoría virtual `"General"`, cálculo de `precioSinImpuestos` Ley 27.743, monto de cuotas y tope de `0..6` imágenes), `BannerPromocional` (visibilidad y orden correlativo), y `comprobante_pdf.py` (formato ARS, desglose fiscal y sello `ANULADO - REEMBOLSADO`). | Asigna cada regla pura al elemento que posee los datos necesarios para evaluarla, evitando modelos anémicos mientras delega la coordinación multi-agregado y bloqueos ACID en servicios (*Pure Fabrication*). |
| **GRASP** | **Creator** | `OrdenService` (crea `Orden` y `ItemOrden` congelando `precioUnitarioHistorico`), `ClienteRepository` (crea `Cliente` por email), `CatalogoService` (crea `Producto`, `ImagenProducto` hasta 6 sin duplicados y `BannerPromocional`) y `comprobante_pdf.py` (genera `ComprobanteInterno` en memoria con `fpdf2`). | Quien valida disponibilidad, congela precios vigentes o posee los datos completos de inicialización es responsable de instanciar cada objeto compuesto. |
| **GRASP** | **Pure Fabrication** | `OrdenService`, `InventarioService`, `PagoService`, `OrdenRepository`, `ProductoRepository`, `BannerRepository`, `ClienteRepository`, `DocumentoService` (`comprobante_pdf.py`), `NotificacionService`, `WebhookSignatureVerifier` y en frontend `resolveImageUrl` (`lib/config.ts`) y `AdminUndoContext`. | Clases/módulos de diseño fuera del modelo conceptual (`01-modelo-dominio.md`) encargados de coordinar transacciones ACID (`FOR UPDATE`), persistencia SQLAlchemy, generación PDF, alertas SMTP, validación HMAC, resolución híbrida de URLs de imagen y pila Undo, preservando la alta cohesión del dominio. |
| **GRASP** | **Low Coupling** | Los servicios (`OrdenService`, `PagoService`, `NotificacionService`) dependen de puertos abstractos (`PasarelaPagoPort`, `LogisticaPort`, `CorreoPort`) y repositorios en lugar de librerías concretas; en la PDP, `ProductShareMenu` opera desacoplado de los eventos de zoom/lightbox de `ProductGallery`, y `ProductSpecsAccordion` reutiliza `ProductTechSpecs` sin acoplar el Buy Box. | Permite evolucionar pasarelas, proveedores logísticos, motores de correo o bloques visuales de la PDP de forma independiente y testear con *fakes/stubs*. |
| **GRASP** | **High Cohesion** | Separación estricta de `InventarioService` (reservas/restituciones y alertas `< 5`), `PagoService` (conciliación/reembolsos), `comprobante_pdf.py` / `DocumentoService` (comprobantes A4 Ley 27.743 + HMAC), `NotificacionService` (correos), `scheduler/jobs.py` (tareas periódicas) y en frontend `ProductGallery`, `ProductShareMenu`, `ProductSpecsAccordion`, `HeroBannerCarousel` y `AdminBannersTab`. | Cada módulo tiene un único motivo de cambio, eliminando el acoplamiento accidental del monolito actual de ~4.237 líneas y evitando componentes monolíticos en la PDP. |
| **GRASP** | **Indirection** | `OrdenRepository`, `ProductoRepository`, `BannerRepository`, `ClienteRepository`, puertos de `gateways/ports.py` y el helper `resolveImageUrl` median entre la lógica de negocio/UI y las tecnologías o orígenes externos (PostgreSQL, Mercado Pago, Andreani, SMTP, `/static/images/` vs. CDNs `https://`). | Desacopla las decisiones del dominio y los componentes visuales de las APIs de terceros, consultas SQL concretas y ubicación física de los activos gráficos. |
| **GRASP** | **Polymorphism** | Implementaciones intercambiables detrás de puertos: `LogisticaPort` (`AndreaniRealAdapter` para QA/Prod vs. `AndreaniMockAdapter` para desarrollo, eliminando ramas condicionales por entorno) y `PasarelaPagoPort` (`MercadoPagoAdapter` vs. adaptadores de prueba o futura pasarela alternativa). | Sustituye condicionales basados en tipo/entorno por despacho polimórfico limpio, facilitando tests y la incorporación de nuevos proveedores sin modificar `OrdenService` ni `PagoService`. |
| **GRASP** | **Protected Variations** | Puntos de variación estables tras interfaces (`PasarelaPagoPort`, `LogisticaPort`, `CorreoPort`, `WebhookSignatureVerifier`, `comprobante_pdf.py` y `resolveImageUrl`). | Protege el núcleo de ElectroStore ante cambios en la API de Mercado Pago, migración de Andreani QA a Producción, cambios de proveedor SMTP, formato de comprobantes fiscales o migración futura de imágenes locales a Object Storage/CDN. |
| **GoF** | **Adapter** | `MercadoPagoAdapter`, `AndreaniRealAdapter` / `AndreaniMockAdapter` y `FastMailAdapter`. | Traducen las interfaces heterogéneas de los SDKs externos (`mercadopago.SDK`, API REST de Andreani, `FastMail`/`MessageSchema`) a los contratos uniformes definidos en `gateways/ports.py`. |

---

## 3. Diagramas de Secuencia de Diseño (DSD — Caja Blanca)

Los siguientes diagramas muestran la colaboración interna entre los objetos de software del diseño modular objetivo para las operaciones críticas definidas en [03-contratos-operacion.md](./03-contratos-operacion.md), empleando la notación uniforme `Puerto (Adaptador)` para las integraciones externas.

---

### 3.1 DSD-01 — `crearOrden` (`CO-01`)

Muestra la resolución idempotente (incluyendo conflicto `409`), la cotización previa en `LogisticaPort (AndreaniAdapter)`, la transacción ACID breve con `FOR UPDATE` en `InventarioService` + `ClienteRepository` + `OrdenRepository` (con `ROLLBACK` ante falta de stock), y la creación posterior de la solicitud de cobro en `PasarelaPagoPort (MercadoPagoAdapter)` fuera del bloqueo de inventario (`ADR-02`).

```mermaid
sequenceDiagram
    participant R as OrdenesRouter
    participant OS as OrdenService
    participant LP as LogisticaPort (AndreaniAdapter)
    participant IS as InventarioService
    participant CR as ClienteRepository
    participant OR as OrdenRepository
    participant PP as PasarelaPagoPort (MercadoPagoAdapter)

    R->>OS: crearOrden(payload, idempotencyKey)
    OS->>OR: buscarPorIdempotencyKey(idempotencyKey)
    OR-->>OS: ordenExistente | None

    alt ordenExistente con enlace de pago vigente
        OS-->>R: OrdenCheckoutDTO(ordenId, enlacePago, comprobanteToken)
    else ordenExistente en estado distinto de pendiente
        OS-->>R: ConflictoEstadoError (409)
    else Orden nueva o reanudacion valida en pendiente
        opt ordenExistente == None y tipoEnvio == envio_domicilio
            OS->>LP: cotizarEnvio(codigoPostal, peso, valor)
            LP-->>OS: CotizacionEnvio(costoEnvio, plazoEstimadoDias)
        end

        opt ordenExistente == None
            Note over OS,OR: Inicio transaccion ACID (BEGIN)
            OS->>IS: reservarStock(cantidadesConsolidadas)
            Note right of IS: SELECT ... FROM productos ORDER BY id FOR UPDATE; valida activo y stock >= cant
            alt Productos activos y stock suficiente
                IS-->>OS: productosBloqueados (stock descontado)
                opt payload.clienteEmail presente
                    OS->>CR: buscarOCrearPorEmail(datosCliente)
                    CR-->>OS: cliente
                end
                OS->>OR: crearOrdenConItems(cliente, items, envio, total, idempotencyKey)
                OR-->>OS: nuevaOrden (estado = pendiente)
                Note over OS,OR: Fin transaccion ACID (COMMIT — libera locks antes de red)
            else Producto inactivo o stock insuficiente
                IS-->>OS: StockInsuficienteError
                Note over OS,OR: ROLLBACK integro (inventario intacto)
                OS-->>R: ErrorDisponibilidad (400)
            end
        end

        opt Reserva confirmada o reanudacion pendiente
            OS->>PP: crearPreferenciaCobro(nuevaOrden, comprobanteToken, ttlMinutos = 30)
            alt Preferencia creada
                PP-->>OS: PreferenciaDTO(preferenciaId, enlacePago)
                OS->>OR: guardarDatosPreferencia(nuevaOrden.id, preferenciaId, enlacePago)
                OR-->>OS: ok
                OS-->>R: OrdenCheckoutDTO(nuevaOrden.id, enlacePago, comprobanteToken)
            else Falla de pasarela (502 / 503)
                PP-->>OS: PasarelaError
                Note over OS: Conserva reserva para reintento idempotente o TTL 30 min
                OS-->>R: ErrorReintentable (502 / 503)
            end
        end
    end
```

---

### 3.2 DSD-02 — `procesarWebhookPago` (`CO-02`)

Muestra la verificación criptográfica temprana en `WebhookSignatureVerifier`, el manejo de errores de comunicación con `PasarelaPagoPort (MercadoPagoAdapter)`, el reembolso automático con verificación de resultado (`200` vs. `503`), la compensación de inventario y el despacho de correos post-commit mediante `NotificacionService` → `CorreoPort (FastMailAdapter)`.

```mermaid
sequenceDiagram
    participant WR as WebhookRouter
    participant WSV as WebhookSignatureVerifier
    participant PS as PagoService
    participant PP as PasarelaPagoPort (MercadoPagoAdapter)
    participant OS as OrdenService
    participant IS as InventarioService
    participant NS as NotificacionService
    participant CP as CorreoPort (FastMailAdapter)

    WR->>WSV: validarFirma(xSignature, xRequestId, dataId)
    alt Firma invalida o dataId inconsistente
        WSV-->>WR: WebhookSignatureError (403)
    else Firma valida
        WSV-->>WR: ok
        WR->>PS: procesarNotificacionPago(paymentId, backgroundTasks)
        PS->>PP: obtenerPagoOficial(paymentId)

        alt Error de comunicacion o respuesta != 200
            PP-->>PS: PasarelaError
            PS-->>WR: ErrorTemporal (503 para reintento)
        else Pago oficial obtenido
            PP-->>PS: PagoExternoDTO(ordenId, estadoPago, montoAbonado)

            alt estadoPago == approved
                Note over PS,OS: Transaccion ACID: SELECT Orden FOR UPDATE
                PS->>OS: confirmarPagoSiPendiente(ordenId, montoAbonado, paymentId)
                alt Confirmada (pendiente -> pagado, monto >= total)
                    OS-->>PS: ResultadoConfirmacion(confirmada = True, orden)
                    Note over PS,OS: COMMIT completado (sin volver a descontar stock)
                    PS->>IS: evaluarAlertasPostVenta(orden.items)
                    IS-->>PS: alertasStock (agotados == 0, bajos < 5)
                    PS->>NS: encolarAlertasYComprobantePostCommit(orden, alertasStock, backgroundTasks)
                    NS-->>CP: enviarCorreosEnBackground(venta, comprobantePDF, stockBajo, stockAgotado)
                    PS-->>WR: ResultadoPago(ok — 200)
                else Ya pagada con mismo paymentId
                    OS-->>PS: ResultadoConfirmacion(yaPagadaMismoPago = True)
                    PS-->>WR: ResultadoPago(already_paid — 200)
                else No aplicable (inexistente, cancelada, monto insuficiente o pago distinto)
                    OS-->>PS: ResultadoConfirmacion(confirmada = False)
                    PS->>PP: crearReembolso(paymentId)
                    alt Reembolso automatico exitoso (200 / 201)
                        PP-->>PS: ok
                        PS-->>WR: ResultadoPago(refunded — 200)
                    else Falla al reembolsar automaticamente
                        PP-->>PS: PasarelaError
                        PS-->>WR: ErrorTemporal (503 para reintento)
                    end
                end
            else estadoPago en rejected, cancelled o expired
                Note over PS,IS: Transaccion ACID: FOR UPDATE Orden + Productos ordenados por ID
                PS->>OS: cancelarYRestituirSiPendiente(ordenId, paymentId)
                OS->>IS: restituirStock(orden.items)
                IS-->>OS: stockRestituido
                OS-->>PS: cancelada
                PS-->>WR: ResultadoPago(cancelled — 200)
            else estadoPago en refunded o charged_back
                Note over PS,IS: Transaccion ACID: FOR UPDATE Orden + Productos ordenados por ID
                PS->>OS: reembolsarYRestituir(ordenId, paymentId)
                OS->>IS: restituirStock(orden.items)
                IS-->>OS: stockRestituido
                OS-->>PS: reembolsada
                opt Transicion real concretada (post-COMMIT)
                    PS->>NS: encolarComprobanteAnulado(orden, backgroundTasks)
                    NS-->>CP: enviarComprobanteAnuladoPDF(orden)
                end
                PS-->>WR: ResultadoPago(refunded — 200)
            else estadoPago en pending, in_process o authorized
                PS-->>WR: ResultadoPago(pending — 200)
            end
        end
    end
```

---

### 3.3 DSD-03a — `procesarReembolso` (`CO-05`)

Muestra la unificación de la compensación de reembolso sobre SQLAlchemy y `InventarioService.restituirStock()`, manteniendo el bloqueo controlado `FOR UPDATE` sobre `Orden` durante la invocación a `PasarelaPagoPort (MercadoPagoAdapter)` (`ADR-02`) y liberándolo ordenadamente en todas las ramas de salida.

```mermaid
sequenceDiagram
    participant R as OrdenesRouter
    participant PS as PagoService
    participant OR as OrdenRepository
    participant PP as PasarelaPagoPort (MercadoPagoAdapter)
    participant IS as InventarioService
    participant CP as CorreoPort (FastMailAdapter)

    R->>PS: procesarReembolso(ordenId)
    Note over PS,OR: Inicio transaccion ACID
    PS->>OR: obtenerConItemsParaActualizar(ordenId)
    Note right of OR: SELECT Orden FOR UPDATE (retenido durante HTTP a MP — ADR-02)
    OR-->>PS: orden | None

    alt orden.estado == pagado y posee cobro registrado
        PS->>PP: crearReembolsoTotal(orden.idPago)
        alt Reembolso aceptado por Mercado Pago (200 / 201)
            PP-->>PS: ok
            PS->>IS: restituirStock(orden.items)
            Note right of IS: SELECT Productos ORDER BY id FOR UPDATE; stock += cantidadConsolidada
            IS-->>PS: stockRestituido
            PS->>OR: marcarReembolsadaYLimpiarEnvio(orden)
            Note over PS,OR: COMMIT (libera lock FOR UPDATE)
            opt Cliente con email (post-COMMIT no bloqueante)
                PS->>CP: enviarComprobanteAnuladoPDF(orden)
                CP-->>PS: comprobanteEnviado
            end
            PS-->>R: ReembolsoConfirmado (200, comprobanteEnviado)
        else Error de comunicacion o rechazo de Mercado Pago (502 / 503)
            PP-->>PS: PasarelaError
            Note over PS,OR: ROLLBACK (libera lock sin alterar orden ni stock)
            PS-->>R: ErrorPasarela (502 / 503)
        end
    else Ya reembolsada (idempotente), inexistente o estado no reembolsable
        Note over PS,OR: Cierre de transaccion y liberacion de lock FOR UPDATE (sin cambios)
        PS-->>R: RespuestaIdempotente (200) o Error (404 / 409)
    end
```

---

### 3.4 DSD-03b — `eliminarOrden` (`CO-07`)

Muestra cómo la eliminación física reutiliza exactamente el mismo método transaccional `InventarioService.restituirStock()` únicamente cuando la orden se encuentra en estado `pendiente`, evitando tanto fugas de stock como dobles devoluciones en órdenes ya canceladas, y devolviendo `204 No Content` (`status.HTTP_204_NO_CONTENT` en [backend/app/main.py](../../backend/app/main.py)).

```mermaid
sequenceDiagram
    participant R as OrdenesRouter
    participant OS as OrdenService
    participant OR as OrdenRepository
    participant IS as InventarioService

    R->>OS: eliminarOrden(ordenId)
    Note over OS,OR: Inicio transaccion ACID
    OS->>OR: obtenerConItemsParaActualizar(ordenId)
    Note right of OR: SELECT Orden + items FOR UPDATE
    OR-->>OS: orden | None

    alt orden == None
        Note over OS,OR: ROLLBACK (cierre de transaccion)
        OS-->>R: OrdenNoEncontrada (404)
    else orden.estado == pendiente
        OS->>IS: restituirStock(orden.items)
        Note right of IS: Mismo metodo atomico que CO-02/CO-03/CO-05: FOR UPDATE ordenado por Producto.id
        IS-->>OS: stockRestituido
        OS->>OR: eliminarFisicamente(orden)
        Note over OS,OR: COMMIT (destruye Orden e ItemOrden en cascada y libera locks)
        OS-->>R: EliminacionConfirmada (204 No Content)
    else orden.estado == cancelado
        Note over OS: NO invoca restituirStock (evita doble devolucion de inventario)
        OS->>OR: eliminarFisicamente(orden)
        Note over OS,OR: COMMIT (destruye Orden e ItemOrden en cascada y libera locks)
        OS-->>R: EliminacionConfirmada (204 No Content)
    else Estado pagado, enviado, entregado o reembolsado
        Note over OS,OR: ROLLBACK (libera lock preservando orden e inventario)
        OS-->>R: RechazoEstadoNoEliminable (400)
    end
```
