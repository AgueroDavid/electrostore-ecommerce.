# 09 — Especificación UI/UX de la Ficha de Producto (PDP — ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación de Interfaz y Experiencia de Usuario para la página de detalle de producto (*Product Detail Page — PDP*).  
> **Identidad visual y escala:** Paleta **Navy oscuro** (`slate-900` / `slate-950`) + **azul primario** (`blue-600`), superficies blancas limpias sobre fondo claro (`bg-gray-50` / `border-slate-200`), tipografía `Inter` y escala compacta de [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md) (`html { font-size: 14px }` en desktop `>= 1024px`, contenedor `max-w-5xl`).  
> **Trazabilidad funcional y specs relacionadas:** `CU-08` (Consultar Catálogo y Compartir), `CU-01` (Checkout), `CU-10` (Favoritos), `RN-01` (stock bajo `< 5`), `RN-02` (stock no negativo), `RN-03` (borrado lógico `activo`), `RN-11` (envíos), `RN-18` (comprobante PDF), `RN-19` (Ley 27.743 / ARS), `RN-20` (galería `0..6` e índice `0` principal), `RN-21` (cuotas/marca/envío gratis), `RN-22` (especificaciones agrupadas y fallback Descripción), más [11-filtros-y-cuotas-catalogo.md](./11-filtros-y-cuotas-catalogo.md), [13-precio-sin-impuestos-nacionales.md](./13-precio-sin-impuestos-nacionales.md), [14-especificaciones-tecnicas-pdp.md](./14-especificaciones-tecnicas-pdp.md) y [15-compartir-producto-redes.md](./15-compartir-producto-redes.md).  
> **Estado:** Implementada en `frontend/`. Módulos reales: [page.tsx](../../frontend/src/app/productos/[id]/page.tsx) (SSR + `generateMetadata`), [ProductoDetalle.tsx](../../frontend/src/components/ProductoDetalle.tsx), [ProductGallery.tsx](../../frontend/src/components/pdp/ProductGallery.tsx), [ProductShareMenu.tsx](../../frontend/src/components/pdp/ProductShareMenu.tsx), [ProductSpecsAccordion.tsx](../../frontend/src/components/pdp/ProductSpecsAccordion.tsx), [ProductTechSpecs.tsx](../../frontend/src/components/pdp/ProductTechSpecs.tsx), [ProductPurchasePanel.tsx](../../frontend/src/components/pdp/ProductPurchasePanel.tsx), [ProductShippingEstimator.tsx](../../frontend/src/components/pdp/ProductShippingEstimator.tsx), [RelatedProducts.tsx](../../frontend/src/components/pdp/RelatedProducts.tsx), [ProductDetailSkeleton.tsx](../../frontend/src/components/pdp/ProductDetailSkeleton.tsx) y [ProductErrorState.tsx](../../frontend/src/components/pdp/ProductErrorState.tsx).

---

## 1. Contrato de Datos y Metadatos SSR (Open Graph)

La ruta [frontend/src/app/productos/[id]/page.tsx](../../frontend/src/app/productos/[id]/page.tsx) es un **Server Component** que resuelve tanto los metadatos sociales (`generateMetadata`) como la carga inicial del producto (`cache: 'no-store'`):

| Necesidad de la PDP | Endpoint / Recurso | Datos devueltos y uso |
| :--- | :--- | :--- |
| Ficha de producto y SSR Open Graph | `GET /api/productos/{id}` | Devuelve `ProductoOut`: `id`, `nombre`, `precio`, `alicuota_iva`, `precio_sin_impuestos`, `stock`, `activo`, `categoria`, `categoria_id`, `marca`, `envio_gratis`, `cuotas_sin_interes`, `descripcion`, `especificaciones_tecnicas`, `imagenes: [{ id, url, orden }]` (`0..6`). Retorna `404` si no existe o está inactivo (`activo == False`); retorna `200` si está activo con `stock == 0` para mostrar `"Sin stock"` en enlaces directos. |
| Metadatos Open Graph / Twitter | `generateMetadata({ params })` en [page.tsx](../../frontend/src/app/productos/[id]/page.tsx) | Emite `og:title` (`{nombre} — {formatoARS(precio)} \| ElectroStore`), `og:description`, `og:type=website`, `og:image` (imagen principal `orden == 0` resuelta a URL absoluta vía `resolveImageUrl`) y `twitter:card=summary_large_image` para vistas previas en WhatsApp y Telegram. |
| Cotización de envío | `GET /api/envios/cotizar?cp_destino={cp}&peso=1000&valor={subtotal}` | Reutiliza el endpoint de Andreani ([backend/app/andreani.py](../../backend/app/andreani.py)), retornando `proveedor` y `cotizacion` (`tarifaConIva`, `diasEntrega`). |
| Productos relacionados | `GET /api/productos?categoria_id={categoria_id}` *(fallback `?sort=newest` si `categoria_id == null`)* | Devuelve productos con `activo == True` y `stock > 0`. El frontend excluye `id !== producto.id` y exhibe hasta **4 ítems**. |

> **Resolución híbrida de imágenes:** Todos los componentes de la PDP utilizan `resolveImageUrl` ([frontend/src/lib/config.ts](../../frontend/src/lib/config.ts)) —que preserva intactas URLs `http://`/`https://`/`data:`/`blob:` y antepone `API_URL` solo a `/static/images/*`— junto con `referrerPolicy="no-referrer"` para compatibilidad con CDNs externos y ordenamiento defensivo `[...imagenes].sort((a, b) => a.orden - b.orden)`.

---

## 2. Arquitectura de Layout y Responsividad

### 2.1 Navegación Superior (Breadcrumbs + Back Mobile)
- **Desktop y Tablet (`sm+`):** Breadcrumbs navegables `Inicio / {Categoría} / {Producto}`:
  - `Inicio` → `/`
  - `{Categoría}` → `/?categoria_id={categoria_id}` (o `/?categoria=general` cuando `categoria_id === null`, consistente con `RN-16`)
  - `{Producto}` → truncado con elipsis (`aria-current="page"`).
- **Mobile (`< sm`):** Botón compacto y accesible **"← Volver"** (`router.back()` o redirección a la categoría) acompañado de la ruta abreviada sin desbordes horizontales.

### 2.2 Layout Principal 2 Columnas (`max-w-5xl`, `grid-cols-1 lg:grid-cols-12 gap-6 items-start`)
Contenedor principal `max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-5 lg:py-7 pb-24 lg:pb-10` con paleta Navy oscuro (`slate-900`) + azul primario (`blue-600`). En desktop, la columna izquierda (`lg:col-span-7`) aloja **Galería + Acordeones de Especificaciones y Descripción**, y la columna derecha (`lg:col-span-5 lg:sticky lg:top-24`) aloja la **Tarjeta de Compra (*Buy Box*) sticky**, eliminando huecos blancos verticales y evitando pestañas duplicadas en la parte inferior.

---

#### Columna Izquierda (`lg:col-span-7`) — Galería Multi-Imagen + Acordeones de Detalle

##### A. Galería Interactiva y Botón de Compartir (`ProductGallery` + `ProductShareMenu`)
- **Visor principal:** tarjeta blanca `rounded-2xl border border-slate-200 shadow-sm`, altura controlada `h-[340px] sm:h-[420px] lg:h-[460px] w-full flex items-center justify-center bg-white p-2 overflow-hidden`, imagen con `w-full h-full object-contain`.
- **Botón flotante de compartir (`ProductShareMenu`):** ubicado en la esquina superior derecha del visor (`absolute top-3 right-3 z-20`), aislado de los eventos de zoom y lightbox (`stopPropagation`). Abre un popover compacto con 3 opciones:
  1. **WhatsApp** (`https://wa.me/?text=...` con nombre, precio ARS y enlace).
  2. **Telegram** (`https://t.me/share/url?url=...&text=...`).
  3. **Copiar link** (Clipboard API + fallback `<textarea>`, feedback verde **`¡Link copiado!`** por 2 s).
  - Accesibilidad: cierre con clic fuera o tecla `Escape`, `aria-expanded`, `role="menu"` / `role="menuitem"`, sin errores de hidratación SSR (ver [15-compartir-producto-redes.md](./15-compartir-producto-redes.md)).
- **Zoom suave y Lightbox:**
  - Hover zoom progresivo en desktop (`lg:scale-[1.75]` siguiendo el cursor) + etiqueta discreta *"Clic para ampliar"*.
  - Clic sobre la imagen principal abre modal **Lightbox** ampliado navegable con flechas (`ArrowLeft`/`ArrowRight`), *swipe* táctil y cerrable con `Escape` o botón de cierre.
- **Tira horizontal de miniaturas (`0..6` imágenes):**
  - Ubicada fija debajo del visor (`mt-3 flex items-center justify-center gap-3`), con botones cuadrados amplios **`w-20 h-20 sm:w-24 sm:h-24 shrink-0 rounded-xl bg-white p-1`** y `w-full h-full object-contain`.
  - Flechas `<` y `>` laterales en la tira solo cuando hay más de 5 imágenes (`total > 5`); el visor superior conserva sus flechas laterales y el contador `1 / N` siempre que `total > 1`.
  - Navegable por teclado (`ArrowLeft` / `ArrowRight`, `role="tablist"` / `aria-selected`).
- **Fallback visual unificado:** si `imagenes` está vacío o alguna URL falla (`onError`), se renderiza `ProductImagePlaceholder` con ícono SVG limpio de marca (nunca texto literal crudo).

##### B. Especificaciones Destacadas y Acordeones Desplegables (`ProductSpecsAccordion` — `mt-6` debajo de la galería)
Reemplaza las antiguas pestañas a ancho completo mediante 3 secciones apiladas separadas por divisores finos (`divide-y divide-slate-200 border-t border-b border-slate-200`), accesibles con `aria-expanded` / `aria-controls` / `role="region"`:

1. **Especificaciones técnicas** *(solo visible si el producto tiene grupos/ítems válidos en `especificaciones_tecnicas`; **abierto por defecto**)*:
   - Grilla **`grid grid-cols-2 sm:grid-cols-3 gap-3 pb-5`** con hasta **6 tarjetas destacadas** extraídas automáticamente de `especificaciones_tecnicas` (deduplicadas y priorizando atributos técnicos concretos sobre `Marca`/`Modelo`/`Línea`/`Fabricante` cuando hay más de 6 ítems).
   - Cada tarjeta (`rounded-xl border border-slate-200 bg-white px-3 py-4 text-center shadow-2xs`) muestra un **ícono SVG contextual** (Bluetooth, Pantalla/Hz, CPU/Núcleos, Memoria/Almacenamiento, Potencia/Batería, Conectividad/Puertos o información general), el nombre del atributo en gris (`text-xs text-slate-500`) y el **valor destacado en azul (`text-sm font-bold text-blue-600`)**.
2. **Características generales** *(solo visible si hay `especificaciones_tecnicas`; **cerrado por defecto**)*:
   - Al expandirse despliega dentro de una tarjeta blanca la tabla agrupada completa mediante [ProductTechSpecs.tsx](../../frontend/src/components/pdp/ProductTechSpecs.tsx) (`ocultarTitulo`), con encabezado centrado (`Marca`, `Nombre`, `Artículo: #{id}`) y filas agrupadas con *zebra striping* (ver [14-especificaciones-tecnicas-pdp.md](./14-especificaciones-tecnicas-pdp.md)).
3. **Descripción** *(siempre visible; **cerrado por defecto** cuando hay especificaciones cargadas y **abierto automáticamente por defecto como fallback** cuando `especificaciones_tecnicas` está vacío — `RN-22`)*:
   - Renderiza el texto respetando saltos de línea (`whitespace-pre-line`) y convirtiendo líneas con viñetas (`-`, `*`, `•`) en listas `<ul>`.
   - Si la descripción es breve (`< 180` caracteres), añade un bloque compacto de 3 mini-tarjetas informativas (**Marca**, **Categoría** y **Garantía e IVA**).

---

#### Columna Derecha (`lg:col-span-5`) — Buy Box (`lg:sticky lg:top-24`)
Tarjeta blanca (`bg-white rounded-2xl border border-slate-200 shadow-sm p-5`) con posicionamiento *sticky* en desktop que acompaña la lectura de la galería y los acordeones:

1. **Cabecera superior:** badge de categoría (`General` si `categoria_id === null`) + botón de **Favoritos** (`FavoritesContext`, corazón interactivo con `aria-pressed`) + **Título `<h1>`** alineado a la izquierda (`text-slate-900`, negrita).
2. **Bloque de precio y transparencia fiscal (Ley 27.743):**
   - **Precio destacado** formateado en pesos argentinos (`formatoARS`) + subtítulo de subtotal si `cantidad > 1`.
   - **Leyenda fiscal secundaria** (`text-[11px] text-slate-400`): `Precio sin Impuestos Nacionales: {formatoARS(precio_sin_impuestos)}` (o `Exento de impuestos nacionales` si `alicuota_iva === 0`).
3. **Financiación y envío destacado:**
   - Si `cuotas_sin_interes > 0`: línea destacada **`Hasta {cuotas} cuotas sin interés de {formatoARS(montoCuota)}`**.
   - Si `envio_gratis === true`: badge verde de **Envío gratis**.
   - Bloque informativo de pago seguro con **Mercado Pago** (tarjetas de crédito, débito y dinero en cuenta).
4. **Indicador dinámico de stock** alineado al umbral oficial (`RN-01` / `RN-02`):
   - `stock >= 5`: badge **verde** — *"Disponible"* (`{stock} unidades disponibles`).
   - `1 <= stock <= 4`: badge **ámbar** — *"¡Últimas {stock} unidades!"* (o *"¡Última unidad!"* si `stock === 1`).
   - `stock === 0`: badge **rojo** — *"Sin stock"* (`Producto temporalmente agotado`).
   - Informa unidades ya presentes en carrito (`Ya tenés X en tu carrito`) y acota el tope agregable a `stockRestante = Math.max(0, stock - cantidadEnCarrito)`.
5. **Selector de cantidad `- 1 +`:** acotado estrictamente a `[1, stockRestante]` (deshabilitado si `stockRestante === 0`), con `aria-label` claros.
6. **Jerarquía de CTAs:**
   - **CTA Primario — "Agregar al carrito"** (`bg-blue-600 hover:bg-blue-700`): agrega `cantidad` respetando stock, muestra confirmación (`✓ ¡Agregado al carrito!` + `toast.success`) y abre `CartPanel`. Deshabilitado cuando `stockRestante === 0`.
   - **CTA Secundario — "Comprar ahora"** (estilo navy sobrio): agrega `cantidad` (sin abrir drawer si `stockRestante > 0`) y navega a `/checkout`. Deshabilitado si `stock === 0`.
7. **Estimador de envío y confianza dentro del Buy Box:**
   - **`ProductShippingEstimator`:** consulta `GET /api/envios/cotizar` con código postal de 4 dígitos (muestra tarifa Andreani con `formatoARS` y días hábiles estimados) + aviso permanente de **Retiro en local: Gratis**.
   - **Trust badges:** *Pago seguro con Mercado Pago*, *Comprobante de compra descargable en PDF* y *Envío a todo el país con Andreani o retiro en local*.

---

### 2.3 Productos Relacionados (`RelatedProducts`)
- Grilla responsiva debajo del bloque principal de hasta **4 productos activos con stock `> 0`** de la misma categoría (o últimos ingresos si pertenece a `"General"`), excluyendo el producto actual.
- Cada tarjeta incluye imagen `aspect-square` con `resolveImageUrl` + fallback `ProductImagePlaceholder`, botón de **Favoritos**, badge de **Envío gratis** (si aplica), categoría, nombre (2 líneas), precio `formatoARS`, línea compacta **`Precio sin Impuestos Nacionales`** (sin truncamiento) y recuadro de cuotas sin interés en una línea (si aplica).
- Si no existen productos relacionados o falla la petición secundaria, la sección se oculta limpiamente sin afectar la ficha.

### 2.4 Barra Fija Inferior en Mobile (`< 1024px`)
- Barra fija al pie (`fixed bottom-0 inset-x-0 z-30 lg:hidden bg-white/95 backdrop-blur border-t border-slate-200 shadow-lg`) con **precio** (ajustado a cantidad) + **CTA primario "Agregar al carrito"** (o `"Sin stock"` deshabilitado).
- El contenedor principal incluye `pb-24 lg:pb-10` para evitar superposición en mobile.

---

## 3. Estados Completos de la Vista

| Estado | Especificación |
| :--- | :--- |
| **Carga (*Skeleton Loader*)** | [frontend/src/app/productos/[id]/loading.tsx](../../frontend/src/app/productos/[id]/loading.tsx) (`ProductDetailSkeleton`) replica la estructura de breadcrumbs + 2 columnas (7/5) + acordeones + 4 tarjetas de relacionados dentro de `max-w-5xl`. |
| **404 amigable (inexistente o inactivo)** | [frontend/src/app/productos/[id]/not-found.tsx](../../frontend/src/app/productos/[id]/not-found.tsx), invocado si el ID no es numérico o `GET /api/productos/{id}` devuelve `404` (`activo == False` o inexistente): ícono limpio, mensaje amigable y CTA **"Explorar el catálogo"** hacia `/`. |
| **Error de red / servidor (`5xx`)** | [ProductErrorState.tsx](../../frontend/src/components/pdp/ProductErrorState.tsx): diferenciado explícitamente del `404`, ofrece **"Reintentar"** (`router.refresh()`) y **"Volver al catálogo"**. |
| **Feedback de interacción** | Al pulsar **"Agregar al carrito"**: feedback en botón (`✓ ¡Agregado al carrito!`), toast `sonner`, actualización de `stockRestante` y apertura de `CartPanel`. Al compartir con **"Copiar link"**: feedback verde **`¡Link copiado!`** por 2 segundos. |

---

## 4. Criterios de Aceptación Verificables

1. **Breadcrumbs y mobile back:** Desktop muestra `Inicio / {Categoría} / {Producto}` con enlace funcional a `/?categoria_id={id}` o `/?categoria=general`; mobile incluye botón atrás accesible sin desbordes.
2. **Layout 7/5 (`max-w-5xl`) y Buy Box *sticky*:** Columna izquierda (`7/12`) contiene `ProductGallery` + `ProductSpecsAccordion` sin pestañas duplicadas al pie; columna derecha (`5/12`) mantiene `ProductPurchasePanel` *sticky* (`lg:sticky lg:top-24`); mobile apila verticalmente con barra fija inferior.
3. **Galería multi-imagen (`0..6`) y compartir:** Soporta URLs externas y locales vía `resolveImageUrl` (`referrerPolicy="no-referrer"`), miniaturas horizontales amplias (`w-20 h-20 sm:w-24 sm:h-24`, flechas `<`/`>` solo si `total > 5`), zoom hover + lightbox cerrable con `Escape`, fallback SVG limpio y botón flotante `ProductShareMenu` (WhatsApp, Telegram, Copiar link) aislado de los clics del visor.
4. **Open Graph SSR:** `generateMetadata` emite `og:title`, `og:description`, `og:image` (imagen índice `0` absoluta) y `twitter:card=summary_large_image` para vistas previas sociales.
5. **Acordeones y fallback (`RN-22`):** Con especificaciones cargadas se muestra abierto **Especificaciones técnicas** (hasta 6 tarjetas con ícono y valor azul `text-blue-600`) y cerrados **Características generales** (`ProductTechSpecs`) y **Descripción**; sin especificaciones cargadas, **Descripción** inicia abierta automáticamente.
6. **Precio, Ley 27.743, cuotas y stock (`RN-01`, `RN-02`, `RN-19`, `RN-21`):** Muestra `formatoARS`, leyenda `Precio sin Impuestos Nacionales`, cuotas sin interés si `> 0`, badge `Envío gratis` si aplica, badges dinámicos de stock (`>= 5` verde, `1..4` ámbar, `0` rojo) y selector `- 1 +` acotado a `stock - cantidadEnCarrito`.
7. **Envío, favoritos y relacionados:** `ProductShippingEstimator` consulta `GET /api/envios/cotizar` + aviso de retiro gratis; botón de favoritos sincronizado con `FavoritesContext`; hasta 4 relacionados activos con stock `> 0`.
8. **Estados y compilación:** `loading.tsx`, `not-found.tsx` y `ProductErrorState.tsx` diferenciados; `npm run build` pasa limpio sin errores de hidratación ni ESLint.
