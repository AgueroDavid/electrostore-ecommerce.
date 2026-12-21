# 11 — Filtros Facetados, Marca, Envío Gratis y Cuotas sin Interés (ElectroStore — Etapa 2)

> **Metodología:** Spec-Driven Development (SDD) — Especificación funcional, de contratos API y de interfaz para el enriquecimiento comercial de `Producto` y el sidebar de filtros facetados del catálogo.  
> **Compatibilidad:** Preserva íntegramente `RN-16` (categoría virtual `General`), `CO-11` (`AdminUndoContext`), `09-ui-ux-ficha-producto.md` y la escala compacta de `10-escala-y-densidad-ui.md`.  
> **Estado:** Implementada en `backend/` y `frontend/` (validada con `66 passed` en `pytest` y `npm run build`).

---

## 1. Nuevos Atributos de Dominio en `Producto`

| Atributo | Tipo y restricción | Valor por defecto | Regla de negocio y presentación |
| :--- | :--- | :---: | :--- |
| **`marca`** | `String(80)`, nullable | `NULL` (`None`) | Cadena recortada (`trim`); si se envía vacía se persiste como `NULL`. En UI (ficha de producto, faceta de marcas) se normaliza visualmente como **`"Genérico"`**. |
| **`envio_gratis`** | `Boolean`, `NOT NULL` | `false` | Indica si el producto cuenta con beneficio de envío sin cargo visible en tarjetas del catálogo, relacionados y Buy Box de la PDP. |
| **`cuotas_sin_interes`** | `Integer`, `NOT NULL` | `0` | Conjunto estrictamente permitido: **`{0, 3, 6, 9, 12, 18}`**. Cualquier otro entero (ej. `5`, `24`, `-3`) se rechaza con `422 Unprocessable Entity`. `0` significa sin cuotas sin interés. |

### Migración segura en PostgreSQL
Al inicializar la aplicación (`backend/app/main.py`), se ejecutan sentencias idempotentes sobre `productos` para no alterar ni perder registros existentes:
```sql
ALTER TABLE productos ADD COLUMN IF NOT EXISTS marca VARCHAR(80);
ALTER TABLE productos ADD COLUMN IF NOT EXISTS envio_gratis BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE productos ADD COLUMN IF NOT EXISTS cuotas_sin_interes INTEGER NOT NULL DEFAULT 0;
```

---

## 2. Fórmula de Cálculo y Presentación de Cuotas en UI

- Solo se muestra el beneficio cuando `cuotas_sin_interes > 0` y `precio > 0`.
- **Cálculo:**
  $$\text{montoCuota} = \text{round}\left(\frac{\text{precio}}{\text{cuotas\_sin\_interes}},\ 2\right)$$
- **Formato:** Pesos argentinos mediante `formatoARS` en [frontend/src/lib/format.ts](../../frontend/src/lib/format.ts) (separador de miles `.` y 2 decimales `,`, p. ej. `$75.000,00`).
- **Presentación por superficie:**
  - **Tarjetas del Catálogo y `RelatedProducts`:** recuadro fino con texto centrado justo encima del botón `Agregar al carrito`: **`{cuotas} x {formatoARS(montoCuota)} Sin Interés`** (ej. `6 x $75.000,00 Sin Interés`). Las tarjetas utilizan flex vertical (`flex flex-col flex-1` + `mt-auto`) para mantener el botón alineado en la base en todas las columnas.
  - **Buy Box de la PDP:** línea destacada debajo del precio: **`Hasta {cuotas} cuotas sin interés de {formatoARS(montoCuota)}`**.
  - **Pestaña `Información del producto` (PDP):** fila **`Marca`** (`marca || "Genérico"`) y reflejo de cuotas en **`Medios de pago`**.
  - **Vista previa en `/admin -> Inventario` (modal):** cuando `cuotas_sin_interes > 0` y `precio > 0`, muestra `Se mostrará: {cuotas} x {formatoARS(montoCuota)} Sin Interés`.

---

## 3. Contratos de Backend (`GET /api/productos`, CRUD y `CO-11`)

1. **Serialización (`ProductoOut`):** incluye `marca: str | None`, `envio_gratis: bool` y `cuotas_sin_interes: int` en listado (`GET /api/productos`) y detalle (`GET /api/productos/{id}`).
2. **Alta y edición (`POST /api/productos`, `PUT /api/admin/productos/{id}`, `PUT /api/productos/{id}`):**
   - Aceptan `marca`, `envio_gratis` y `cuotas_sin_interes` en `FormData`.
   - En `PUT`, enviar `marca=""` limpia `producto.marca = None` (detectando presencia en `request.form()`), y enviar `cuotas_sin_interes=0` desactiva las cuotas.
   - Rechazan cualquier `cuotas_sin_interes ∉ {0, 3, 6, 9, 12, 18}` con `422`.
3. **Compatibilidad con `CO-11` (`POST /api/admin/productos/{id}/revertir`):**
   - `ProductoRevertirIn` incorpora `marca: str | None = None`, `envio_gratis: bool | None = None` y `cuotas_sin_interes: int | None = None`, aplicados únicamente cuando están presentes en `payload.model_fields_set` (validando también el conjunto permitido de cuotas).
   - `AdminUndoContext` guarda en el snapshot `marcaAnterior`, `envioGratisAnterior` y `cuotasSinInteresAnterior` para que `Ctrl+Z` restaure los 3 atributos junto con el resto de los campos.
4. **Filtros opcionales server-side en `GET /api/productos`:**
   - Conserva compatibilidad total con `nombre`, `categoria_id`, `categoria=general`, `sort` y `ver_todos`.
   - Agrega soporte opcional para:
     - `precio_min` (`float >= 0`), `precio_max` (`float >= 0`)
     - `marca` (lista separada por comas o parámetros repetidos; `"Genérico"` / `"generico"` matchea `marca IS NULL` o vacía; OR entre múltiples marcas)
     - `envio_gratis` (`bool`)
     - `solo_cuotas` (`bool`, filtra `cuotas_sin_interes > 0`)
     - `cuotas` (lista separada por comas o parámetros repetidos de enteros en `{3, 6, 9, 12, 18}`; OR entre valores seleccionados)
     - `en_stock` (`bool`, filtra `stock > 0`)
     - `orden` (alias semántico compatible con `sort`: `relevantes`, `price_asc` / `precio_asc`, `price_desc` / `precio_desc`, `newest` / `recientes`).

---

## 4. Reglas de Filtrado Facetado y UX Responsive (Catálogo)

1. **Lógica de combinación:**
   - **AND** entre secciones distintas (categoría activa, búsqueda `?q=`, toggles, formas de pago, rango de precio y marcas).
   - **OR** dentro de multiselección de **Marcas** (`marca ∈ seleccionadas`) y dentro de multiselección de **Formas de pago / Cuotas** (`cuotas_sin_interes ∈ seleccionadas`).
2. **Contadores dinámicos `(N)`:**
   - Cada opción de `FORMAS DE PAGO` (`3, 6, 9, 12, 18 cuotas sin interés`) y cada opción de `MARCA` muestra su contador `(N)` calculado dinámicamente sobre el universo filtrado por el resto de las secciones (excluyendo temporalmente su propia faceta para permitir multiselección exploratoria sin ocultar opciones hermanas).
   - Las marcas se generan dinámicamente a partir de los productos activos del contexto actual (normalizando `null`/vacío como **`"Genérico"`**), ordenadas por cantidad descendente, con botón **`Ver más`** / **`Ver menos`** si superan **6 marcas**.
3. **Estructura visual compacta (`max-w-6xl`, escala `14px` desktop):**
   - **Superior:** pills rápidas de categorías (`Todas`, categorías físicas y `General` cuando corresponda).
   - **Desktop (`lg+`):** `lg:grid-cols-[240px_1fr] gap-6` — sidebar fijo a la izquierda y grilla `grid-cols-2 sm:grid-cols-3 xl:grid-cols-4 gap-4` a la derecha.
   - **Mobile (`< lg`):** botón compacto **`Filtros`** con badge de cantidad de filtros activos que abre un **drawer lateral** deslizable con el mismo conjunto de controles y cierre por botón o `Escape`.
   - **Bloques del Sidebar:**
     1. Contador en vivo **`X resultados`** + selector **`ORDENAR POR`** (`Más relevantes`, `Menor precio`, `Mayor precio`, `Más recientes`).
     2. Tarjeta blanca de toggles (`rounded-xl border p-3.5 space-y-2.5`): **`Cuotas sin interés`**, **`Envío gratis`** y **`Retiro inmediato`** (`stock > 0`).
     3. **`FORMAS DE PAGO`**: checkboxes `3, 6, 9, 12, 18 cuotas sin interés` con `(N)`.
     4. **`PRECIO`**: inputs compactos `Min` `-` `Max` + botón `>` (aplica por clic o `Enter`, ignorando valores negativos).
     5. **`MARCA`**: checkboxes ordenados por `(N)` descendente con `Ver más` (> 6).
   - **Chips activos y sincronización URL:** sobre la grilla se muestran chips removibles por cada filtro activo + botón **`Limpiar filtros`**, sincronizados con los `searchParams` de la URL sin romper `?categoria=general`, `?categoria_id=...` ni `?q=...`.
