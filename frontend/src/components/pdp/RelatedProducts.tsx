'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import FavoriteButton from '@/components/FavoriteButton';
import ProductImagePlaceholder from '@/components/ProductImagePlaceholder';
import { API_URL, resolveImageUrl } from '@/lib/config';
import { calcularPrecioSinImpuestos, formatoARS } from '@/lib/format';
import { obtenerResumenCuotasProducto, useConfigPagos } from '@/lib/useConfigPagos';
import type { Producto } from '@/types';

interface RelatedProductsProps {
  categoriaId: number | null;
  categoriaNombre: string;
  productoActualId: number;
}

export default function RelatedProducts({
  categoriaId,
  categoriaNombre,
  productoActualId,
}: RelatedProductsProps) {
  const [productos, setProductos] = useState<Producto[]>([]);
  const [cargando, setCargando] = useState(true);
  const [brokenIds, setBrokenIds] = useState<Set<number>>(() => new Set());
  const configPagos = useConfigPagos();

  useEffect(() => {
    let cancelado = false;

    const params = new URLSearchParams();
    if (categoriaId !== null) {
      params.set('categoria_id', String(categoriaId));
    } else {
      params.set('categoria', 'general');
    }

    fetch(`${API_URL}/api/productos?${params.toString()}`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data: unknown) => {
        if (cancelado || !Array.isArray(data)) return;
        const filtrados = (data as Producto[])
          .filter((p) => p.id !== productoActualId && p.stock > 0 && p.activo !== false)
          .slice(0, 4);
        setProductos(filtrados);
      })
      .catch(() => {
        // Fallo silencioso no bloqueante según spec 09
        if (!cancelado) setProductos([]);
      })
      .finally(() => {
        if (!cancelado) setCargando(false);
      });

    return () => {
      cancelado = true;
    };
  }, [categoriaId, productoActualId]);

  if (cargando) {
    return (
      <section className="mt-12 space-y-5" aria-busy="true">
        <div className="h-7 w-56 bg-slate-200 rounded-lg animate-pulse" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3 animate-pulse"
            >
              <div className="aspect-square w-full bg-slate-100 rounded-xl" />
              <div className="h-3 w-20 bg-slate-200 rounded" />
              <div className="h-4 w-full bg-slate-200 rounded" />
              <div className="h-6 w-28 bg-slate-200 rounded" />
            </div>
          ))}
        </div>
      </section>
    );
  }

  if (productos.length === 0) {
    return null;
  }

  const categoriaHref =
    categoriaId !== null ? `/?categoria_id=${categoriaId}` : '/?categoria=general';
  const nombreVisible = categoriaNombre || 'General';

  return (
    <section className="mt-12 space-y-5" aria-labelledby="pdp-relacionados-titulo">
      <div className="flex items-center justify-between gap-4">
        <h2 id="pdp-relacionados-titulo" className="text-xl sm:text-2xl font-bold text-slate-900">
          {`Más en ${nombreVisible}`}
        </h2>
        <Link
          href={categoriaHref}
          className="text-sm font-semibold text-blue-600 hover:text-blue-700 transition-colors shrink-0"
        >
          Ver categoría →
        </Link>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {productos.map((item) => {
          const imagenes = [...(item.imagenes ?? [])].sort(
            (a, b) => (a.orden ?? 0) - (b.orden ?? 0)
          );
          const portada = imagenes[0];
          const imagenRota = portada ? brokenIds.has(portada.id) : false;
          const alicuotaIva = item.alicuota_iva ?? 21;
          const precioSinImpuestos =
            item.precio_sin_impuestos ?? calcularPrecioSinImpuestos(item.precio, alicuotaIva);

          return (
            <Link
              key={item.id}
              href={`/productos/${item.id}`}
              className="group bg-white rounded-xl border border-slate-200 shadow-sm hover:shadow-md hover:border-blue-200 transition-all overflow-hidden flex flex-col"
            >
              <div className="relative aspect-square max-h-40 w-full bg-slate-50 p-3 flex items-center justify-center overflow-hidden">
                {portada && !imagenRota ? (
                  <img
                    src={resolveImageUrl(portada.url)}
                    alt={item.nombre}
                    referrerPolicy="no-referrer"
                    onError={() =>
                      setBrokenIds((prev) => {
                        const next = new Set(prev);
                        next.add(portada.id);
                        return next;
                      })
                    }
                    className="w-full h-full object-contain group-hover:scale-105 transition-transform duration-300"
                  />
                ) : (
                  <ProductImagePlaceholder compact />
                )}

                {item.stock > 0 && item.stock < 5 && (
                  <span className="absolute top-2.5 left-2.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-800 border border-amber-200">
                    ¡Últimas {item.stock} u.!
                  </span>
                )}
                <div className="absolute top-2 right-2 z-10">
                  <FavoriteButton productId={item.id} productName={item.nombre} />
                </div>
              </div>

              <div className="p-3 flex flex-col flex-1 gap-1.5">
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 truncate">
                    {item.categoria || 'General'}
                  </span>
                  {item.envio_gratis && (
                    <span className="text-[10px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 rounded shrink-0">
                      Envío gratis
                    </span>
                  )}
                </div>
                <h3 className="text-sm font-semibold text-slate-900 line-clamp-2 group-hover:text-blue-600 transition-colors">
                  {item.nombre}
                </h3>
                <div className="mt-auto pt-1.5 space-y-1.5">
                  <div>
                    <p className="text-base font-extrabold text-slate-900 tabular-nums">
                      {formatoARS(item.precio)}
                    </p>
                    <p className="mt-0.5 tabular-nums">
                      {alicuotaIva === 0 ? (
                        <span className="block text-[9.5px] leading-tight tracking-tighter text-slate-400">
                          Exento de impuestos nacionales
                        </span>
                      ) : (
                        <>
                          <span className="block text-[9.5px] leading-tight tracking-tighter text-slate-400">
                            Precio sin Impuestos Nacionales
                          </span>
                          <span className="block text-[10.5px] leading-tight font-medium text-slate-500">
                            {formatoARS(precioSinImpuestos)}
                          </span>
                        </>
                      )}
                    </p>
                  </div>
                  {(() => {
                    const resumenCuotas = obtenerResumenCuotasProducto(
                      item.precio,
                      item,
                      configPagos
                    );
                    return (
                      <p
                        className={`text-[10.5px] leading-tight tracking-tight rounded-lg px-1.5 py-1.5 text-center border tabular-nums ${
                          resumenCuotas.tipo === 'sin_interes'
                            ? 'font-semibold text-blue-700 bg-blue-50/70 border-blue-200/80'
                            : 'font-medium text-slate-600 bg-slate-50 border-slate-200/80'
                        }`}
                      >
                        {resumenCuotas.textoCorto}
                      </p>
                    );
                  })()}
                </div>
              </div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
