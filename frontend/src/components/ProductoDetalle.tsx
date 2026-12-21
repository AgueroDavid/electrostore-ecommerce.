'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import CartPanel from '@/components/CartPanel';
import ProductGallery from '@/components/pdp/ProductGallery';
import ProductPurchasePanel from '@/components/pdp/ProductPurchasePanel';
import RelatedProducts from '@/components/pdp/RelatedProducts';
import {
  calcularMontoCuota,
  formatearAlicuotaIva,
  formatoARS,
  normalizarMarcaVisible,
} from '@/lib/format';
import type { Producto } from '@/types';

interface ProductoDetalleProps {
  producto: Producto;
}

type InfoTab = 'descripcion' | 'informacion';

function renderizarDescripcion(descripcion: string | null) {
  const texto = (descripcion ?? '').trim();
  if (!texto) {
    return (
      <p className="text-slate-500 italic text-sm">
        Este producto aún no cuenta con una descripción detallada.
      </p>
    );
  }

  const lineas = texto
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

  const bloques: Array<{ tipo: 'lista'; items: string[] } | { tipo: 'parrafo'; texto: string }> = [];

  for (const linea of lineas) {
    const esVinieta = /^[-*•]\s+/.test(linea);
    if (esVinieta) {
      const limpia = linea.replace(/^[-*•]\s+/, '').trim();
      const ultimo = bloques[bloques.length - 1];
      if (ultimo && ultimo.tipo === 'lista') {
        ultimo.items.push(limpia);
      } else {
        bloques.push({ tipo: 'lista', items: [limpia] });
      }
    } else {
      bloques.push({ tipo: 'parrafo', texto: linea });
    }
  }

  return (
    <div className="space-y-3 text-slate-700 leading-relaxed text-sm sm:text-[15px] whitespace-pre-line">
      {bloques.map((bloque, idx) =>
        bloque.tipo === 'lista' ? (
          <ul key={idx} className="list-disc pl-5 space-y-1.5 text-slate-700">
            {bloque.items.map((item, itemIdx) => (
              <li key={itemIdx}>{item}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>{bloque.texto}</p>
        )
      )}
    </div>
  );
}

export default function ProductoDetalle({ producto }: ProductoDetalleProps) {
  const router = useRouter();
  const [tabActiva, setTabActiva] = useState<InfoTab>('descripcion');

  const categoriaNombre = producto.categoria || 'General';
  const marcaVisible = normalizarMarcaVisible(producto.marca);
  const cuotas = producto.cuotas_sin_interes ?? 0;
  const textoMediosPago =
    cuotas > 0
      ? `Mercado Pago · Hasta ${cuotas} cuotas sin interés de ${formatoARS(calcularMontoCuota(producto.precio, cuotas))}`
      : 'Mercado Pago (tarjetas y dinero en cuenta)';
  const textoEntrega = producto.envio_gratis
    ? 'Envío gratis a domicilio (Andreani) / Retiro gratis en local'
    : 'Envío a domicilio (Andreani) / Retiro gratis en local';
  const disponibilidadTexto =
    producto.stock === 0
      ? 'Sin stock'
      : producto.stock === 1
        ? '¡Última unidad! (1 u.)'
        : producto.stock < 5
          ? `¡Últimas ${producto.stock} unidades!`
          : `Disponible (${producto.stock} u.)`;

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

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      setTabActiva((prev) => (prev === 'descripcion' ? 'informacion' : 'descripcion'));
    }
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

      {/* Bloque principal 12 columnas: Galería (7) + Buy Box sticky (5) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-7">
          <ProductGallery nombre={producto.nombre} imagenes={producto.imagenes} />
        </div>

        <div className="lg:col-span-5">
          <ProductPurchasePanel producto={producto} />
        </div>
      </div>

      {/* Sección inferior a ancho completo con pestañas: Descripción / Información del producto */}
      <section
        aria-label="Detalles del producto"
        className="mt-8 bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden"
      >
        <div
          role="tablist"
          aria-label="Secciones de información del producto"
          onKeyDown={handleTabKeyDown}
          className="flex border-b border-slate-200 bg-slate-50/70 px-4 sm:px-5 gap-2 overflow-x-auto"
        >
          <button
            type="button"
            role="tab"
            id="tab-descripcion"
            aria-selected={tabActiva === 'descripcion'}
            aria-controls="panel-descripcion"
            onClick={() => setTabActiva('descripcion')}
            className={`py-2.5 px-4 text-sm font-semibold border-b-2 transition-colors whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 ${
              tabActiva === 'descripcion'
                ? 'border-blue-600 text-slate-900'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            Descripción
          </button>
          <button
            type="button"
            role="tab"
            id="tab-informacion"
            aria-selected={tabActiva === 'informacion'}
            aria-controls="panel-informacion"
            onClick={() => setTabActiva('informacion')}
            className={`py-2.5 px-4 text-sm font-semibold border-b-2 transition-colors whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 ${
              tabActiva === 'informacion'
                ? 'border-blue-600 text-slate-900'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            Información del producto
          </button>
        </div>

        <div className="p-5 lg:p-6">
          {tabActiva === 'descripcion' ? (
            <div
              role="tabpanel"
              id="panel-descripcion"
              aria-labelledby="tab-descripcion"
              className="w-full"
            >
              {renderizarDescripcion(producto.descripcion)}
            </div>
          ) : (
            <div
              role="tabpanel"
              id="panel-informacion"
              aria-labelledby="tab-informacion"
              className="w-full"
            >
              <table className="w-full text-sm border-collapse">
                <tbody className="divide-y divide-slate-100">
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Categoría
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">{categoriaNombre}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Marca
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">{marcaVisible}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Código / ID
                    </th>
                    <td className="sm:py-2.5 font-mono font-semibold text-slate-800">#{producto.id}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Disponibilidad
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">{disponibilidadTexto}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Modalidades de entrega
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">{textoEntrega}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      Medios de pago
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">{textoMediosPago}</td>
                  </tr>
                  <tr className="flex flex-col sm:table-row py-2 sm:py-0">
                    <th
                      scope="row"
                      className="sm:w-56 text-left sm:py-2.5 sm:pr-4 text-slate-500 font-medium whitespace-nowrap"
                    >
                      IVA incluido
                    </th>
                    <td className="sm:py-2.5 font-semibold text-slate-900">
                      {formatearAlicuotaIva(producto.alicuota_iva)}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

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
