# ElectroStore — Plataforma de E-commerce de Tecnología

Aplicación full-stack de comercio electrónico desarrollada con **Next.js 16 + React 19** (frontend) y **FastAPI + SQLAlchemy 2.0 + PostgreSQL 15** (backend), con integración a **Mercado Pago Checkout Pro**, cotización logística con **Andreani**, emisión de comprobantes internos PDF A4 con régimen de **Transparencia Fiscal (Ley 27.743)**, panel administrativo con deshacer (`Ctrl+Z`), gestión de banners, importación masiva Excel multi-imagen y especificaciones técnicas agrupadas en JSONB.

---

## Arquitectura y Stack Tecnológico

- **Frontend (`frontend/`):** Next.js 16 (App Router + SSR Open Graph), React 19, TypeScript, Tailwind CSS 4, `@dnd-kit`, `sonner`.
- **Backend (`backend/`):** FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2 (`pydantic-settings`), `slowapi`, `fpdf2`, `Pillow`, `pandas`/`openpyxl`, `fastapi-mail`, `APScheduler`, SDK oficial de Mercado Pago.
- **Persistencia:** PostgreSQL 15 Alpine en Docker (`docker-compose.yml`), bloqueo pesimista `SELECT ... FOR UPDATE` para reservas atómicas de stock e índice único parcial para idempotencia.
- **Documentación SDD (Larman / UML 2.0):** [docs/specs/README.md](./docs/specs/README.md) (Mermaid fuente) y [docs/specs-svg/README.md](./docs/specs-svg/README.md) (espejo con 25 diagramas SVG vectoriales).

---

## Seguridad y Hardening

ElectroStore incorpora controles defensivos contra OWASP Top 10 y ataques automatizados, respaldados por una suite de pruebas automatizadas (`120 passed` en `pytest`):

- **Autenticación y Control de Acceso:** sesión administrativa con cookie `HttpOnly` firmada (HMAC-SHA256 con expiración de 12 h ligada a `ADMIN_TOKEN`, comparación en tiempo constante `hmac.compare_digest`, sin tokens en frontend ni query strings) y consulta puntual de órdenes en `/mis-compras` (`POST /api/ordenes/consultar` con validación `orden_id` + `email`, respuesta `404` genérica y comprobantes PDF con token HMAC-SHA256).
- **Pagos y Transacciones:** validación criptográfica temprana de firma en webhooks de Mercado Pago (`x-signature` + `x-request-id` antes de parsear JSON, ventana de tolerancia de 300 s), re-consulta obligatoria a la API oficial, reserva atómica de stock (`SELECT ... FOR UPDATE`) y validación de host `https://` en `init_point`.
- **Protección contra Abuso y Cargas Maliciosas:** rate limiting global y por endpoint con SlowAPI, topes en `OrdenCreate` (ítems y cantidad) y validación estricta de archivos (`backend/app/security/file_validation.py`: anti-Path Traversal con `Path.resolve().is_relative_to`, tope de 5 MB, magic bytes + Pillow anti *decompression bombs*, y control anti *zip-bomb* / 5000 filas en `.xlsx`).
- **Defensa Web y Sanitización:** cabeceras HTTP de seguridad en Next.js y FastAPI (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`), CORS estricto + `TrustedHostMiddleware`, escape HTML (`html.escape`) en plantillas de correo, límites en JSONB de especificaciones (32 KB, 20 grupos, 30 ítems), rechazo de `http://` externo y `//`, y ocultamiento de errores internos 500 y `/docs` en producción.
- **Infraestructura y Despliegue:** PostgreSQL restringido a `127.0.0.1` en `docker-compose.yml`, secretos fuera de Git (`.gitignore` endurecido + `.env.example`), dependencias fijadas en `backend/requirements.txt` y `Dockerfile` multi-stage con usuarios `non-root` (`appuser` y `nextjs`).

---

## Instalación y Ejecución Local

### 1. Base de datos (PostgreSQL 15 en Docker)

Copiá la plantilla raíz y definí credenciales locales antes de levantar el contenedor (escucha únicamente en `127.0.0.1:5433`):

```bash
cp .env.example .env
docker compose up -d
```

### 2. Backend (FastAPI)

Configurá `backend/.env.development` tomando como referencia [`backend/.env.example`](./backend/.env.example) (incluyendo `DATABASE_URL`, `ADMIN_TOKEN`, `COMPROBANTE_TOKEN_SECRET`, `MERCADOPAGO_ACCESS_TOKEN` y `MERCADOPAGO_WEBHOOK_SECRET`):

```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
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

Tanto [`backend/Dockerfile`](./backend/Dockerfile) (`appuser`) como [`frontend/Dockerfile`](./frontend/Dockerfile) (`nextjs`) están preparados con compilación multi-stage y ejecución sin privilegios `root`. En producción es obligatorio anteponer un Reverse Proxy con terminación TLS (Nginx, Caddy o Cloudflare Tunnel) exponiendo `PUBLIC_API_URL` sobre `https://` (ver [`docs/mercadopago-checkout-pro.md`](./docs/mercadopago-checkout-pro.md)).

---

## Verificación y Pruebas

```bash
# Suite completa de backend (120 tests)
cd backend && ./venv/bin/pytest -v

# Build de producción y chequeo TypeScript de frontend
cd frontend && npm run build
```
