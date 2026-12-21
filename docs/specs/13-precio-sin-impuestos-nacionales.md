# 13 — Precio sin Impuestos Nacionales (Transparencia Fiscal — Ley 27.743)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de dominio, cálculo impositivo informativo, contratos API, comprobante PDF y presentación visual en toda la tienda.  
> **Compatibilidad:** Preserva íntegramente `RN-16` (`General`), `CO-11` (`AdminUndoContext`), `RN-18` (comprobante PDF interno no fiscal), la escala visual compacta de [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md) y los filtros de [11-filtros-y-cuotas-catalogo.md](./11-filtros-y-cuotas-catalogo.md).

---

## 1. Atributo de Dominio `alicuota_iva` y Campo Derivado

Se incorpora `alicuota_iva` en la entidad `Producto` (tabla `productos`), representando la alícuota de IVA nacional incluida en el precio final publicado al consumidor:

| Atributo | Tipo y restricción | Valor por defecto | Regla de negocio |
| :--- | :--- | :---: | :--- |
| **`alicuota_iva`** | `Numeric(5, 2)`, `NOT NULL` | `21.0` | Valores estrictamente permitidos: **`{21.0, 10.5, 0.0}`** (`21% General`, `10,5% Informática / Reducida`, `0% Exento`). Cualquier otro valor (ej. `15`, `-5`, `27`) se rechaza con `422 Unprocessable Entity`. |
| **`precio_sin_impuestos`** | Derivado (`float`, solo lectura en API) | Calculado | Importe informativo neto de IVA nacional, redondeado a 2 decimales, nunca modifica el precio final cobrado. |

### Migración segura en PostgreSQL
Al inicializar la aplicación (`backend/app/main.py`), se aplica de forma idempotente sin alterar precios ni perder registros previos:
```sql
ALTER TABLE productos ADD COLUMN IF NOT EXISTS alicuota_iva NUMERIC(5, 2) NOT NULL DEFAULT 21.0;
```

---

## 2. Fórmula de Cálculo (Backend y Frontend)

Dado un precio final `precio >= 0` y una alícuota `alicuota_iva ∈ {0.0, 10.5, 21.0}`:

$$\text{precio\_sin\_impuestos} = \text{round}\left(\frac{\text{precio}}{1 + \frac{\text{alicuota\_iva}}{100}},\ 2\right)$$

- **Ejemplos de referencia:**
  - `precio = $450.000,00` con `alicuota_iva = 21.0%` → **`$371.900,83`** (`450000 / 1.21`).
  - `precio = $450.000,00` con `alicuota_iva = 10.5%` → **`$407.239,82`** (`450000 / 1.105`).
  - `precio = $450.000,00` con `alicuota_iva = 0.0%` → **`$450.000,00`** (`Exento`).
- En backend se implementa en el helper reutilizable `calcular_precio_sin_impuestos(precio, alicuota_iva)` (con `Decimal` y `ROUND_HALF_UP`).
- En frontend se espeja en `calcularPrecioSinImpuestos(precio, alicuotaIva = 21)` dentro de [frontend/src/lib/format.ts](../../frontend/src/lib/format.ts).

---

## 3. Contratos de Backend (`main.py` y `comprobante_pdf.py`)

1. **Serialización (`ProductoOut`):**
   - Todas las respuestas de `GET /api/productos`, `GET /api/productos/{id}`, `POST /api/productos`, `PUT /api/admin/productos/{id}`, `PUT /api/productos/{id}`, `PATCH /api/productos/{id}/stock` y `CO-11` (`POST /api/admin/productos/{id}/revertir`) incluyen `alicuota_iva` (`float`) y `precio_sin_impuestos` (`float`).
2. **Creación y edición (`POST` / `PUT`):**
   - Aceptan `alicuota_iva` en `FormData` (tolerando coma o punto decimal, ej. `10,5` o `10.5`). Si se omite en `POST`, se aplica el default `21.0`; si se omite en `PUT`, se conserva el valor actual.
   - Rechazan con `422` cualquier valor fuera de `{0.0, 10.5, 21.0}`.
3. **Compatibilidad con `CO-11` (`POST /api/admin/productos/{id}/revertir`):**
   - `ProductoRevertirIn` incorpora `alicuota_iva: float | None = None`, aplicado únicamente cuando está presente en `model_fields_set` y validado contra `{0.0, 10.5, 21.0}`.
   - `AdminUndoContext` guarda `alicuotaIvaAnterior` en el snapshot de edición para que `Ctrl+Z` restaure la alícuota junto con el resto de los campos.
4. **Importación masiva de Excel (`POST /api/productos/importar`):**
   - Columna opcional `alicuota_iva` (tolerando mayúsculas/minúsculas, acentos y espacios como `Alícuota IVA`).
   - Acepta `21`, `21.0`, `10.5`, `10,5`, `0` (con o sin `%`); si la columna no existe o la celda está vacía, asigna `21.0`.
   - Si una fila contiene una alícuota inválida, se reporta en `detalle_errores` sin corromper las filas válidas (savepoint por fila).
5. **Comprobante PDF (`backend/app/comprobante_pdf.py`):**
   - Agrega un bloque discreto de transparencia fiscal en el resumen de totales del PDF A4 con:
     - **Subtotal sin Impuestos Nacionales:** suma de `calcular_precio_sin_impuestos(subtotal_item, alicuota_item)` usando la alícuota de cada producto (o `21.0%` por defecto si es un pedido histórico sin alícuota disponible).
     - **IVA contenido estimado:** diferencia `subtotal_productos - subtotal_sin_impuestos`.
   - El **TOTAL ABONADO (ARS)** permanece inalterado; se mantiene la leyenda obligatoria no fiscal (`RN-18`).

---

## 4. Reglas de Presentación Visual (Frontend)

Siguiendo la Ley 27.743 (tipografía secundaria de menor tamaño y jerarquía que el precio final al consumidor) y la escala compacta de `10-escala-y-densidad-ui.md`:

- **Tarjetas del Catálogo (`page.tsx`), `RelatedProducts` y `/favoritos`:**
  - Justo debajo del precio principal y arriba del bloque de cuotas sin interés (`text-[11px] leading-tight text-slate-500`):
    - Cuando `alicuota_iva > 0`: `Precio sin Impuestos Nacionales` + importe neto formateado con `formatoARS`.
    - Cuando `alicuota_iva === 0`: `Exento de impuestos nacionales`.
  - Se preserva la estructura flex vertical para mantener el botón **`Agregar al carrito`** alineado en la base en todas las tarjetas.
- **Ficha de Producto (`ProductPurchasePanel` y `ProductoDetalle`):**
  - En el Buy Box, debajo del precio principal: `Precio sin Impuestos Nacionales: $...` (o `Exento de impuestos nacionales` si `0%`) en `text-xs text-slate-500`.
  - En la tabla `Información del producto`: fila **`IVA incluido`** (`21%`, `10,5%` o `Exento`).
- **Checkout (`frontend/src/app/checkout/page.tsx`):**
  - En el resumen de compra, debajo del subtotal de productos, línea informativa sutil con el **`Precio sin Impuestos Nacionales`** acumulado del carrito según las alícuotas de sus ítems.
- **Panel `/admin -> Inventario`:**
  - Selector **`Alícuota IVA`** (`h-9 text-sm`) con opciones `21% (General)`, `10,5% (Informática / Reducida)` y `0% (Exento)` (default `21%`) y vista previa en vivo `Precio sin Impuestos Nacionales: $...` cuando `precio > 0`.
  - Tooltip de **Importar Excel** actualizado indicando `alicuota_iva (21, 10.5, 0)` como columna opcional.
