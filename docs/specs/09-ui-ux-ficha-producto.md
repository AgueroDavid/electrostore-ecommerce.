# 09 — Especificación UI/UX de la Ficha de Producto (PDP — ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de Interfaz y Experiencia de Usuario para la página de detalle de producto (*Product Detail Page — PDP*).  
> **Separación de responsabilidades:** Todos los lineamientos visuales, de layout, interacción y accesibilidad de la PDP residen exclusivamente en este documento, sin modificar `01`–`08` ni mezclar detalles de CSS en el modelo de dominio o casos de uso.  
> **Identidad visual:** Paleta **Navy oscuro** (`slate-900` / `slate-950`) + **azul primario** (`blue-600`), superficies blancas limpias sobre fondo claro (`bg-gray-50` / `border-slate-200`) y tipografía `Inter`.  
> **Trazabilidad funcional:** `CU-08` (Consultar Catálogo Público), `CU-01` (Procesar Compra y Checkout), `RN-01` (umbral de stock bajo `< 5`), `RN-02` (stock no negativo), `RN-03` (borrado lógico `activo`), `RN-11` (modalidades de envío), `RN-18` (comprobante PDF).  
> **Estado:** Implementada en `frontend/` (sin cambios en `backend/` ni en `01`–`08`). Módulos: [ProductoDetalle.tsx](../../frontend/src/components/ProductoDetalle.tsx), [ProductGallery.tsx](../../frontend/src/components/pdp/ProductGallery.tsx), [ProductPurchasePanel.tsx](../../frontend/src/components/pdp/ProductPurchasePanel.tsx), [ProductShippingEstimator.tsx](../../frontend/src/components/pdp/ProductShippingEstimator.tsx), [RelatedProducts.tsx](../../frontend/src/components/pdp/RelatedProducts.tsx), [ProductDetailSkeleton.tsx](../../frontend/src/components/pdp/ProductDetailSkeleton.tsx) y [ProductErrorState.tsx](../../frontend/src/components/pdp/ProductErrorState.tsx).

---

## 1. Diagnóstico y Compatibilidad con la API Actual

### 1.1 Problemas detectados en la vista original
1. **Navegación pobre:** enlace simple *"Volver al catálogo"* sin jerarquía contextual (`Inicio / Categoría / Producto`).
2. **Desequilibrio de columnas y hueco blanco:** la vista original colocaba categoría, título y precio debajo de la imagen en la columna izquierda y dejaba un gran hueco vertical vacío entre la descripción y el botón de compra a la derecha.
3. **Galería limitada:** sin contenedor cuadrado consistente, sin zoom interactivo ni vista ampliada, sin navegación por teclado y con texto literal crudo `[IMAGEN DEL PRODUCTO]` como fallback.
4. **Buy Box incompleto:** sin selector de cantidad acotado al stock (descontando lo ya presente en el carrito), sin distinción visual para stock bajo (`1..4`), sin botón *"Comprar ahora"*, sin bloque de medios de pago (Mercado Pago), sin estimador de envío ni *trust badges*.
5. **Sin descubrimiento ni estados de borde completos:** ausencia de pestañas/bloques estructurados debajo del pliegue, productos relacionados, *skeleton loader* de 2 columnas, `404` amigable dedicado y diferenciación de errores de red.

### 1.2 Veredicto explícito sobre el Backend (y `01`–`08`)
**Todo se resuelve 100 % con los endpoints públicos actuales, sin modificar `backend/` ni los documentos `01`–`08`:**

| Necesidad de la PDP | Endpoint actual reutilizado | Datos devueltos y uso |
| :--- | :--- | :--- |
| Ficha de producto | `GET /api/productos/{id}` | Devuelve `ProductoOut`: `id`, `nombre`, `precio`, `stock`, `activo`, `categoria`, `categoria_id`, `descripcion`, `imagenes: [{ id, url, orden }]`. Retorna `404` si no existe o está inactivo (`activo == False`); retorna `200` si está activo con `stock == 0` para mostrar estado `"Sin stock"` en enlaces directos. |
| Cotización de envío | `GET /api/envios/cotizar?cp_destino={cp}&peso=1000&valor={subtotal}` | Reutiliza el mismo endpoint de Andreani del checkout ([backend/app/andreani.py](../../backend/app/andreani.py)), retornando `proveedor` y `cotizacion` (`tarifaConIva`, `diasEntrega`). |
| Productos relacionados | `GET /api/productos?categoria_id={categoria_id}` *(fallback `?sort=newest` si `categoria_id == null`)* | Devuelve únicamente productos con `activo == True` y `stock > 0`. El frontend filtra `id !== producto.id` y toma hasta **4 ítems**. |

> **Nota defensiva en frontend:** las imágenes se ordenan explícitamente por `orden ASC` en el cliente (`[...imagenes].sort((a, b) => a.orden - b.orden)`), y `CartContext` soporta de forma retrocompatible agregar múltiples unidades y agregar sin abrir el drawer en *"Comprar ahora"*.

---

## 2. Arquitectura de Layout y Responsividad

### 2.1 Navegación Superior (Breadcrumbs + Back Mobile)
- **Desktop y Tablet (`sm+`):** Breadcrumbs navegables `Inicio / {Categoría} / {Producto}`:
  - `Inicio` → `/`
  - `{Categoría}` → `/?categoria_id={categoria_id}` (cuando `categoria_id !== null`; texto plano si es `"General"`)
  - `{Producto}` → truncado con elipsis (`aria-current="page"`).
- **Mobile (`< sm`):** Botón compacto y accesible **"← Volver"** (vuelve al historial o a `/` / categoría) acompañado de la ruta abreviada sin desbordes horizontales.

### 2.2 Layout Hero 2 Columnas (`grid` 12 cols: 7 izquierda / 5 derecha en desktop)
Contenedor principal `max-w-7xl mx-auto px-4 sm:px-6 lg:px-8` con paleta Navy oscuro (`slate-900`) + azul primario (`blue-600`) y apilado vertical (`grid-cols-1`) en mobile:

#### Columna Izquierda (`lg:col-span-7`) — Galería Exclusivamente
- **Contenedor principal `aspect-square`** sobre fondo suave (`bg-white` / `bg-slate-50`) con borde sutil (`border-slate-200`) y esquinas redondeadas (`rounded-2xl`), mostrando la imagen activa con `object-contain` para no recortar ni deformar proporciones.
- **Soporte multi-imagen (`ImagenProducto`):**
  - Tira de miniaturas verticales a la izquierda en desktop (`lg:w-20`) y tira horizontal debajo en mobile/tablet, ordenadas por `orden ASC`.
  - Miniaturas clicables y navegables por teclado (`ArrowLeft` / `ArrowRight`, `role="tablist"` / `aria-selected`), más flechas anterior/siguiente, contador (`1 / N`) y *swipe* táctil en mobile.
- **Zoom suave:**
  - Hover zoom progresivo siguiendo el cursor en desktop.
  - Clic sobre la imagen principal abre modal **Lightbox** ampliado navegable por flechas y cerrable con `Escape` o botón de cierre.
- **Fallback visual limpio:**
  - Si `imagenes` está vacío o alguna URL falla (`onError`), se renderiza un contenedor con **ícono vectorial SVG** y estética limpia de marca, **sin mostrar nunca texto literal crudo como `[IMAGEN DEL PRODUCTO]`**.

#### Columna Derecha (`lg:col-span-5`) — Buy Box (`sticky` en desktop)
Tarjeta blanca (`bg-white rounded-2xl border border-slate-200 shadow-sm p-6`) con posicionamiento `lg:sticky lg:top-24 self-start`, respetando este orden estricto:

1. **Badge de categoría** (discreto en azul/navy) + **Título `<h1>` alineado a la izquierda** (`text-slate-900`, negrita, sin centrado forzado).
2. **Precio destacado** formateado en pesos argentinos (`formatoARS`) + subtítulo de subtotal si `cantidad > 1`.
3. **Subtítulo / bloque de pago seguro con Mercado Pago** (tarjetas de crédito, débito y dinero en cuenta; sin inventar cuotas que no existan en backend).
4. **Indicador dinámico de stock** alineado al umbral oficial del sistema (`RN-01` / `RN-02`):
   - `stock >= 5`: badge **verde** — *"Disponible"* (`{stock} unidades disponibles`).
   - `1 <= stock <= 4`: badge **ámbar** — *"¡Últimas {stock} unidades!"* (o *"¡Última unidad!"* si `stock === 1`).
   - `stock === 0`: badge **rojo** — *"Sin stock"* (`Producto temporalmente agotado`).
   - Si ya existen unidades de este producto en el carrito, se informa (`Ya tenés X en tu carrito`) y el tope agregable se acota a `stockRestante = Math.max(0, stock - cantidadEnCarrito)`.
5. **Selector de cantidad `- 1 +`:** acotado estrictamente a `[1, stockRestante]` (deshabilitado en `stock === 0` o cuando el carrito ya alcanzó el máximo disponible), con `aria-label` claros.
6. **Jerarquía de CTAs:**
   - **CTA Primario — "Agregar al carrito"** (botón relleno en **azul primario `blue-600`** / hover `blue-700`): agrega `cantidad` respetando el stock disponible, muestra feedback visual inmediato (`✓ ¡Agregado al carrito!` + `toast.success`) y abre `CartPanel`. Deshabilitado cuando `stockRestante === 0`.
   - **CTA Secundario — "Comprar ahora"** (botón contorno/navy `border-slate-900` o `bg-slate-900` secundario sobrio frente al CTA azul primario): agrega `cantidad` seleccionada (si `stockRestante > 0`, sin abrir el drawer) y redirige inmediatamente a `/checkout`. Deshabilitado si `stock === 0`.
7. **Envío y confianza dentro del Buy Box:**
   - **Mini-calculador de envío por código postal** (4 dígitos) reutilizando `GET /api/envios/cotizar` (muestra tarifa Andreani con `formatoARS` y días hábiles estimados) + aviso permanente de **Retiro en local: Gratis**.
   - **2–3 *trust badges* discretos:**
     1. *Pago seguro con Mercado Pago*
     2. *Comprobante de compra descargable en PDF*
     3. *Envío a todo el país con Andreani o retiro en local*

### 2.3 Sección Inferior a Ancho Completo (Debajo del Pliegue)
- **Tarjeta dedicada de Descripción e Información del producto** (`bg-white rounded-2xl border border-slate-200 shadow-sm`), eliminando por completo el hueco blanco vertical del diseño anterior.
- **Pestañas limpias e interactivas** (`role="tablist"`, accesibles por teclado, con indicador activo en azul/navy):
  - **Pestaña `"Descripción"`:** muestra el detalle del producto formateado en párrafos y listas automáticas si incluye viñetas (`-`, `*`, `•`), o un mensaje limpio si no posee descripción.
  - **Pestaña `"Información del producto"`:** tabla/lista clave-valor limpia con los atributos reales disponibles: **Categoría**, **Código / ID** (`#{id}`), **Disponibilidad** (estado y unidades) y **Modalidades de entrega** (`Envío a domicilio Andreani / Retiro en local`).

### 2.4 Productos Relacionados
- Grilla responsiva de hasta **4 productos activos con stock `> 0`** de la misma categoría (`grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5`), excluyendo el producto actual (con fallback a últimos ingresos si el producto pertenece a `"General"`).
- Cada tarjeta incluye imagen `aspect-square` con fallback SVG limpio ante error/ausencia, categoría, nombre (2 líneas), precio formateado (`formatoARS`) y enlace a `/productos/{id}`.
- Si no existen otros productos disponibles o falla la carga secundaria, la sección se oculta limpiamente sin bloquear la ficha.

### 2.5 Barra Fija Inferior en Mobile (`< 1024px`)
- Barra fija al pie (`fixed bottom-0 inset-x-0 z-30 lg:hidden bg-white/95 backdrop-blur border-t border-slate-200 shadow-lg`) mostrando **precio** (ajustado a cantidad) + **CTA primario "Agregar al carrito"** (o `"Sin stock"` deshabilitado).
- El contenedor principal incluye `pb-28 lg:pb-12` para no ocultar el pie de página ni los últimos elementos en mobile.

---

## 3. Estados Completos de la Vista

| Estado | Especificación |
| :--- | :--- |
| **Carga (*Skeleton Loader*)** | `frontend/src/app/productos/[id]/loading.tsx` replica fielmente la estructura de breadcrumbs + **2 columnas (7/5)** (miniaturas + visor cuadrado a la izquierda; Buy Box completo a la derecha) + tarjeta inferior de pestañas + 4 tarjetas de relacionados. |
| **404 amigable (inexistente o inactivo)** | `frontend/src/app/productos/[id]/not-found.tsx`, invocado exclusivamente cuando el ID no es numérico o `GET /api/productos/{id}` devuelve `404` (`activo == False` o inexistente): ícono limpio, mensaje amigable y CTA **"Explorar el catálogo"** hacia `/`. |
| **Error de red / servidor (`5xx`)** | Diferenciado explícitamente del `404`: renderiza una pantalla amigable de error temporal con botón **"Reintentar"** (`router.refresh()`) y enlace **"Volver al catálogo"**. |
| **Feedback de interacción** | Al pulsar **"Agregar al carrito"**: confirmación visual en el botón (`✓ ¡Agregado al carrito!`), toast `sonner`, actualización inmediata de `stockRestante` y apertura de `CartPanel`. Al intentar superar el stock disponible: `toast.warning` explicativo. |

---

## 4. Criterios de Aceptación Verificables

1. **Breadcrumbs y mobile back:** Desktop muestra `Inicio / {Categoría} / {Producto}` con enlace funcional a `/?categoria_id={id}`; mobile incluye botón atrás accesible sin desbordes.
2. **Hero 7/5 y paleta ElectroStore:** Desktop muestra galería exclusiva en `7/12` y Buy Box *sticky* en `5/12` con paleta Navy (`slate-900`) + azul primario (`blue-600`); mobile apila verticalmente con barra fija inferior (precio + **"Agregar al carrito"**).
3. **Galería robusta:** `aspect-square`, orden `orden ASC`, miniaturas navegables por clic y teclado (`ArrowLeft`/`ArrowRight`), zoom hover + lightbox cerrable con `Escape` y fallback SVG limpio (cero texto literal `[IMAGEN DEL PRODUCTO]`).
4. **Stock y cantidad (`RN-01` / `RN-02`):** `>= 5` verde *"Disponible"*, `1..4` ámbar *"¡Últimas X unidades!"*, `0` rojo *"Sin stock"* con compra deshabilitada; selector `- 1 +` acotado a `stock - cantidadEnCarrito`.
5. **CTAs:** **"Agregar al carrito"** es el CTA primario (azul `blue-600`, feedback + toast + `CartPanel`); **"Comprar ahora"** es el CTA secundario (agrega sin abrir drawer y navega a `/checkout`).
6. **Envío y confianza:** Estimador de CP reutiliza `GET /api/envios/cotizar` (Andreani) + aviso de retiro gratis en local + 3 *trust badges* discretos dentro del Buy Box.
7. **Sección inferior sin huecos:** Tarjeta a ancho completo debajo del pliegue con pestañas **"Descripción"** e **"Información del producto"** (categoría, código/ID, disponibilidad, entrega).
8. **Relacionados y estados:** Hasta 4 productos activos relacionados; *skeleton loader* de 2 columnas (`loading.tsx`), `404` amigable (`not-found.tsx`) y estado de error de red diferenciable.
9. **Cero impacto en backend y `01`–`08`:** Ningún endpoint de `backend/` ni especificación `01`–`08` se altera; `npm run build` y ESLint pasan sin errores.
