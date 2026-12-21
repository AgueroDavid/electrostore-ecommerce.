'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import CartPanel from '@/components/CartPanel';
import ProductGallery from '@/components/pdp/ProductGallery';
import ProductPurchasePanel from '@/components/pdp/ProductPurchasePanel';
import ProductSpecsAccordion from '@/components/pdp/ProductSpecsAccordion';
import RelatedProducts from '@/components/pdp/RelatedProducts';
import type { Producto } from '@/types';

interface ProductoDetalleProps {
  producto: Producto;
}

export default function ProductoDetalle({ producto }: ProductoDetalleProps) {
  const router = useRouter();

  const categoriaNombre = producto.categoria || 'General';
  const categoriaHref =
    producto.categoria_id !== null
      ? `/?categoria_id=${producto.categoria_id}`
      : '/?categoria=general';

  const handleVolverMobile = () => {
    if (typeof window !== 'undefined' && window.history.length > 1) {
      router.back();
      return;
    }
    router.push(categoriaHref);
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-5 lg:py-7 pb-24 lg:pb-10">
      {/* Navegación superior: botón atrás accesible en mobile + breadcrumbs */}
      <div className="mb-6 flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={handleVolverMobile}
          aria-label="Volver a la página anterior"
          className="sm:hidden inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-xs shrink-0"
        >
          <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
          </svg>
          Volver
        </button>

        <nav aria-label="Ruta de navegación" className="min-w-0 flex-1">
          <ol className="flex items-center gap-2 text-xs sm:text-sm text-slate-500 min-w-0">
            <li className="hidden sm:block shrink-0">
              <Link href="/" className="hover:text-blue-600 transition-colors font-medium">
                Inicio
              </Link>
            </li>
            <li aria-hidden="true" className="hidden sm:block text-slate-300 shrink-0">
              /
            </li>
            <li className="shrink-0">
              <Link
                href={categoriaHref}
                className="hover:text-blue-600 transition-colors font-medium"
              >
                {categoriaNombre}
              </Link>
            </li>
            <li aria-hidden="true" className="text-slate-300 shrink-0">
              /
            </li>
            <li
              aria-current="page"
              className="text-slate-900 font-semibold truncate min-w-0"
              title={producto.nombre}
            >
              {producto.nombre}
            </li>
          </ol>
        </nav>
      </div>

      {/* Bloque principal 12 columnas: Galería + Acordeones (7) y Buy Box sticky (5) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start lg:items-start">
        <div className="lg:col-span-7">
          <ProductGallery
            nombre={producto.nombre}
            precio={producto.precio}
            imagenes={producto.imagenes}
          />
          <div className="mt-6">
            <ProductSpecsAccordion producto={producto} />
          </div>
        </div>

        <div className="lg:col-span-5 lg:sticky lg:top-24">
          <ProductPurchasePanel producto={producto} />
        </div>
      </div>

      {/* Grilla de productos relacionados */}
      <RelatedProducts
        categoriaId={producto.categoria_id}
        categoriaNombre={categoriaNombre}
        productoActualId={producto.id}
      />

      <CartPanel />
    </div>
  );
}
