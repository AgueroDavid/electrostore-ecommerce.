# 12 — Carrusel de Banners Promocionales (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de dominio, contratos API y experiencia de usuario para banners promocionales administrables en la cabecera de la tienda.  
> **Compatibilidad:** Respeta la escala visual compacta de [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md), los filtros por URL de [11-filtros-y-cuotas-catalogo.md](./11-filtros-y-cuotas-catalogo.md) y el esquema de almacenamiento estático (`/static/images/`).

---

## 1. Modelo de Datos (`Banner`)

Tabla física en PostgreSQL: `banners` (creada de forma segura en inicialización vía `Base.metadata.create_all` y sentencia idempotente `CREATE TABLE IF NOT EXISTS banners (...)` sin afectar datos existentes).

| Atributo | Tipo y restricción | Valor por defecto | Regla de negocio |
| :--- | :--- | :---: | :--- |
| **`id`** | `Integer`, PK, autoincremental | — | Identificador único del banner. |
| **`titulo`** | `String(120)`, `NOT NULL` | — | Título descriptivo (recortado con `trim`, no vacío, máx. 120 caracteres). Se utiliza también como texto alternativo (`alt`) accesible en la tienda. |
| **`imagen_url`** | `String(500)`, `NOT NULL` | — | Ruta local (`/static/images/banner_<uuid>.<ext>`) o URL HTTP/HTTPS de la placa panorámica. |
| **`enlace_url`** | `String(500)`, `NULL` | `NULL` | Destino opcional al hacer clic en el banner (ruta interna como `/?solo_cuotas=true`, `/?categoria=Componentes`, `/productos/5` o URL externa `http://`/`https://`). |
| **`orden`** | `Integer`, `NOT NULL` | Correlativo único desde `0` | Posición de visualización. Al crear un banner se asigna `max(orden) + 1` (o `0` si no existen registros). Ante duplicados heredados se normaliza correlativamente `0, 1, 2, ...` por `(orden ASC, id ASC)`. |
| **`activo`** | `Boolean`, `NOT NULL` | `true` | Controla visibilidad pública. Solo los banners con `activo = true` aparecen en la tienda. |
| **`creado_en`** | `DateTime(timezone=True)`, `NOT NULL` | `now()` | Fecha y hora de creación del banner. |

### Reglas de validación de imagen y enlace
- **Formato panorámico recomendado:** `~1600×400 px` (relación de aspecto `4:1`), mostrado de forma informativa en `/admin -> Banners`.
- **Subida de archivo:** se aceptan únicamente extensiones `.jpg`, `.jpeg`, `.png` y `.webp`, con tamaño máximo de **5 MB** (`5 * 1024 * 1024` bytes). Los archivos fuera de formato o tamaño se rechazan con `400 Bad Request`.
- **Alternativa por URL:** si no se adjunta archivo en `POST /api/admin/banners`, puede enviarse `imagen_url` no vacía (`/static/...`, `http://...` o `https://...`). Si faltan ambos, se rechaza con `400`.
- **Limpieza de archivo local:** al reemplazar la imagen en `PUT` o eliminar un banner en `DELETE`, si la `imagen_url` previa corresponde a un archivo local bajo `/static/images/`, se elimina del disco de forma segura.

---

## 2. Contratos de Endpoints (`backend/app/main.py`)

| Método y Ruta | Autenticación | Propósito y Comportamiento |
| :--- | :---: | :--- |
| **`GET /api/banners`** | Público | Devuelve únicamente los banners con `activo = true` ordenados por `orden ASC, id ASC`. |
| **`GET /api/admin/banners`** | `X-Admin-Token` | Devuelve todos los banners (activos e inactivos) ordenados por `orden ASC, id ASC`, normalizando órdenes duplicados si existieran. |
| **`POST /api/admin/banners`** | `X-Admin-Token` | Recibe `FormData` con `titulo` (obligatorio), `imagen` (archivo opcional `jpg/jpeg/png/webp`, ≤ 5 MB) o `imagen_url` (opcional si hay archivo), `enlace_url` (opcional) y `activo` (default `true`). Asigna `orden = max(orden) + 1` (o `0` si está vacía). Devuelve `201 Created`. |
| **`PUT /api/admin/banners/reordenar`** | `X-Admin-Token` | Recibe JSON `[{ "id": int, "orden": int }, ...]`, actualiza las posiciones en lote y retorna la lista completa normalizada (`orden ASC, id ASC`). |
| **`PUT /api/admin/banners/{id}`** | `X-Admin-Token` | Recibe `FormData` para editar `titulo`, `enlace_url`, `activo` y reemplazar opcionalmente `imagen` o `imagen_url` (borrando el archivo local previo si fue reemplazado). Devuelve `404` si el ID no existe. |
| **`DELETE /api/admin/banners/{id}`** | `X-Admin-Token` | Elimina físicamente el banner (`204 No Content`), elimina su archivo local en `/static/images/` si corresponde y renormaliza el orden restante. Devuelve `404` si no existe. |

---

## 3. Panel Administrativo (`/admin -> Banners`)

- Se incorpora la pestaña **`Banners`** junto a **Inventario**, **Pedidos**, **Categorías** y **Métricas** en [frontend/src/app/admin/page.tsx](../../frontend/src/app/admin/page.tsx), manteniendo el contenedor `max-w-6xl` y densidad compacta (`h-9`, `p-4`, `text-sm`).
- **Formulario compacto (Crear / Editar):**
  - Selector de imagen con vista previa panorámica (`aspect-[4/1]`) y nota guía **`Recomendado: 1600×400 px (relación 4:1 · JPG, PNG o WebP hasta 5 MB)`**, más campo opcional de URL de imagen directa.
  - Input de **Título** (obligatorio, máx. 120 caracteres).
  - Input opcional de **Enlace destino** con placeholder `"Ej: /?solo_cuotas=true o /?categoria=Componentes"`.
  - Toggle **Activo** (`true` por defecto al crear).
- **Listado administrable:**
  - Miniatura panorámica (`aspect-[4/1]`), título, enlace destino (si existe), badge de estado (`Activo` en verde / `Inactivo` en gris) y posición legible (`Orden #1`, `Orden #2`, ...).
  - Arrastre por asa `≡` (`@dnd-kit`) para reordenar contra `PUT /api/admin/banners/reordenar`.
  - Switch rápido de activar/pausar (`PUT /api/admin/banners/{id}`), botón **Editar** (carga el banner en el formulario) y botón **Eliminar** con confirmación.

---

## 4. Comportamiento del Carrusel en la Tienda (`HeroBannerCarousel`)

Componente [frontend/src/components/HeroBannerCarousel.tsx](../../frontend/src/components/HeroBannerCarousel.tsx) ubicado en la parte superior de [frontend/src/app/page.tsx](../../frontend/src/app/page.tsx), dentro del contenedor `max-w-6xl mx-auto` y por encima del catálogo y los filtros:

1. **Geometría compacta:** contenedor `rounded-xl overflow-hidden` con altura responsive **`h-[140px] sm:h-[200px] lg:h-[260px]`** e imagen **`w-full h-full object-cover`**.
2. **Navegación y controles:**
   - Flechas laterales minimalistas (`<` y `>`) a izquierda y derecha y puntos indicadores centrados en el borde inferior, renderizados **únicamente cuando hay 2 o más banners activos**.
   - **Auto-play** automático cada **5 segundos** (`5000 ms`) que se pausa al pasar el cursor (`onMouseEnter` / `onMouseLeave`) o enfocar controles internos.
   - **Soporte táctil (swipe)** en dispositivos móviles (`onTouchStart` / `onTouchEnd` con umbral horizontal mínimo).
3. **Interacción con enlaces:**
   - Si `enlace_url` comienza con `/`, toda la placa se envuelve en `<Link href={enlace_url}>` (navegación SPA de Next.js). Además, la página del catálogo resuelve tanto `/?categoria=general` como `/?categoria=<NombreCategoria>` (case-insensitive) y los filtros facetados (`/?solo_cuotas=true`, `/?envio_gratis=true`, etc.).
   - Si `enlace_url` es externa (`http://` o `https://`), se abre mediante `<a>` con `rel="noopener noreferrer"`.
   - Si `enlace_url` es `null` o vacía, la placa se muestra de forma informativa sin enlace.
4. **Condiciones de ocultamiento:**
   - Si `GET /api/banners` devuelve `0` banners activos, el componente retorna `null` sin reservar altura vacía.
   - Si el usuario tiene una búsqueda de texto activa (`q` no vacía en URL), el carrusel se oculta para priorizar los resultados del catálogo.
