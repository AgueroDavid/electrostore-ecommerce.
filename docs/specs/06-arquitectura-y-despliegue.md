# 06 — Documento de Arquitectura del Software (SAD — ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Documento de Arquitectura del Software (SAD) inspirado en las vistas arquitectónicas de **Craig Larman** (*Applying UML and Patterns*) y el modelo 4+1.  
> **Alcance:** Refleja fielmente la arquitectura **actual** del repositorio ([backend/app/main.py](../../backend/app/main.py), [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py), [backend/app/andreani.py](../../backend/app/andreani.py), [backend/app/security/admin_auth.py](../../backend/app/security/admin_auth.py), [backend/app/security/file_validation.py](../../backend/app/security/file_validation.py), [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py), [backend/Dockerfile](../../backend/Dockerfile), [frontend/Dockerfile](../../frontend/Dockerfile), [frontend/next.config.ts](../../frontend/next.config.ts), [docker-compose.yml](../../docker-compose.yml) y [frontend/package.json](../../frontend/package.json)) junto con sus decisiones arquitectónicas clave (ADRs).

---

## 1. Vista Lógica (Capas y Componentes)

ElectroStore sigue una arquitectura cliente-servidor desacoplada entre un frontend SPA/SSR en **Next.js 16.5.3 + React 19** (`output: "standalone"`, `0 vulnerabilities`) y una API REST en **FastAPI**. En el estado actual del backend, las capas de enrutamiento, esquemas Pydantic, modelos ORM SQLAlchemy, lógica de negocio, plantillas de correo escapadas y programación de tareas coexisten en [backend/app/main.py](../../backend/app/main.py), apoyado por módulos dedicados para configuración con validación *fail-fast* (`core/config.py`), sesión de BD (`db/session.py`), autenticación admin por cookie `HttpOnly` + defensa CSRF (`security/admin_auth.py`), validación segura de archivos, symlinks y rutas (`security/file_validation.py`), firma HMAC de webhooks (`security/webhook_signature.py`), cotización logística (`andreani.py`) y emisión de comprobantes PDF (`comprobante_pdf.py`).

```mermaid
flowchart TB
    subgraph PRES["Capa de Presentacion (frontend/src/ + next.config.ts)"]
        FE_CAT["Tienda, Banners (sanitizacion // + ctrl chars), Filtros Facetados, PDP + SSR Open Graph + CSP/HSTS/XFO"]
        FE_IMG["Resolucion Hibrida de Imagenes (resolveImageUrl: /static/images + CDNs https://)"]
        FE_CHK["Checkout (init_point TLDs MP sin user/port), Retorno, Favoritos y Mis Compras (consulta orden_id + email)"]
        FE_ADM["Panel Admin (Login/Logout Cookie HttpOnly + Origin CSRF, Inventario, TechSpecs, BannersTab, Pedidos, Metricas, Undo)"]
    end

    subgraph API["Capa API y Seguridad (backend/app/main.py + security/)"]
        CORS["CORSMiddleware estricto + TrustedHostMiddleware + Security Headers + Proxy Headers (FORWARDED_ALLOW_IPS)"]
        RL["SlowAPIMiddleware (default 200/min + limites por endpoint: ordenes 5/min, login 10/min, consultar 10/min, cotizar 20/min, productos 60/min)"]
        AUTH["verificar_admin (admin_auth.py: Cookie HttpOnly HMAC 12h + CSRF Origin/Referer 403 + X-Admin-Token compare_digest)"]
        HMAC["webhook_signature.py (firma temprana + 300s) + file_validation.py (anti-traversal, symlinks, Pillow, anti zip-bomb 25 MB) + comprobanteToken"]
        ROUTES["Endpoints REST FastAPI (47 rutas + fail-fast prod + handler 500 + logs sin PII + /docs oculto en prod)"]
    end

    subgraph BIZ["Logica de Negocio y Automatizacion (backend/app/main.py + comprobante_pdf.py)"]
        ORD_BIZ["Checkout, OrdenCreate sin producto_id duplicado, Idempotency-Key >= 16 (409 mismatch), Reserva Atomica y Compensacion"]
        PAY_BIZ["Procesamiento Idempotente de Pagos y Reembolsos (confirmar_orden_pagada / reembolsar_orden)"]
        CAT_BIZ["Catalogo, Banners, Imagenes Transaccionales (post-commit), Excel openpyxl read_only (5 MB / 5000 filas), Specs JSONB (32 KB), IVA y Undo"]
        PDF_BIZ["Comprobante PDF A4 Ley 27.743 + ARS + HMAC (comprobante_pdf.py / fpdf2) + Etiquetas Termicas (fpdf2)"]
        SCHED["AsyncIOScheduler (TTL 30 min cada 5 min / Stock diario 08:00) + Script paralelo backend/verificar_stock.py"]
    end

    subgraph INT["Integraciones Externas"]
        MP_SDK["SDK Mercado Pago (Preferencias, Consulta Pago, Reembolsos)"]
        AND_MOD["backend/app/andreani.py (httpx async timeout 10s + andreani_base_url)"]
        SMTP_MOD["FastMail / smtplib (Alertas HTML con html.escape + Comprobante PDF adjunto)"]
        GEO_API["API Georef (datos.gob.ar) (consumida directo desde Checkout)"]
    end

    subgraph DATA["Capa de Persistencia (backend/app/db/session.py)"]
        ORM["SQLAlchemy 2.0 ORM (7 modelos) + Pool (10+20) + psycopg2-binary"]
        PG[("PostgreSQL 15 (ecommerce_db · 127.0.0.1:5433 · no-new-privileges)")]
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

### Mapa de ubicación física actual del backend y seguridad

| Componente lógico | Ubicación actual en el repositorio | Observación arquitectónica |
| :--- | :--- | :--- |
| Configuración, secretos y *fail-fast* | [backend/app/core/config.py](../../backend/app/core/config.py) | `pydantic-settings` + caché `@lru_cache`, `MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS=300`, `FORWARDED_ALLOW_IPS=127.0.0.1`, `COMPROBANTE_TOKEN_SECRET`, `cors_origin_list`, `allowed_host_list` y `validar_secretos_produccion()` (falla al arrancar en `production` si `ADMIN_TOKEN` o `COMPROBANTE_TOKEN_SECRET` tienen `< 32` caracteres). |
| Motor y sesiones de BD | [backend/app/db/session.py](../../backend/app/db/session.py) | `SessionLocal`, `Base`, pool síncrono (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`) usando driver único `psycopg2-binary`. |
| Autenticación admin `HttpOnly` y CSRF | [backend/app/security/admin_auth.py](../../backend/app/security/admin_auth.py) | Emisión y validación HMAC-SHA256 en tiempo constante (`hmac.compare_digest`) de cookie `HttpOnly` (TTL 12 h ligada a `ADMIN_TOKEN`), flags `Secure`/`SameSite` y `validar_origen_csrf()` validando `Origin`/`Referer` en peticiones mutables con cookie (`403` si falla). |
| Validación de archivos, *symlinks* y anti *zip-bomb* | [backend/app/security/file_validation.py](../../backend/app/security/file_validation.py) | Lectura por chunks (64 KB) con tope `max_upload_mb` (5 MB), magic bytes + `Pillow` thread-safe (`Image.MAX_IMAGE_PIXELS` fijado al importar), anti *zip-bomb* real por streaming en `.xlsx` (tope 25 MB descomprimidos y 200 entradas ZIP sin confiar en `info.file_size`), y rutas `/static/images/` validadas con `Path.resolve().is_relative_to(...)`, rechazo de `is_symlink()` y caracteres de control. |
| Validación HMAC de webhooks | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py) | Wrapper del validador oficial del SDK de Mercado Pago invocado **antes** de parsear el JSON entrante, con tolerancia temporal de 300 s. |
| Cotizador logístico Andreani | [backend/app/andreani.py](../../backend/app/andreani.py) | Cliente `httpx.AsyncClient(timeout=10.0)` usando `settings.andreani_base_url`, con modo *mock* blindado cuando `ANDREANI_CONTRATO` está vacío o en `TEST`. |
| Comprobantes PDF y tokens HMAC | [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) | Emisión en memoria con **`fpdf2`** (`FPDF`) de comprobantes internos A4 no fiscales (`RN-18`) en formato ARS (`$ 1.234,56`) con desglose de Transparencia Fiscal (Ley 27.743), sello `ANULADO - REEMBOLSADO` y firma/validación HMAC-SHA256 (`COMPROBANTE_TOKEN_SECRET`). |
| Monolito principal (rutas, ORM, negocio, SMTP, seguridad HTTP, scheduler) | [backend/app/main.py](../../backend/app/main.py) | Concentra los 7 modelos SQLAlchemy, 47 endpoints, `TrustedHostMiddleware`, middleware de cabeceras de seguridad, handler global 500, logs sanitizados sin PII, `/docs` oculto en producción, `html.escape` en correos, `OrdenCreate` sin `producto_id` duplicado, `Idempotency-Key` `>= 16` (`409` ante payload distinto), imágenes transaccionales (borrado post-`commit` y cleanup en rollback), Excel streaming con `openpyxl` `read_only=True`, topes JSONB (32 KB / 20 grupos / 30 ítems) y rechazo de caracteres de control en URLs. |
| Cabeceras HTTP, HSTS, CSP y build *standalone* | [frontend/next.config.ts](../../frontend/next.config.ts) | Next.js `16.5.3` con `output: "standalone"` y `async headers()`: `Content-Security-Policy` (+ `upgrade-insecure-requests` en prod), `Strict-Transport-Security` (`max-age=31536000; includeSubDomains` en prod), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy` y `Permissions-Policy`. |
| Empaquetado y contenedores `non-root` de solo lectura | [backend/Dockerfile](../../backend/Dockerfile), [frontend/Dockerfile](../../frontend/Dockerfile), [backend/requirements.txt](../../backend/requirements.txt), [backend/requirements-dev.txt](../../backend/requirements-dev.txt) | Multi-stage `non-root` (`appuser` / `nextjs`) con código en solo lectura (`root:appgroup` / `root:nodejs`), escritura acotada a `/app/static/images` y `.next/cache`, Uvicorn con `--proxy-headers --forwarded-allow-ips`, sin `devDependencies` en la imagen final de frontend y separación runtime/dev en `requirements*.txt`. |
| Monitoreo de stock standalone | [backend/verificar_stock.py](../../backend/verificar_stock.py) | Script ejecutable por cron externo con `smtplib` y umbral `< 5`. |
| SSR Open Graph de PDP | [frontend/src/app/productos/[id]/page.tsx](../../frontend/src/app/productos/[id]/page.tsx) | Server Component Next.js con `generateMetadata`: consulta `GET /api/productos/{id}` (`cache: 'no-store'`) y emite `og:title`, `og:description`, `og:image` y `twitter:card=summary_large_image`. |
| Carga híbrida de imágenes | [frontend/src/lib/config.ts](../../frontend/src/lib/config.ts) | Helper central `resolveImageUrl` con `referrerPolicy="no-referrer"` para CDNs `https://` y rutas locales `/static/images/*`. |
| Módulos UI de PDP, portada y seguridad cliente | [frontend/src/components/pdp/](../../frontend/src/components/pdp/), [frontend/src/components/HeroBannerCarousel.tsx](../../frontend/src/components/HeroBannerCarousel.tsx), [frontend/src/app/checkout/page.tsx](../../frontend/src/app/checkout/page.tsx), [frontend/src/app/mis-compras/page.tsx](../../frontend/src/app/mis-compras/page.tsx) | Sanitización de enlaces de banners (bloqueo de `//`, `/\`, caracteres de control `[\x00-\x1f\x7f]` y `javascript:`), validación estricta de `init_point` (`https://`, sin `user@host` ni puertos no estándar, TLDs oficiales de Mercado Pago) y consulta puntual de órdenes por `orden_id` + `email`. |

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
        BRW_CLI["Navegador Cliente (Tienda, PDP/OG, Favoritos, Checkout, Mis Compras orden_id+email)"]
        BRW_ADM["Navegador Administrador (Panel /admin + Cookie HttpOnly HMAC + Origin CSRF)"]
    end

    subgraph EDGE["Borde / Terminacion TLS"]
        PROXY["Reverse Proxy o Tunel HTTPS (Nginx, Caddy, Cloudflare Tunnel — PUBLIC_API_URL / FORWARDED_ALLOW_IPS)"]
    end

    subgraph APP_HOST["Contenedores / Host de Aplicacion (Single-Worker v1 · non-root · codigo RO)"]
        NEXT["Frontend Next.js 16.5.3 standalone — USER nextjs (:3000 · SSR OG + CSP/HSTS · sin devDeps)"]
        FAST["Backend FastAPI / Uvicorn --proxy-headers — USER appuser (:8000 · fail-fast prod · TrustedHost · PDF/HMAC · Scheduler)"]
        VOL_IMG[("Volumen Local backend/static/images/ (unico dir escribible)")]
        CRON_EXT["Cron Externo (opcional) backend/verificar_stock.py"]
    end

    subgraph DOCKER["Contenedor Docker (docker-compose.yml · no-new-privileges)"]
        PG_CONT[("ecommerce_db PostgreSQL 15 Alpine 127.0.0.1:5433 -> 5432 (.env) Volumen postgres_data")]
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

### Controles de seguridad y endurecimiento en despliegue

- **Sesión administrativa `HttpOnly` y defensa CSRF ([backend/app/security/admin_auth.py](../../backend/app/security/admin_auth.py)):** el panel `/admin` autentica vía `POST /api/admin/login` / `POST /api/admin/logout` / `GET /api/admin/me` emitiendo una cookie `HttpOnly` firmada con HMAC-SHA256 (TTL de 12 h, `SameSite=Lax` y `Secure` automático en HTTPS/producción) ligada a `ADMIN_TOKEN`; ningún secreto se compila en `NEXT_PUBLIC_*` ni se acepta por query string (`?x_admin_token=` eliminado). Toda petición mutable (`POST`/`PUT`/`PATCH`/`DELETE`) autenticada por cookie valida estrictamente `Origin`/`Referer` contra los orígenes permitidos (`403` si falla); el header `X-Admin-Token` se conserva solo para clientes API/tests mediante `hmac.compare_digest`.
- **Validación *fail-fast* de secretos y logs sin PII:** en arranque con `ENVIRONMENT=production`, `validar_secretos_produccion()` aborta el inicio si `ADMIN_TOKEN` o `COMPROBANTE_TOKEN_SECRET` faltan o tienen `< 32` caracteres. Los logs de errores SMTP y Mercado Pago registran únicamente identificadores y códigos de error (sin email, DNI ni dirección).
- **Validación de archivos, anti *zip-bomb* real e imágenes transaccionales ([backend/app/security/file_validation.py](../../backend/app/security/file_validation.py)):** subidas de imágenes y `.xlsx` leídas por chunks con tope `max_upload_mb` (5 MB), magic bytes + `Pillow` thread-safe (`Image.MAX_IMAGE_PIXELS` fijado al importar), anti *zip-bomb* midiendo bytes descomprimidos reales por chunks (tope 25 MB y 200 entradas ZIP) junto con `openpyxl` en modo `read_only=True` (tope 5000 filas), rechazo de *symlinks* (`is_symlink()`) y caracteres de control (`[\x00-\x1f\x7f]`) en rutas/URLs, y borrado de imágenes previas de productos únicamente post-`commit` con limpieza automática ante rollback.
- **Perímetro HTTP (`--proxy-headers`, `TrustedHostMiddleware`, CORS y cabeceras):** Uvicorn corre con `--proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"` (nunca `*`), FastAPI aplica `TrustedHostMiddleware`, CORS explícito, cabeceras `X-Content-Type-Options: nosniff` / `X-Frame-Options: DENY` / `Referrer-Policy`, handler global `500` y oculta `/docs` en producción. En frontend, Next.js `16.5.3` (`0 vulnerabilities`, `output: "standalone"`) inyecta `Content-Security-Policy` (+ `upgrade-insecure-requests` en prod), `Strict-Transport-Security` (`max-age=31536000; includeSubDomains` en prod), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy` y `Permissions-Policy`.
- **Contenedores `non-root` con código de solo lectura y aislamiento de PostgreSQL:** [backend/Dockerfile](../../backend/Dockerfile) (`USER appuser`, `/app/app` en solo lectura `root:appgroup`, escritura limitada a `/app/static/images`) y [frontend/Dockerfile](../../frontend/Dockerfile) (`USER nextjs`, bundle `standalone` sin `devDependencies`, código en solo lectura `root:nodejs`, escritura solo en `.next/cache`), con dependencias separadas en [backend/requirements.txt](../../backend/requirements.txt) (runtime, driver único `psycopg2-binary`) y [backend/requirements-dev.txt](../../backend/requirements-dev.txt). En [docker-compose.yml](../../docker-compose.yml), PostgreSQL queda restringido a `127.0.0.1:5433:5432` con `security_opt: ["no-new-privileges:true"]` y credenciales obligatorias vía `.env` (ver [.env.example](../../.env.example)).

---

## 4. Memorandos Técnicos — Decisiones Arquitectónicas (ADRs)

| ID | Decisión | Contexto | Alternativa descartada | Trade-offs y consecuencias |
| :--- | :--- | :--- | :--- | :--- |
| **ADR-01** | **Reserva atómica de stock al crear la orden + TTL de 30 min** (`RN-04`, `RN-05`) | Evitar sobreventas cuando varios clientes intentan comprar las últimas unidades simultáneamente durante el pago en Checkout Pro. | Descontar stock recién al recibir el webhook `approved`. | **Ventaja:** elimina sobreventas y cobros sin stock. **Costo:** requiere compensación automática (cron cada 5 min), expiración sincronizada en Mercado Pago y restitución en cancelaciones, reembolsos y eliminaciones (`CO-02`, `CO-03`, `CO-05`, `CO-07`). |
| **ADR-02** | **Bloqueo pesimista `FOR UPDATE` ordenado por ID; sin I/O de red en `crearOrden`, con retención controlada en `procesarReembolso`** | Prevenir *deadlocks* y doble compensación en operaciones concurrentes sobre `Producto` y `Orden`. | Bloqueo optimista con columna de versión y reintentos en aplicación, o mantener el lock de `Producto` durante toda la llamada a Mercado Pago en checkout. | **Ventaja:** simplicidad y consistencia fuerte garantizada por PostgreSQL. En `crearOrden`, liberar el lock antes de llamar a Mercado Pago maximiza el *throughput* del inventario; en `procesarReembolso`, retener `FOR UPDATE` solo sobre `Orden` durante el HTTP a Mercado Pago es un trade-off aceptado por baja concurrencia administrativa para imposibilitar dobles reembolsos. |
| **ADR-03** | **Confirmación de pagos exclusivamente vía Webhook firmado (HMAC temprano + 300 s) + verificación directa en Mercado Pago** (`RN-07`, `RN-08`) | El cliente podría manipular parámetros de retorno del navegador o un tercero podría forjar o reenviar notificaciones antiguas al endpoint de webhook. | Confiar en el query string de `/api/mp/retorno/success` o aceptar el cuerpo del webhook sin consultar a Mercado Pago. | **Ventaja:** fuente única de verdad inmune a falsificaciones, ataques de replay (ventana `MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS=300`) y desincronizaciones de navegador; validación criptográfica antes de parsear el JSON y reembolso automático ante pagos no aplicables. **Costo:** exige URL pública HTTPS (`PUBLIC_API_URL`), manejo de idempotencia ante reintentos y respuesta rápida (< 22 s). |
| **ADR-04** | **Idempotencia estricta (`Idempotency-Key >= 16` + `409` ante payload distinto) + Rate Limiting con `--proxy-headers` (`FORWARDED_ALLOW_IPS`) + `OrdenCreate` sin duplicados** (`RN-09`) | Reintentos de red del cliente, bots, proxies o claves predecibles podrían crear órdenes duplicadas, colapsar cuotas por IP compartida, filtrar `comprobante_token` o acaparar miles de unidades con ítems repetidos. | Generación de órdenes sin clave fuerte, aceptar `producto_id` duplicados o confiar en `X-Forwarded-For` desde `*`. | **Ventaja:** protege contra fallos de red, fuerza bruta, acaparamiento de inventario (cuota global `200/min`, `POST /api/ordenes` `5/min`, `POST /api/admin/login` `10/min`, `POST /api/ordenes/consultar` `10/min`, `GET /api/envios/cotizar` `20/min`, `GET /api/productos` `60/min` + paginación, `max_order_items=50`, `cantidad <= 50` sin duplicados) y spoofing de IP detrás del proxy (`FORWARDED_ALLOW_IPS=127.0.0.1` por defecto). **Costo:** el frontend genera UUID por intento y maneja `409`/`429`. |
| **ADR-05** | **Borrado lógico (`activo = False`) separado del ocultamiento por `stock == 0`** (`RN-01`, `RN-03`) | Eliminar físicamente un producto rompería la integridad referencial e histórica de `ItemOrden`, facturas PDF y métricas; desactivar automáticamente un producto al agotarse dificultaría su reposición operativa. | Borrado físico (`DELETE`) de productos o cambiar `activo = False` automáticamente al llegar `stock == 0`. | **Ventaja:** trazabilidad contable intacta y reaparición automática en tienda en cuanto el administrador repone stock, manteniendo los agotados visibles en el panel de gestión. **Costo:** las consultas públicas del catálogo deben filtrar consistentemente `activo == True` y `stock > 0`. |
| **ADR-06** | **Operación single-worker para v1 (un único proceso Uvicorn)** | En la primera versión productiva de ElectroStore se priorizó simplicidad operativa sin infraestructura auxiliar (sin Redis ni Object Storage): `AsyncIOScheduler` corre embebido en el proceso web, `slowapi` almacena contadores de rate limit en memoria RAM local y las imágenes de productos se escriben en el disco local (`backend/static/images/`). | Despliegue horizontal multi-worker/multi-nodo desde v1 con Redis, Object Storage y worker dedicado para tareas programadas. | **Ventaja:** despliegue mínimo, cero servicios externos de estado adicionales y `max_instances=1` efectivo dentro del proceso. **Restricciones obligatorias para escalar a múltiples workers:** (1) migrar el almacenamiento de `slowapi` a **Redis** para cuota global por IP; (2) extraer `AsyncIOScheduler` fuera del proceso web hacia un **cron/worker único** (evitando ejecuciones duplicadas del barrido TTL y alertas de stock); (3) mover `backend/static/images/` a **Object Storage** (S3/R2/GCS) o almacenamiento compartido; y (4) ajustar `pool_size`/`max_overflow` de SQLAlchemy acorde a `max_connections` de PostgreSQL. |
