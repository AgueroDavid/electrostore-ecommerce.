# 14 — Características Técnicas Agrupadas en la Ficha de Producto (PDP)

> **Metodología:** Spec-Driven Development (SDD) — Especificación del atributo estructurado `especificaciones_tecnicas`, contratos API, editor visual administrativo y tabla agrupada en la PDP.  
> **Compatibilidad:** Preserva íntegramente `RN-16` (`General`), `CO-11` (`AdminUndoContext`), `09-ui-ux-ficha-producto.md`, la escala compacta de [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md) y `13-precio-sin-impuestos-nacionales.md`.

---

## 1. Modelo de Datos (`especificaciones_tecnicas` en `Producto`)

Se agrega la columna estructurada `especificaciones_tecnicas` en la tabla `productos`:

| Atributo | Tipo físico | Valor por defecto | Estructura JSON |
| :--- | :--- | :---: | :--- |
| **`especificaciones_tecnicas`** | `JSONB` (PostgreSQL) / `JSON` (SQLAlchemy ORM), `NOT NULL` | `[]` | `list[{ "grupo": str, "items": list[{ "clave": str, "valor": str }] }]` |

### Migración segura en PostgreSQL
Al inicializar la aplicación (`backend/app/main.py`), se ejecuta de forma idempotente sin alterar productos existentes:
```sql
ALTER TABLE productos ADD COLUMN IF NOT EXISTS especificaciones_tecnicas JSONB NOT NULL DEFAULT '[]'::jsonb;
```

### Reglas de validación y sanitización
1. **Esquema estricto:**
   - `EspecificacionItem`: `{ "clave": str, "valor": str }`.
   - `EspecificacionGrupo`: `{ "grupo": str, "items": list[EspecificacionItem] }`.
2. **Sanitización desde formularios:**
   - Se recortan espacios (`trim`) en `grupo`, `clave` y `valor`.
   - Si una fila llega completamente vacía (`clave == ""` y `valor == ""`), se descarta automáticamente.
   - Si un grupo queda completamente vacío (`grupo == ""` y sin filas con contenido), se descarta automáticamente.
3. **Rechazo por estructura inválida (`422 Unprocessable Entity`):**
   - JSON malformado o tipo raíz distinto de lista.
   - Grupo sin nombre (`grupo == ""`) que contenga ítems, o grupo con nombre sin ningún ítem válido.
   - Ítem incompleto (con `clave` sin `valor` o `valor` sin `clave`).
   - Límites razonables de longitud: `grupo <= 80`, `clave <= 100`, `valor <= 300`.

---

## 2. Contratos de Backend (`backend/app/main.py`)

1. **Serialización (`ProductoOut`):**
   - Incluye `especificaciones_tecnicas: list[EspecificacionGrupo] = []` en `GET /api/productos`, `GET /api/productos/{id}`, `POST /api/productos`, `PUT /api/admin/productos/{id}`, `PUT /api/productos/{id}`, `PATCH /api/productos/{id}/stock` y `CO-11` (`POST /api/admin/productos/{id}/revertir`).
2. **Creación y edición (`POST` / `PUT`):**
   - Aceptan `especificaciones_tecnicas` serializado como JSON en `FormData`.
   - En `POST`: si se omite o llega vacío, persiste `[]`.
   - En `PUT`: si el campo viene presente en `request.form()`, reemplaza las especificaciones por la lista validada (permitiendo limpiar a `[]`); si el campo se omite, conserva las especificaciones actuales.
3. **Compatibilidad con `CO-11` (`POST /api/admin/productos/{id}/revertir`):**
   - `ProductoRevertirIn` incorpora `especificaciones_tecnicas: list[dict] | None = None`, aplicado solo cuando está en `model_fields_set` y validado con las mismas reglas estrictas.
   - `AdminUndoContext` guarda `especificacionesTecnicasAnterior` en el snapshot de edición para que `Ctrl+Z` restaure los grupos previos exactamente.
4. **Importación masiva de Excel (`POST /api/productos/importar`):**
   - Columna opcional `especificaciones_tecnicas` (o `"Especificaciones Técnicas"`):
     - Si falta o viene vacía → `[]`.
     - Si comienza con `[` → se parsea como JSON válido (`[{"grupo": "...", "items": [{"clave": "...", "valor": "..."}]}]`).
     - Si viene en texto estructurado → soporta grupos separados por `;` o salto de línea con formato `Grupo: Clave=Valor | Clave2=Valor2`.
     - Si la estructura es inválida → se reporta en `detalle_errores` de esa fila sin afectar el resto (savepoint por fila).

---

## 3. Editor Visual en `/admin -> Inventario`

En el modal de **Nuevo Producto** y **Editar Producto** ([frontend/src/app/admin/page.tsx](../../frontend/src/app/admin/page.tsx)), se incorpora una sección colapsable y compacta **`Características Técnicas`** (componente modular [AdminTechSpecsEditor.tsx](../../frontend/src/components/AdminTechSpecsEditor.tsx)):

- **Selector rápido de plantillas precargadas** (*Componentes*, *Periféricos*, *Audio*, *Notebook*) que genera los grupos y claves base vacíos; si ya existen datos cargados, solicita confirmación antes de reemplazar.
- **Botón `+ Agregar grupo`**: añade un bloque con input para nombre del grupo (ej. *Procesador*, *Memoria*, *Conectividad*) y botón para eliminar el grupo.
- **Filas compactas por grupo:** `Clave` | `Valor` + botón eliminar fila + botón **`+ Agregar característica`**.
- Al guardar, envía la lista saneada como JSON en `FormData` y registra `especificacionesTecnicasAnterior` en `AdminUndoContext` (`CO-11`).

---

## 4. Presentación Visual en la Ficha de Producto (`ProductTechSpecs`)

Componente [frontend/src/components/pdp/ProductTechSpecs.tsx](../../frontend/src/components/pdp/ProductTechSpecs.tsx) integrado en [frontend/src/components/ProductoDetalle.tsx](../../frontend/src/components/ProductoDetalle.tsx) (pestaña **`Características Técnicas`**) respetando la escala compacta (`14px` desktop, `max-w-5xl`):

1. **Título superior izquierdo:** `Características Técnicas`.
2. **Encabezado centrado del artículo:**
   - Marca en semibold (`producto.marca || "Genérico"`).
   - Nombre completo del producto en negrita (`text-base sm:text-lg font-bold text-slate-900`).
   - Subtítulo discreto en gris: `Artículo: #{producto.id}`.
3. **Tabla agrupada con zebra striping:**
   - Cada grupo separado por `border-t border-slate-200 py-3` en grilla `grid-cols-1 md:grid-cols-[220px_1fr] gap-2 md:gap-6`.
   - Columna izquierda: nombre del grupo (`font-semibold text-slate-900 text-sm`).
   - Columna derecha: filas `grid-cols-2 px-3 py-2 text-xs sm:text-sm` con alternancia `odd:bg-slate-50 even:bg-white`, clave en `text-slate-500` y valor en `text-slate-900`.
4. **Fallback automático cuando `especificaciones_tecnicas` está vacío:**
   - Muestra automáticamente el grupo **`Información general`** con: **Marca**, **Categoría**, **Disponibilidad**, **Modalidades de entrega**, **Cuotas sin interés / Medios de pago** e **IVA incluido**, garantizando que la sección siempre se vea completa y consistente.
