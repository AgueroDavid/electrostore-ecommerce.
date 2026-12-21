# ElectroStore — Plataforma de E-commerce de Tecnología

Aplicación full-stack de comercio electrónico desarrollada con **Next.js 16.5.3 + React 19** (frontend) y **FastAPI + SQLAlchemy 2.0 + PostgreSQL 15** (backend), con integración a **Mercado Pago Checkout Pro**, cotización logística con **Andreani**, emisión de comprobantes internos PDF A4 con régimen de **Transparencia Fiscal (Ley 27.743)**, panel administrativo con deshacer (`Ctrl+Z`), gestión de banners, importación masiva Excel multi-imagen y especificaciones técnicas agrupadas en JSONB.

---

## Arquitectura y Stack Tecnológico

- **Frontend (`frontend/`):** Next.js 16.5.3 (`output: "standalone"`, `0 vulnerabilities`, App Router + SSR Open Graph), React 19, TypeScript, Tailwind CSS 4, `@dnd-kit`, `sonner`.
- **Backend (`backend/`):** FastAPI, Uvicorn (`--proxy-headers`), SQLAlchemy 2.0, Pydantic v2 (`pydantic-settings`), `slowapi`, `fpdf2`, `Pillow`, `pandas`/`openpyxl` (`read_only=True`), `fastapi-mail`, `APScheduler`, SDK oficial de Mercado Pago.
- **Persistencia:** PostgreSQL 15 Alpine en Docker (`docker-compose.yml` con `127.0.0.1:5433` y `no-new-privileges:true`), bloqueo pesimista `SELECT ... FOR UPDATE` para reservas atómicas de stock e índice único parcial para idempotencia.
- **Documentación SDD (Larman / UML 2.0):** [docs/specs/README.md](./docs/specs/README.md) (Mermaid fuente) y [docs/specs-svg/README.md](./docs/specs-svg/README.md) (espejo con 25 diagramas SVG vectoriales).

---

## Seguridad y Hardening

ElectroStore incorpora controles defensivos contra OWASP Top 10 y ataques automatizados, respaldados por una suite de pruebas automatizadas (`129 passed` en `pytest`):

- **Autenticación, CSRF y Control de Acceso:** sesión administrativa con cookie `HttpOnly` firmada (HMAC-SHA256 con expiración de 12 h ligada a `ADMIN_TOKEN`, comparación en tiempo constante `hmac.compare_digest`, sin tokens en frontend ni query strings), **protección CSRF** en toda petición mutable (`POST`/`PUT`/`PATCH`/`DELETE`) autenticada por cookie validando estrictamente `Origin`/`Referer` contra orígenes permitidos (`403` si falla), y consulta puntual de órdenes en `/mis-compras` (`POST /api/ordenes/consultar` con validación `orden_id` + `email`, respuesta `404` genérica y comprobantes PDF con token HMAC-SHA256).
- **Pagos, Proxy e Idempotencia:** validación criptográfica temprana de firma en webhooks de Mercado Pago (`x-signature` + `x-request-id` antes de parsear JSON, ventana de tolerancia de 300 s), re-consulta obligatoria a la API oficial, reserva atómica de stock (`SELECT ... FOR UPDATE`), Uvicorn con `--proxy-headers` y `FORWARDED_ALLOW_IPS` acotado (`127.0.0.1` por defecto, nunca `*`), bloqueo de `producto_id` duplicados en `OrdenCreate`, `Idempotency-Key` estricta (`min_length=16`, `409 Conflict` si varía el payload) y validación de `init_point` (`https://`, sin credenciales ni puertos no estándar, TLDs oficiales de Mercado Pago).
- **Protección contra Abuso y Validación de Archivos:** rate limiting global y por endpoint con SlowAPI, topes en `OrdenCreate` (ítems y cantidad) y validación estricta en `backend/app/security/file_validation.py`: anti-Path Traversal con `Path.resolve().is_relative_to`, rechazo de *symlinks* (`is_symlink()`), tope de 5 MB, magic bytes + Pillow thread-safe anti *decompression bombs*, anti *zip-bomb* real leyendo por chunks (tope 25 MB descomprimidos y 200 entradas ZIP) con `openpyxl` en modo `read_only=True` y tope de 5000 filas en `.xlsx`, además de manejo transaccional de imágenes (borrado post-`commit` y limpieza en rollback).
- **Defensa Web, Sanitización y Logs:** cabeceras HTTP de seguridad en Next.js y FastAPI (`CSP` con `upgrade-insecure-requests` + `HSTS` en producción, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`), CORS estricto + `TrustedHostMiddleware`, escape HTML (`html.escape`) en plantillas de correo, límites en JSONB de especificaciones (32 KB, 20 grupos, 30 ítems), rechazo de `http://` externo, `//` y caracteres de control (`[\x00-\x1f\x7f]`) en URLs/banners, logs sanitizados sin PII y ocultamiento de errores internos 500 y `/docs` en producción.
- **Producción, Secretos e Infraestructura:** validación *fail-fast* de secretos en arranque (`ADMIN_TOKEN` y `COMPROBANTE_TOKEN_SECRET` >= 32 caracteres cuando `ENVIRONMENT=production`), PostgreSQL restringido a `127.0.0.1` con `security_opt: ["no-new-privileges:true"]` en `docker-compose.yml`, secretos fuera de Git (`.gitignore` endurecido + `.env.example`), separación de `backend/requirements.txt` (runtime, driver único `psycopg2-binary`) y `backend/requirements-dev.txt`, Next.js `16.5.3` (`0 vulnerabilities`) con `output: "standalone"` y `Dockerfile` multi-stage `non-root` con código en solo lectura (`root:appgroup` / `root:nodejs`, escritura limitada a `/app/static/images` y `.next/cache`).

---

## Instalación y Ejecución Local

### 1. Base de datos (PostgreSQL 15 en Docker)

Copiá la plantilla raíz y definí credenciales locales antes de levantar el contenedor (escucha únicamente en `127.0.0.1:5433` con `no-new-privileges:true`):

```bash
cp .env.example .env
docker compose up -d
```

### 2. Backend (FastAPI)

Configurá `backend/.env.development` tomando como referencia [`backend/.env.example`](./backend/.env.example) (incluyendo `DATABASE_URL`, `ADMIN_TOKEN`, `COMPROBANTE_TOKEN_SECRET`, `FORWARDED_ALLOW_IPS`, `MERCADOPAGO_ACCESS_TOKEN` y `MERCADOPAGO_WEBHOOK_SECRET`):

```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend (Next.js)

Configurá `NEXT_PUBLIC_API_URL=http://localhost:8000` en `frontend/.env.local` (nunca expongas secretos con prefijo `NEXT_PUBLIC_`):

```bash
cd frontend
npm ci
npm run dev
```

### 4. Despliegue en contenedores (`Dockerfile` multi-stage `non-root`)

Tanto [`backend/Dockerfile`](./backend/Dockerfile) (`appuser`, código en solo lectura y Uvicorn con `--proxy-headers` + `FORWARDED_ALLOW_IPS`) como [`frontend/Dockerfile`](./frontend/Dockerfile) (`nextjs`, bundle `output: "standalone"` sin `devDependencies` y código en solo lectura) están preparados para producción. En entornos productivos es obligatorio configurar `ENVIRONMENT=production` con secretos >= 32 caracteres y anteponer un Reverse Proxy con terminación TLS (Nginx, Caddy o Cloudflare Tunnel) exponiendo `PUBLIC_API_URL` sobre `https://` (ver [`docs/mercadopago-checkout-pro.md`](./docs/mercadopago-checkout-pro.md)).

---

## Verificación y Pruebas

```bash
# Suite completa de backend (129 tests)
cd backend && ./venv/bin/pytest -v

# Build de producción (standalone) y chequeo TypeScript de frontend
cd frontend && npm run build
```
