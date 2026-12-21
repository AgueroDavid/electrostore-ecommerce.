# 15 — Compartir Producto en Redes y Metadatos Open Graph (PDP)

> **Metodología:** Spec-Driven Development (SDD) — Especificación funcional, de accesibilidad y de metadatos sociales para el menú flotante de compartir en la Ficha de Producto (PDP).  
> **Compatibilidad:** Respeta el layout de [09-ui-ux-ficha-producto.md](./09-ui-ux-ficha-producto.md), la escala compacta de [10-escala-y-densidad-ui.md](./10-escala-y-densidad-ui.md) y la resolución centralizada de URLs de imagen (`resolveImageUrl`).

---

## 1. Componente `ProductShareMenu` (Ubicación y Estilo)

Componente [frontend/src/components/pdp/ProductShareMenu.tsx](../../frontend/src/components/pdp/ProductShareMenu.tsx) ubicado en la esquina superior derecha del visor principal de [ProductGallery.tsx](../../frontend/src/components/pdp/ProductGallery.tsx) (`absolute top-3 right-3 z-20`), aislado de los eventos de zoom y lightbox de la imagen:

- **Disparador:** botón cuadrado compacto (`w-9 h-9 rounded-lg border border-slate-200 bg-white/95 shadow-sm hover:border-slate-300 text-slate-700`) con ícono SVG de 3 nodos conectados, `title="Compartir producto"`, `aria-label="Compartir producto"` y `aria-expanded`.
- **Popover:** menú desplegable compacto (`rounded-xl border border-slate-100 bg-white shadow-lg py-1.5 min-w-[165px] z-20`, `role="menu"`) alineado debajo del botón con **3 opciones** e íconos SVG minimalistas:
  1. **WhatsApp:** enlace externo (`target="_blank" rel="noopener noreferrer"`) hacia `https://wa.me/?text=...` con el mensaje `Mirá este producto en ElectroStore: {nombre} ({precioFormateado}) {url}`.
  2. **Telegram:** enlace externo (`target="_blank" rel="noopener noreferrer"`) hacia `https://t.me/share/url?url=...&text=...` con la URL del producto y el texto `Mirá este producto en ElectroStore: {nombre} ({precioFormateado})`.
  3. **Copiar link:** copia `window.location.href` usando `navigator.clipboard.writeText` (con fallback seguro vía `<textarea>` temporal + `execCommand('copy')` si el navegador restringe Clipboard API) y muestra feedback inmediato **`¡Link copiado!`** en verde (`text-emerald-600`) con ícono de tilde durante 2 segundos antes de restaurarse.

---

## 2. Accesibilidad e Hidratación SSR

- **Cierre automático:** el popover se cierra al hacer clic fuera del componente (`mousedown` en `document`) o al presionar la tecla `Escape`.
- **Atributos ARIA:** `aria-expanded`, `aria-haspopup="menu"`, `aria-label="Compartir producto"`, `role="menu"` y `role="menuitem"`.
- **Sin errores de hidratación en Next.js:** `window.location.href` solo se lee dentro de `useEffect` y handlers de clic en el cliente, nunca durante el renderizado inicial en servidor.
- **Convivencia visual:** no interfiere con el zoom al hover, el lightbox al clic ni los indicadores de galería (`1 / N`, flechas o miniaturas).

---

## 3. Metadatos Open Graph y Twitter Cards (`generateMetadata`)

En [frontend/src/app/productos/[id]/page.tsx](../../frontend/src/app/productos/[id]/page.tsx) (Server Component que renderiza `ProductoDetalle`), `generateMetadata({ params })` consulta `GET ${API_URL}/api/productos/${id}` dentro de un `try/catch` con fallback seguro y genera:

| Metadato | Valor emitido |
| :--- | :--- |
| **`title`** | `{producto.nombre} \| ElectroStore` |
| **`description`** | Precio formateado en ARS + extracto de la descripción (o texto por defecto). |
| **`openGraph.title`** | `{producto.nombre} — {formatoARS(producto.precio)} \| ElectroStore` |
| **`openGraph.description`** | Precio en ARS y resumen comercial para vista previa en WhatsApp / Telegram. |
| **`openGraph.type`** | `"website"` |
| **`openGraph.images`** | Primera imagen del producto ordenada por `orden` (o `imagen_url`) resuelta como URL absoluta mediante `resolveImageUrl`. |
| **`twitter.card`** | `"summary_large_image"` (con `title`, `description` e `images` sincronizados). |
