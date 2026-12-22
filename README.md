# ElectroStore — Plataforma de E-commerce de Tecnología

[![Security & CI](https://github.com/AgueroDavid/electrostore-ecommerce./actions/workflows/security.yml/badge.svg)](https://github.com/AgueroDavid/electrostore-ecommerce./actions/workflows/security.yml)

Aplicación full-stack de comercio electrónico desarrollada con **Next.js 16.5.3 + React 19** (frontend) y **FastAPI + SQLAlchemy 2.0 + PostgreSQL 15** (backend), con integración a **Mercado Pago Checkout Pro**, cotización logística con **Andreani**, emisión de comprobantes internos PDF A4 con régimen de **Transparencia Fiscal (Ley 27.743)**, panel administrativo con deshacer (`Ctrl+Z`), gestión de banners, importación masiva Excel multi-imagen y especificaciones técnicas agrupadas en JSONB.

---

## Arquitectura y Stack Tecnológico

- **Frontend (`frontend/`):** Next.js 16.5.3 (`output: "standalone"`, `0 vulnerabilities`, App Router + SSR Open Graph), React 19, TypeScript, Tailwind CSS 4, `@dnd-kit`, `sonner`.
- **Backend (`backend/`):** FastAPI, Uvicorn (`--proxy-headers`), SQLAlchemy 2.0, Pydantic v2 (`pydantic-settings`), `slowapi`, `fpdf2`, `Pillow`, `pandas`/`openpyxl` (`read_only=True`), `fastapi-mail`, `APScheduler`, SDK oficial de Mercado Pago.
- **Persistencia:** PostgreSQL 15 Alpine en Docker (`docker-compose.yml` con `127.0.0.1:5433` y `no-new-privileges:true`), bloqueo pesimista `SELECT ... FOR UPDATE` para reservas atómicas de stock e índice único parcial para idempotencia.
- **Documentación SDD (Larman / UML 2.0):** [docs/specs/README.md](./docs/specs/README.md) (Mermaid fuente) y [docs/specs-svg/README.md](./docs/specs-svg/README.md) (espejo con 25 diagramas SVG vectoriales).

---

## Seguridad y Hardening

ElectroStore completó un ciclo de verificación y endurecimiento defensivo sobre **OWASP Top 10 (A01–A10)** respaldado por una suite de pruebas automatizadas (`187 passed` en `pytest`) y CI continuo:

- **Autenticación, CSRF y Control de Acceso (A01 / A07):** sesión administrativa con cookie `HttpOnly` firmada (HMAC-SHA256 con TTL acotado en `[300, 86400]` s ligado a `ADMIN_TOKEN` vía `get_settings()`, comparación en tiempo constante `hmac.compare_digest` y revocación server-side de `nonce` al cerrar sesión), **protección CSRF** en toda petición mutable (`POST`/`PUT`/`PATCH`/`DELETE`) autenticada por cookie validando `Origin`/`Referer` (`403` si falla), restricción de `ver_todos=true` a administradores, consulta puntual en `/mis-compras` (`orden_id` + `email`, `404` genérico), y protección de `/api/ordenes/{id}/estado-pago` y `/api/ordenes/{id}/comprobante.pdf` mediante cabecera `X-Comprobante-Token` (con limpieza inmediata de `?token=` en URL vía `history.replaceState`).
- **Pagos, Criptografía, SSRF e Idempotencia (A02 / A08 / A10):** validación criptográfica temprana de firma en webhooks de Mercado Pago (`x-signature` + `x-request-id` antes de parsear JSON, tolerancia 300 s, validación estricta de `payment_id` `^[A-Za-z0-9_-]{1,64}$`), re-consulta obligatoria a la API oficial, reserva atómica de stock (`SELECT ... FOR UPDATE`), `Idempotency-Key` estricta (`min_length=16`, comparación exacta de email, `409 Conflict` si varía el payload), CSPRNG (`crypto.randomUUID` / `crypto.getRandomValues`) en checkout, validación de `init_point` oficial de Mercado Pago, y defensa SSRF en Andreani (`https://` obligatorio, bloqueo de hosts locales/IPs no globales y `follow_redirects=False`).
- **Protección contra Abuso, Inyección y Validación de Archivos (A03 / A04):** rate limiting global y por endpoint con SlowAPI (soporte opcional `RATE_LIMIT_STORAGE_URI` para escalar con Redis), topes y validación de CP/CPA, peso y valor finito en envíos, escape de comodines SQL `LIKE` + `max_length=120`, sanitización CRLF en asuntos SMTP, normalización `_pdf_text()` en etiquetas/comprobantes PDF, `defusedxml` activo en `openpyxl` (`read_only=True`, anti *zip-bomb* real por chunks) y validación estricta de imágenes en `backend/app/security/file_validation.py` (anti-Path Traversal, rechazo de *symlinks*, magic bytes + Pillow thread-safe).
- **Defensa Web, Cabeceras y Logs de Seguridad (A05 / A09):** cabeceras HTTP de seguridad en Next.js (`poweredByHeader: false`, `CSP` con `upgrade-insecure-requests`, `HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`) y FastAPI (`Cache-Control: no-store` en `/api/admin/*` y `/api/ordenes*`, `HSTS` en producción), CORS estricto + `TrustedHostMiddleware`, eventos de auditoría/seguridad (`security.*` y `audit.*`) sin secretos ni PII, handler `429` con `WARNING` y sanitización anti *Log Injection* (CRLF).
- **Producción, Dependencias e Infraestructura (A05 / A06):** validación *fail-fast* en producción contra secretos débiles/placeholders, claves repetidas y wildcards `*` en `CORS_ORIGINS`/`ALLOWED_HOSTS`/`FORWARDED_ALLOW_IPS`; PostgreSQL en `127.0.0.1` con `no-new-privileges:true` y `healthcheck`; `Dockerfile` multi-stage `non-root` read-only con `HEALTHCHECK`; pipeline automatizado en **GitHub Actions** (`.github/workflows/security.yml` con `pytest`, `pip-audit`, `npm audit --omit=dev` y `next build`) y **Dependabot** (`.github/dependabot.yml`) con PRs semanales agrupados (`minor`/`patch`).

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
