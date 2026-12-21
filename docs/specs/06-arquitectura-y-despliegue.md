# 06 — Documento de Arquitectura del Software (SAD — ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Documento de Arquitectura del Software (SAD) inspirado en las vistas arquitectónicas de **Craig Larman** (*Applying UML and Patterns*) y el modelo 4+1.  
> **Alcance:** Refleja fielmente la arquitectura **actual** del repositorio ([backend/app/main.py](../../backend/app/main.py), [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py), [backend/app/andreani.py](../../backend/app/andreani.py), [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py), [docker-compose.yml](../../docker-compose.yml) y [frontend/package.json](../../frontend/package.json)) junto con sus decisiones arquitectónicas clave (ADRs).

---

## 1. Vista Lógica (Capas y Componentes)

ElectroStore sigue una arquitectura cliente-servidor desacoplada entre un frontend SPA/SSR en **Next.js 16 + React 19** y una API REST en **FastAPI**. En el estado actual del backend, las capas de enrutamiento, esquemas Pydantic, modelos ORM SQLAlchemy, lógica de negocio, plantillas de correo y programación de tareas coexisten en [backend/app/main.py](../../backend/app/main.py) (~4.236 líneas), apoyado por módulos dedicados para configuración, sesión de BD, firma HMAC, cotización logística y emisión de comprobantes PDF (`comprobante_pdf.py`).

```mermaid
flowchart TB
    subgraph PRES["Capa de Presentacion (frontend/src/)"]
        FE_CAT["Tienda, Banners, Filtros Facetados, PDP (ProductGallery, ProductShareMenu, ProductSpecsAccordion) + SSR Open Graph (generateMetadata)"]
        FE_IMG["Resolucion Hibrida de Imagenes (resolveImageUrl: /static local + CDNs https://)"]
        FE_CHK["Checkout, Retorno, Favoritos y Mis Compras (Cart / Favorites / CategoriasContext)"]
        FE_ADM["Panel Admin (Inventario, AdminTechSpecsEditor, AdminBannersTab, Pedidos, Categorias, Metricas, AdminUndoContext)"]
    end

    subgraph API["Capa API y Seguridad (backend/app/main.py + security/)"]
        CORS["CORSMiddleware + StaticFiles (/static)"]
        RL["SlowAPIMiddleware (Rate Limit 5/min en POST /api/ordenes)"]
        AUTH["verificar_admin (X-Admin-Token)"]
        HMAC["validate_webhook_signature + HMAC comprobanteToken (comprobante_pdf.py)"]
        ROUTES["Endpoints REST FastAPI (43 rutas)"]
    end

    subgraph BIZ["Logica de Negocio y Automatizacion (backend/app/main.py + comprobante_pdf.py)"]
        ORD_BIZ["Checkout, Reserva Atomica y Compensacion (crear_orden_con_reserva / _restaurar_stock_items)"]
        PAY_BIZ["Procesamiento Idempotente de Pagos y Reembolsos (confirmar_orden_pagada / reembolsar_orden)"]
        CAT_BIZ["Catalogo, Banners, Multi-imagen (hasta 6), Excel Upsert, Specs JSONB, IVA y Undo CO-08..CO-12"]
        PDF_BIZ["Comprobante PDF A4 Ley 27.743 + ARS + HMAC (comprobante_pdf.py / fpdf2) + Etiquetas Termicas (fpdf2)"]
        SCHED["AsyncIOScheduler (TTL 30 min cada 5 min / Stock diario 08:00) + Script paralelo backend/verificar_stock.py"]
    end

    subgraph INT["Integraciones Externas"]
        MP_SDK["SDK Mercado Pago (Preferencias, Consulta Pago, Reembolsos)"]
        AND_MOD["backend/app/andreani.py (httpx async / Mock o API QA-Prod)"]
        SMTP_MOD["FastMail / smtplib (Alertas HTML + Comprobante PDF adjunto)"]
        GEO_API["API Georef (datos.gob.ar) (consumida directo desde Checkout)"]
    end

    subgraph DATA["Capa de Persistencia (backend/app/db/session.py)"]
        ORM["SQLAlchemy 2.0 ORM (7 modelos) + Pool (10+20) + psycopg2 directo en mis-pedidos"]
        PG[("PostgreSQL 15 (ecommerce_db)")]
        FS[("Almacenamiento Local backend/static/images/")]
    end

    FE_CAT --> FE_IMG
    FE_CAT --> CORS
    FE_IMG --> CORS
    FE_CHK --> CORS
    FE_CHK --> GEO_API
    FE_ADM --> CORS

    CORS --> RL --> ROUTES
    CORS -->|"Lectura /static/images/*"| FS
    ROUTES --> AUTH
    ROUTES --> HMAC

    ROUTES --> ORD_BIZ
    ROUTES --> PAY_BIZ
    ROUTES --> CAT_BIZ
    ROUTES --> PDF_BIZ

    ORD_BIZ --> AND_MOD
    ORD_BIZ --> MP_SDK
    PAY_BIZ --> MP_SDK
    PAY_BIZ --> SMTP_MOD
    SCHED --> ORD_BIZ
    SCHED --> SMTP_MOD

    ORD_BIZ --> ORM
    PAY_BIZ --> ORM
    CAT_BIZ --> ORM
    PDF_BIZ --> ORM
    SCHED --> ORM
    CAT_BIZ --> FS

    ORM --> PG
```

### Mapa de ubicación física actual del backend

| Componente lógico | Ubicación actual en el repositorio | Observación arquitectónica |
| :--- | :--- | :--- |
| Configuración y secretos | [backend/app/core/config.py](../../backend/app/core/config.py) | `pydantic-settings` + caché `@lru_cache`. |
| Motor y sesiones de BD | [backend/app/db/session.py](../../backend/app/db/session.py) | `SessionLocal`, `Base`, pool síncrono (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`). |
| Validación HMAC de webhooks | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py) | Wrapper del validador oficial del SDK de Mercado Pago. |
| Cotizador logístico Andreani | [backend/app/andreani.py](../../backend/app/andreani.py) | Cliente `httpx.AsyncClient` con modo *mock* blindado cuando `ANDREANI_CONTRATO` está vacío o en `TEST`. |
| Comprobantes PDF y tokens HMAC | [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) | Emisión en memoria con **`fpdf2`** (`FPDF`) de comprobantes internos A4 no fiscales (`RN-18`) en formato ARS (`$ 1.234,56`) con desglose de Transparencia Fiscal (Ley 27.743: `Subtotal sin Impuestos Nacionales` e `IVA contenido estimado`), sello `ANULADO - REEMBOLSADO` y firma/validación HMAC-SHA256 (`comprobanteToken`). |
| Monolito principal (rutas, ORM, negocio, SMTP, etiquetas, scheduler) | [backend/app/main.py](../../backend/app/main.py) | Concentra los 7 modelos SQLAlchemy (`Categoria`, `Producto`, `ProductoImagen`, `Usuario`, `Orden`, `ItemOrden`, `Banner`), 43 endpoints, lógica de reservas/pagos/reembolsos, Undo `CO-08..CO-12`, importación Excel multi-imagen (`CO-15`), `FastMail` y `AsyncIOScheduler`. |
| Monitoreo de stock standalone | [backend/verificar_stock.py](../../backend/verificar_stock.py) | Script ejecutable por cron externo con `smtplib` y umbral `< 5`. |
| SSR Open Graph de PDP | [frontend/src/app/productos/[id]/page.tsx](../../frontend/src/app/productos/[id]/page.tsx) | Server Component Next.js con `generateMetadata`: consulta `GET /api/productos/{id}` (`cache: 'no-store'`) y emite `og:title`, `og:description`, `og:image` (imagen principal índice `0` resuelta a URL absoluta) y `twitter:card=summary_large_image` para vistas previas enriquecidas en WhatsApp y Telegram. |
| Carga híbrida de imágenes | [frontend/src/lib/config.ts](../../frontend/src/lib/config.ts) | Helper central `resolveImageUrl`: preserva intactas URLs externas `http://`, `https://`, `data:` y `blob:` (complementado con `referrerPolicy="no-referrer"` en `<img>` para CDNs de terceros) y antepone `NEXT_PUBLIC_API_URL` únicamente a rutas relativas locales (`/static/images/*`). |
| Módulos UI de PDP y portada | [frontend/src/components/pdp/](../../frontend/src/components/pdp/), [frontend/src/components/HeroBannerCarousel.tsx](../../frontend/src/components/HeroBannerCarousel.tsx) | Componentes cohesionados: `ProductGallery`, `ProductShareMenu`, `ProductSpecsAccordion`, `ProductTechSpecs`, `ProductPurchasePanel`, `ProductShippingEstimator`, `RelatedProducts`, `HeroBannerCarousel`, `AdminBannersTab` y `AdminTechSpecsEditor`. |

### Invariantes físicas de persistencia (PostgreSQL y SQLAlchemy)

| Recurso / Constraint | Definición física actual | Propósito en el sistema |
| :--- | :--- | :--- |
| **`uq_ordenes_idempotency_key`** | Índice único parcial sobre `ordenes(idempotency_key) WHERE idempotency_key IS NOT NULL` + `unique=True` en ORM. | Garantiza a nivel de BD que ninguna clave de idempotencia pueda generar órdenes duplicadas bajo concurrencia (`RN-09`). |
| **`categorias.nombre`** | `UNIQUE` + índice (`unique=True, index=True`). | Impide nombres de categoría duplicados (`RN-13`). |
| **`usuarios.email`** | `UNIQUE` + índice (`unique=True, index=True`). | Identifica de forma unívoca a cada `Cliente` reutilizado en el checkout. |
| **Cascadas (`ON DELETE CASCADE`)** | `producto_imagenes.producto_id -> productos.id` (`cascade="all, delete-orphan"`, ordenado por `orden`) y `items_orden.orden_id -> ordenes.id` (`cascade="all, delete-orphan"`). | Mantiene integridad de composiciones al eliminar imágenes o al ejecutar `eliminarOrden` (`CO-07`). |
| **FKs sin cascada (protección histórica)** | `productos.categoria_id -> categorias.id` (nullable, indexado), `ordenes.usuario_id -> usuarios.id` (nullable) e `items_orden.producto_id -> productos.id` (indexado). | Impide borrar físicamente productos referenciados por ventas pasadas y respalda el borrado lógico (`RN-03`, `RN-13`). |
| **Columnas enriquecidas en `productos` y tabla `banners`** | `productos`: `marca VARCHAR(80)`, `envio_gratis BOOLEAN DEFAULT FALSE`, `cuotas_sin_interes INT DEFAULT 0`, `alicuota_iva NUMERIC(5,2) DEFAULT 21.0`, `especificaciones_tecnicas JSONB DEFAULT '[]'::jsonb`; tabla `banners` (`orden` correlativo único). | Migraciones idempotentes (`ADD COLUMN IF NOT EXISTS` / `CREATE TABLE IF NOT EXISTS`) al iniciar la aplicación sin pérdida de datos. |
| **Pool de conexiones (`session.py`)** | `pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`, `pool_recycle=1800`, `autocommit=False`, `autoflush=False`, `expire_on_commit=False`. | Reutilización segura de conexiones en [backend/app/db/session.py](../../backend/app/db/session.py) con reciclaje cada 30 min y detección automática de conexiones caídas. |

---

## 2. Vista de Procesos y Concurrencia

El backend opera sobre un único proceso **Uvicorn** con bucle de eventos `asyncio`, combinando controladores síncronos (ejecutados en el *threadpool* de Starlette para I/O bloqueante de BD) y asíncronos (`async def`), tareas post-respuesta (`BackgroundTasks`), tareas periódicas (`AsyncIOScheduler`) y serialización transaccional delegada a **PostgreSQL**.

```mermaid
flowchart LR
    subgraph UV["Proceso Uvicorn (Event Loop asyncio)"]
        REQ_SYNC["Rutas sincronas (Threadpool de Starlette)"]
        REQ_ASYNC["Rutas asincronas (POST /api/ordenes, Webhook, Cotizar)"]
        BG["FastAPI BackgroundTasks (SMTP post-COMMIT sin bloquear HTTP)"]
        APS["AsyncIOScheduler (max_instances=1, coalesce=True)"]
        THR["asyncio.to_thread() (_liberar_ordenes_pendientes_expiradas)"]
        JOB_STK["revision_diaria_stock (Diario 08:00)"]
    end

    subgraph PG_LOCK["PostgreSQL 15 (Control ACID y Concurrencia)"]
        TX_ORD["Transacciones con SELECT ... FOR UPDATE en orden ascendente de Producto.id"]
        UQ_IDEM["Indice unico parcial uq_ordenes_idempotency_key"]
    end

    EXT_NET["Servicios Externos (Mercado Pago / Andreani / SMTP)"]

    REQ_ASYNC -->|"I/O de red fuera de TX de stock (checkout / webhook)"| EXT_NET
    REQ_ASYNC --> TX_ORD
    REQ_SYNC --> TX_ORD
    REQ_SYNC -->|"Excepcion controlada: procesarReembolso retiene FOR UPDATE en Orden"| EXT_NET
    REQ_ASYNC -->|"Encola tras COMMIT"| BG
    BG --> EXT_NET
    APS -->|"Cada 5 min"| THR --> TX_ORD
    APS -->|"08:00"| JOB_STK
    JOB_STK -->|"1. Consulta productos activos stock < 5"| PG_LOCK
    JOB_STK -->|"2. Si hay criticos: envia reporte SMTP"| EXT_NET
    TX_ORD --- UQ_IDEM
```

### Mecanismos clave de concurrencia

1. **Serialización de inventario sin interbloqueos (*deadlocks*):**
   - Toda reserva (`crear_orden_con_reserva`), compensación (`cancelar_orden_y_restaurar_stock`) y eliminación de orden pendiente (`eliminar_orden` mediante `_restaurar_stock_items`) adquiere bloqueos exclusivos `SELECT ... FOR UPDATE` sobre `Producto` **ordenados ascendentemente por `Producto.id`**. Al imponer un orden global estricto de adquisición de locks, se elimina la condición de espera circular entre transacciones concurrentes.
2. **Aislamiento entre transacciones y red (`POST /api/ordenes`) vs. excepción controlada (`procesarReembolso`):**
   - En `POST /api/ordenes`, la cotización en Andreani ocurre **antes** de abrir la transacción de reserva, y la creación de la preferencia en Mercado Pago ocurre **después** del `COMMIT` de la reserva. Así, el bloqueo de filas sobre `Producto` dura solo milisegundos y nunca queda retenido durante latencias externas.
   - Como **excepción controlada**, `POST /api/ordenes/{orden_id}/reembolso` (`CO-05`) mantiene `SELECT ... FOR UPDATE` sobre la fila de `Orden` durante la llamada HTTP síncrona a Mercado Pago (`mp_sdk.refund().create`), trade-off aceptado por baja concurrencia administrativa para impedir dobles reembolsos (`ADR-02`).
3. **Serialización de transiciones de `Orden`:**
   - Webhook (`CO-02`), expiración TTL (`CO-03`), cambios administrativos (`CO-04`), reembolso (`CO-05`) y eliminación física (`CO-07`) bloquean primero la fila de `Orden` con `FOR UPDATE` y revalidan su estado dentro de la transacción. Esto evita condiciones de carrera (por ejemplo, que un pago aprobado llegue en el mismo instante que el cron TTL o una eliminación).
4. **No bloqueo del *event loop* y orden del monitoreo diario:**
   - Las notificaciones SMTP tras aprobar un pago se ejecutan en `BackgroundTasks` una vez confirmado el `COMMIT`, garantizando respuestas rápidas al webhook de Mercado Pago (< 22 s).
   - El barrido periódico `liberar_ordenes_pendientes_expiradas` se delega a un hilo auxiliar con `asyncio.to_thread`, evitando bloquear el *event loop* de Uvicorn durante consultas SQL síncronas, con `max_instances=1` y `coalesce=True` para impedir solapamientos.
   - `revision_diaria_stock` (08:00) consulta primero PostgreSQL (`Producto.activo == True` y `Producto.stock < 5`) y solo invoca al servidor SMTP si existe al menos un producto crítico.

---

## 3. Vista de Despliegue

```mermaid
flowchart LR
    subgraph CLIENT["Dispositivos de Usuarios"]
        BRW_CLI["Navegador Cliente (Tienda, PDP/OG, Favoritos, Checkout, Mis Compras)"]
        BRW_ADM["Navegador Administrador (Panel /admin + X-Admin-Token)"]
    end

    subgraph EDGE["Borde / Terminacion TLS"]
        PROXY["Reverse Proxy o Tunel HTTPS (Nginx, Caddy, Cloudflare Tunnel — PUBLIC_API_URL)"]
    end

    subgraph APP_HOST["Host de Aplicacion (Single-Worker v1)"]
        NEXT["Servidor Frontend Next.js 16 (Puerto 3000 · SSR Open Graph)"]
        FAST["Servidor Backend FastAPI / Uvicorn (Puerto 8000 · PDF/HMAC + AsyncIOScheduler)"]
        VOL_IMG[("Volumen Local backend/static/images/")]
        CRON_EXT["Cron Externo (opcional) backend/verificar_stock.py"]
    end

    subgraph DOCKER["Contenedor Docker (docker-compose.yml)"]
        PG_CONT[("ecommerce_db PostgreSQL 15 Alpine Puerto host 5433 -> 5432 Volumen postgres_data")]
    end

    subgraph CLOUD["Servicios Externos (HTTPS / TLS)"]
        MP_CLOUD["Mercado Pago (Checkout Pro API + Webhooks)"]
        AND_CLOUD["Andreani API (QA / Produccion)"]
        GEO_CLOUD["API Georef (apis.datos.gob.ar)"]
        SMTP_CLOUD["Servidor SMTP (TLS 587 / SSL)"]
        CDN_EXT["CDNs Externos de Imagenes (URLs https:// via resolveImageUrl)"]
        SOC_BOT["Bots Open Graph (WhatsApp / Telegram leyendo generateMetadata SSR)"]
    end

    BRW_CLI -->|"HTTPS"| PROXY
    BRW_CLI -->|"HTTPS (referrerPolicy=no-referrer)"| CDN_EXT
    SOC_BOT -->|"GET /productos/{id} (Open Graph)"| PROXY
    BRW_ADM -->|"HTTPS"| PROXY
    BRW_CLI -->|"HTTPS"| GEO_CLOUD
    BRW_CLI -->|"Redireccion Checkout Pro"| MP_CLOUD

    PROXY -->|"HTTP interno :3000"| NEXT
    PROXY -->|"HTTP interno :8000 (/api, /webhook, /static)"| FAST
    NEXT -->|"SSR / Fetch API (generateMetadata + PDP)"| FAST
    FAST --> VOL_IMG
    FAST -->|"TCP 5433 (SQLAlchemy / psycopg2)"| PG_CONT
    CRON_EXT -->|"TCP 5433"| PG_CONT

    FAST -->|"HTTPS"| MP_CLOUD
    MP_CLOUD -->|"Webhook HTTPS + HMAC (PUBLIC_API_URL)"| PROXY
    FAST -->|"HTTPS"| AND_CLOUD
    FAST -->|"STARTTLS / SSL"| SMTP_CLOUD
    CRON_EXT -->|"STARTTLS / SSL"| SMTP_CLOUD
```

> **Requisito crítico de borde y terminación TLS:** Dado que Uvicorn sirve HTTP en el puerto local `8000`, en producción (o pruebas reales con Mercado Pago) es obligatorio anteponer un **Reverse Proxy con terminación TLS** (Nginx, Caddy o un túnel HTTPS como Cloudflare Tunnel/ngrok) que exponga `PUBLIC_API_URL` bajo un dominio HTTPS público (nunca `localhost`), requisito validado explícitamente por el backend antes de crear preferencias y exigido por Mercado Pago para `back_urls` y entrega de webhooks firmados (ver [Guía Checkout Pro](../mercadopago-checkout-pro.md)).

---

## 4. Memorandos Técnicos — Decisiones Arquitectónicas (ADRs)

| ID | Decisión | Contexto | Alternativa descartada | Trade-offs y consecuencias |
| :--- | :--- | :--- | :--- | :--- |
| **ADR-01** | **Reserva atómica de stock al crear la orden + TTL de 30 min** (`RN-04`, `RN-05`) | Evitar sobreventas cuando varios clientes intentan comprar las últimas unidades simultáneamente durante el pago en Checkout Pro. | Descontar stock recién al recibir el webhook `approved`. | **Ventaja:** elimina sobreventas y cobros sin stock. **Costo:** requiere compensación automática (cron cada 5 min), expiración sincronizada en Mercado Pago y restitución en cancelaciones, reembolsos y eliminaciones (`CO-02`, `CO-03`, `CO-05`, `CO-07`). |
| **ADR-02** | **Bloqueo pesimista `FOR UPDATE` ordenado por ID; sin I/O de red en `crearOrden`, con retención controlada en `procesarReembolso`** | Prevenir *deadlocks* y doble compensación en operaciones concurrentes sobre `Producto` y `Orden`. | Bloqueo optimista con columna de versión y reintentos en aplicación, o mantener el lock de `Producto` durante toda la llamada a Mercado Pago en checkout. | **Ventaja:** simplicidad y consistencia fuerte garantizada por PostgreSQL. En `crearOrden`, liberar el lock antes de llamar a Mercado Pago maximiza el *throughput* del inventario; en `procesarReembolso`, retener `FOR UPDATE` solo sobre `Orden` durante el HTTP a Mercado Pago es un trade-off aceptado por baja concurrencia administrativa para imposibilitar dobles reembolsos. |
| **ADR-03** | **Confirmación de pagos exclusivamente vía Webhook firmado (HMAC) + verificación directa en Mercado Pago** (`RN-07`, `RN-08`) | El cliente podría manipular parámetros de retorno del navegador o un tercero podría forjar llamadas HTTP al endpoint de webhook. | Confiar en el query string de `/api/mp/retorno/success` o aceptar el cuerpo del webhook sin consultar a Mercado Pago. | **Ventaja:** fuente única de verdad inmune a falsificaciones y desincronizaciones de navegador; reembolso automático si llega un pago aprobado no aplicable. **Costo:** exige URL pública HTTPS (`PUBLIC_API_URL`), manejo de idempotencia ante reintentos y respuesta rápida (< 22 s). |
| **ADR-04** | **Idempotencia por `Idempotency-Key` único en BD + Rate Limiting con `slowapi` (5/min)** (`RN-09`) | Reintentos de red del cliente o doble envío en checkout podrían crear órdenes duplicadas y agotar el stock artificialmente. | Generación de órdenes sin clave de idempotencia o solo bloqueo en frontend. | **Ventaja:** protege tanto contra fallos de red como contra abuso de reservas (ataques de agotamiento de inventario). **Costo:** el frontend debe generar y propagar `Idempotency-Key` por intento de compra y manejar la respuesta `429`. |
| **ADR-05** | **Borrado lógico (`activo = False`) separado del ocultamiento por `stock == 0`** (`RN-01`, `RN-03`) | Eliminar físicamente un producto rompería la integridad referencial e histórica de `ItemOrden`, facturas PDF y métricas; desactivar automáticamente un producto al agotarse dificultaría su reposición operativa. | Borrado físico (`DELETE`) de productos o cambiar `activo = False` automáticamente al llegar `stock == 0`. | **Ventaja:** trazabilidad contable intacta y reaparición automática en tienda en cuanto el administrador repone stock, manteniendo los agotados visibles en el panel de gestión. **Costo:** las consultas públicas del catálogo deben filtrar consistentemente `activo == True` y `stock > 0`. |
| **ADR-06** | **Operación single-worker para v1 (un único proceso Uvicorn)** | En la primera versión productiva de ElectroStore se priorizó simplicidad operativa sin infraestructura auxiliar (sin Redis ni Object Storage): `AsyncIOScheduler` corre embebido en el proceso web, `slowapi` almacena contadores de rate limit en memoria RAM local y las imágenes de productos se escriben en el disco local (`backend/static/images/`). | Despliegue horizontal multi-worker/multi-nodo desde v1 con Redis, Object Storage y worker dedicado para tareas programadas. | **Ventaja:** despliegue mínimo, cero servicios externos de estado adicionales y `max_instances=1` efectivo dentro del proceso. **Restricciones obligatorias para escalar a múltiples workers:** (1) migrar el almacenamiento de `slowapi` a **Redis** para cuota global por IP; (2) extraer `AsyncIOScheduler` fuera del proceso web hacia un **cron/worker único** (evitando ejecuciones duplicadas del barrido TTL y alertas de stock); (3) mover `backend/static/images/` a **Object Storage** (S3/R2/GCS) o almacenamiento compartido; y (4) ajustar `pool_size`/`max_overflow` de SQLAlchemy acorde a `max_connections` de PostgreSQL. |
