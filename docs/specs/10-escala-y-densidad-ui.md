# 10 — Estándar Global de Escala y Densidad UI (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Especificación transversal de ergonomía visual, escala tipográfica responsiva y densidad de interfaz para `frontend/`.  
> **Separación de responsabilidades:** Define la escala y densidad global sin modificar `backend/` ni las especificaciones funcionales `01`–`08`. Complementa a [09-ui-ux-ficha-producto.md](./09-ui-ux-ficha-producto.md).  
> **Estado:** Implementada en `frontend/` (sin cambios en `backend/` ni en `01`–`08`).

---

## 1. Diagnóstico Inicial Relevado

- **Sin inflación artificial por CSS:** [frontend/src/app/globals.css](../../frontend/src/app/globals.css) y [frontend/src/app/layout.tsx](../../frontend/src/app/layout.tsx) no contienen reglas de `zoom`, `transform: scale()` ni sobrescritura de `font-size`.
- **Causas del efecto "zoomeado" en desktop:**
  1. Base raíz de `16px` aplicada a todas las medidas `rem` de Tailwind en escritorios amplios.
  2. Contenedores excesivamente anchos (`max-w-[1600px]` en Navbar y Catálogo; `max-w-7xl` en Ficha de Producto y `/admin`).
  3. Visor de galería en PDP sin tope vertical (`max-h`), creciendo por encima de `600px` en pantallas Full HD.
  4. Paddings y alturas holgadas en `/admin` (`p-6 lg:p-10`, filas `py-3 px-4`) y tarjetas de catálogo con solo 4 columnas sobre `1600px` más placeholder literal `[Imagen de Producto]`.

---

## 2. Estándar Global de Escala Raíz

1. **Escala raíz responsiva basada en `rem` ([frontend/src/app/globals.css](../../frontend/src/app/globals.css)):**
   - **Mobile y Tablet (`< 1024px`):** conserva `font-size: 16px` por defecto para legibilidad táctil y prevención de auto-zoom en iOS.
   - **Desktop (`>= 1024px`):** aplica:
     ```css
     @media (min-width: 1024px) {
       html {
         font-size: 14px;
       }
     }
     ```
   - **Prohibición estricta:** nunca utilizar `zoom` ni `transform: scale()` a nivel de documento o contenedor, ya que distorsionan cálculos de coordenadas (`getBoundingClientRect`), eventos de drag-and-drop (`@dnd-kit`), zoom de galería y nitidez de tipografía.

2. **Navbar compacto ([frontend/src/components/Navbar.tsx](../../frontend/src/components/Navbar.tsx)):**
   - Contenedor alineado a `max-w-6xl mx-auto px-4 lg:px-6`.
   - Altura compacta `h-14`, logotipo proporcionado (`text-xl`), enlaces en `text-sm` y buscador compacto (`h-9`).

---

## 3. Contenedores Acotados y Densidad por Vista

| Vista | Contenedor máximo | Estándar de densidad y layout |
| :--- | :--- | :--- |
| **Navbar** | `max-w-6xl` | Altura `h-14`, enlaces `text-sm` (**"Mis Compras"** en la tienda), buscador compacto (`h-9`), acceso a **Favoritos** (corazón + badge si `count > 0`) junto al carrito. |
| **Catálogo (`/`)** | `max-w-6xl` | Grilla `grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4`; tarjetas con `p-3`, imagen acotada (`aspect-square max-h-40`), botón circular compacto de favorito (`♡` / `♥`) en esquina superior derecha y placeholder vectorial SVG unificado (sin texto `[Imagen de Producto]`). |
| **Ficha de Producto (`/productos/[id]`)** | `max-w-5xl` | Hero 12 cols (`7/5`); galería con visor `max-h-[400px]` y `p-5 object-contain`; Buy Box `p-5 space-y-3.5` con botón de favorito junto al encabezado; pestañas con foco limpio (`focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40`); `Descripción` con `whitespace-pre-line`; `Información del producto` en tabla/lista `w-full` con etiquetas `sm:w-56` sin cortes sueltos; placeholder SVG unificado y botón de favorito en `RelatedProducts`. |
| **Favoritos (`/favoritos`)** | `max-w-6xl` | Grilla compacta idéntica al Catálogo (`2 / 3 / 4 / 5` cols, tarjetas `p-3`), precios y stock en vivo consultados desde `GET /api/productos?ver_todos=true` descartando IDs inexistentes/inactivos, acciones para quitar favorito, vaciar lista o agregar directo al carrito, y estado vacío con CTA hacia `/`. |
| **Mis Compras (`/mis-compras`, redirect desde `/mis-pedidos`)** | `max-w-6xl` | Nomenclatura orientada al cliente (**"Mis Compras"**) en Navbar, pantalla de seguimiento y botones de `pago-exitoso`, preservando `/mis-pedidos` como redirección permanente para no romper enlaces previos ni retornos de Mercado Pago. |
| **Panel Admin (`/admin`)** | `max-w-6xl` | Densidad tipo dashboard: paddings de tarjetas `p-4`, controles e inputs `h-9 text-sm`, filas de tablas `py-2 px-3 text-sm` en Inventario, Pedidos (mantiene denominación administrativa **"Pedidos"**), Categorías y Métricas, preservando intactas todas las operaciones y `AdminUndoContext` (`RN-17`). |

---

## 4. Criterios de Aceptación Verificables

1. En desktop (`>= 1024px`), `html` computa `font-size: 14px` y en mobile (`< 1024px`) mantiene `16px`, sin ningún uso de CSS `zoom` ni `transform: scale()` global.
2. El Navbar mide `h-14` (`3.5rem`) dentro de `max-w-6xl`.
3. El Catálogo usa `max-w-6xl` con grilla `2 / 3 / 4 / 5` columnas, tarjetas `p-3` y el mismo placeholder SVG limpio que la PDP y `RelatedProducts`.
4. La Ficha de Producto usa `max-w-5xl` (incluyendo `ProductDetailSkeleton`), galería acotada a `max-h-[400px]` (`p-5 object-contain`), Buy Box `p-5 space-y-3.5`, pestañas con `focus-visible` limpio, `Descripción` con `whitespace-pre-line` y tabla de `Información del producto` a ancho completo (`w-full`, etiquetas `sm:w-56`).
5. `/admin` usa `max-w-6xl`, tarjetas `p-4`, controles/inputs `h-9 text-sm` y filas `py-2 px-3 text-sm` sin alterar ninguna funcionalidad ni el flujo de Undo (`Ctrl+Z`), manteniendo la pestaña **"Pedidos"**.
6. **Favoritos (`CU-10`):** `FavoritesContext` persiste IDs en `localStorage` (`electrostore_favorites`) sin errores de hidratación SSR, el botón corazón (`♡` gris / `♥` rojo con `aria-label`) funciona en Catálogo, `RelatedProducts` y PDP sin disparar navegación accidental, el Navbar muestra badge numérico cuando `count > 0` y `/favoritos` exhibe precios/stock en vivo descartando productos inexistentes o inactivos.
7. **Nomenclatura "Mis Compras":** la tienda muestra **"Mis Compras"** en Navbar, historial de cliente y enlaces post-pago, y `/mis-pedidos` redirige automáticamente a `/mis-compras`.
8. `npm run build` y ESLint en `frontend/` finalizan sin errores.
