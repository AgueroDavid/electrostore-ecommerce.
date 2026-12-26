'use client';

import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import CartPanel from '@/components/CartPanel';
import FavoriteButton from '@/components/FavoriteButton';
import ProductImagePlaceholder from '@/components/ProductImagePlaceholder';
import { useCart } from '@/context/CartContext';
import { useFavorites } from '@/context/FavoritesContext';
import { API_URL, resolveImageUrl } from '@/lib/config';
import {
  calcularPrecioSinImpuestos,
  formatoARS,
  normalizarMarcaVisible,
} from '@/lib/format';
import { obtenerResumenCuotasProducto, useConfigPagos } from '@/lib/useConfigPagos';
import type { Producto } from '@/types';

export default function FavoritosPage() {
  const { favorites, clearFavorites, pruneFavorites } = useFavorites();
  const { addToCart } = useCart();
  const configPagos = useConfigPagos();

  const [catalogoActivo, setCatalogoActivo] = useState<Producto[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [brokenImgIds, setBrokenImgIds] = useState<Set<number>>(() => new Set());

  useEffect(() => {
    let cancelado = false;

    const cargarFavoritos = async () => {
      try {
        const res = await fetch(`${API_URL}/api/productos`, { cache: 'no-store' });
        if (!res.ok) throw new Error('No se pudo cargar el catálogo');
        const data: unknown = await res.json();
        if (cancelado || !Array.isArray(data)) return;

        const porId = new Map<number, Producto>();
        for (const prod of data as Producto[]) {
          if (prod.activo !== false) {
            porId.set(prod.id, prod);
          }
        }

        // Consultar individualmente favoritos que pudieran estar activos con stock 0
        const faltantes = favorites.filter((id) => !porId.has(id));
        if (faltantes.length > 0) {
          const extras = await Promise.all(
            faltantes.map(async (id) => {
              try {
                const r = await fetch(`${API_URL}/api/productos/${id}`, { cache: 'no-store' });
                if (!r.ok) return null;
                return (await r.json()) as Producto;
              } catch {
                return null;
              }
            })
          );
          if (cancelado) return;
          for (const prod of extras) {
            if (prod && prod.activo !== false) {
              porId.set(prod.id, prod);
            }
          }
        }

        const activos = Array.from(porId.values());
        setCatalogoActivo(activos);
        pruneFavorites(new Set(activos.map((p) => p.id)));
      } catch {
        if (!cancelado) {
          setError('No pudimos actualizar precios y stock de tus favoritos en este momento.');
        }
      } finally {
        if (!cancelado) setCargando(false);
      }
    };

    void cargarFavoritos();

    return () => {
      cancelado = true;
    };
  }, [favorites, pruneFavorites]);

  const productosFavoritos = useMemo(() => {
    if (favorites.length === 0 || catalogoActivo.length === 0) return [];
    const porId = new Map(catalogoActivo.map((p) => [p.id, p]));
    return favorites
      .map((id) => porId.get(id))
      .filter((p): p is Producto => p !== undefined);
  }, [favorites, catalogoActivo]);

  return (
    <div className="py-6 w-full max-w-6xl mx-auto px-4 lg:px-6 min-h-screen flex flex-col">
      <div className="mb-6 border-b border-slate-200 pb-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900">Mis Favoritos</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {cargando
              ? 'Consultando precios y disponibilidad en tiempo real...'
              : productosFavoritos.length > 0
                ? `${productosFavoritos.length} ${productosFavoritos.length === 1 ? 'producto guardado' : 'productos guardados'}`
                : 'Guardá los productos que te interesan para revisarlos o comprarlos después.'}
          </p>
        </div>

        {!cargando && productosFavoritos.length > 0 && (
          <button
            type="button"
            onClick={() => {
              clearFavorites();
              toast.success('Lista de favoritos vaciada');
            }}
            className="self-start sm:self-auto h-9 px-3.5 text-xs font-semibold text-slate-600 bg-white border border-slate-200 rounded-lg hover:bg-slate-50 hover:text-rose-600 transition-colors"
          >
            Vaciar favoritos
          </button>
        )}
      </div>

      {error && (
        <div className="mb-5 p-3.5 rounded-lg text-sm font-medium bg-amber-50 text-amber-800 border border-amber-200">
          {error}
        </div>
      )}

      {cargando ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4 animate-pulse">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="bg-white rounded-xl border border-slate-200 p-3 space-y-3">
              <div className="aspect-square max-h-40 w-full bg-slate-100 rounded-lg" />
              <div className="h-4 w-5/6 bg-slate-200 rounded" />
              <div className="h-5 w-1/2 bg-slate-200 rounded" />
              <div className="h-8 w-full bg-slate-100 rounded-lg" />
            </div>
          ))}
        </div>
      ) : productosFavoritos.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-10 text-center max-w-lg mx-auto my-8 space-y-4">
          <div className="w-14 h-14 mx-auto rounded-full bg-rose-50 border border-rose-100 flex items-center justify-center text-rose-400">
            <svg className="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.8}
                d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12z"
              />
            </svg>
          </div>
          <div className="space-y-1.5">
            <h2 className="text-lg font-bold text-slate-900">Todavía no tenés favoritos</h2>
            <p className="text-sm text-slate-500">
              Tocá el ícono de corazón en cualquier producto del catálogo para guardarlo acá.
            </p>
          </div>
          <div className="pt-1">
            <Link
              href="/"
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 transition-colors"
            >
              Volver al catálogo
            </Link>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
          {productosFavoritos.map((producto) => {
            const portada =
              producto.imagenes && producto.imagenes.length > 0
                ? [...producto.imagenes].sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0))[0]
                : null;
            const imagenRota = portada ? brokenImgIds.has(portada.id) : false;
            const alicuotaIva = producto.alicuota_iva ?? 21;
            const precioSinImpuestos =
              producto.precio_sin_impuestos ??
              calcularPrecioSinImpuestos(producto.precio, alicuotaIva);

            return (
              <Link
                key={producto.id}
                href={`/productos/${producto.id}`}
                className="group w-full flex"
              >
                <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden hover:shadow-md hover:border-blue-200 transition-all flex flex-col w-full">
                  <div className="aspect-square max-h-40 w-full bg-slate-50 flex items-center justify-center border-b border-slate-100 group-hover:bg-slate-100/70 transition-colors relative overflow-hidden p-2.5">
                    {portada && !imagenRota ? (
                      <img
                        src={resolveImageUrl(portada.url)}
                        alt={producto.nombre}
                        referrerPolicy="no-referrer"
                        onError={() =>
                          setBrokenImgIds((prev) => {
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
                    <span className="absolute top-2 left-2 text-[10px] uppercase tracking-wider font-bold text-slate-600 bg-white/90 border border-slate-200/80 px-2 py-0.5 rounded-full">
                      {producto.categoria || 'General'}
                    </span>
                    <div className="absolute top-2 right-2 z-10">
                      <FavoriteButton productId={producto.id} productName={producto.nombre} />
                    </div>
                  </div>

                  <div className="p-3 flex flex-col flex-1 gap-2">
                    <div className="flex-1">
                      <div className="flex items-center justify-between gap-1.5 mb-0.5 min-h-[1.125rem]">
                        <span className="text-[10px] font-medium text-slate-400 truncate">
                          {normalizarMarcaVisible(producto.marca)}
                        </span>
                        {producto.envio_gratis && (
                          <span className="text-[10px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 rounded shrink-0">
                            Envío gratis
                          </span>
                        )}
                      </div>
                      <h3 className="font-semibold text-slate-800 text-sm leading-snug line-clamp-2 min-h-[2.5rem] group-hover:text-blue-600 transition-colors">
                        {producto.nombre}
                      </h3>
                      <p className="text-blue-600 font-extrabold text-lg mt-1 tabular-nums">
                        {formatoARS(producto.precio)}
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
                      <p
                        className={`text-[11px] mt-1.5 font-medium ${
                          producto.stock === 0
                            ? 'text-red-600'
                            : producto.stock < 5
                              ? 'text-amber-700'
                              : 'text-slate-500'
                        }`}
                      >
                        {producto.stock === 0
                          ? 'Sin stock'
                          : producto.stock < 5
                            ? `¡Últimas ${producto.stock} u.!`
                            : `Stock: ${producto.stock} u.`}
                      </p>
                    </div>

                    <div className="mt-auto space-y-2 pt-1">
                      {(() => {
                        const resumenCuotas = obtenerResumenCuotasProducto(
                          producto.precio,
                          producto,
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

                      <button
                        type="button"
                        disabled={producto.stock === 0}
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          addToCart({
                            id: producto.id,
                            nombre: producto.nombre,
                            precio: producto.precio,
                            stock: producto.stock,
                            alicuota_iva: alicuotaIva,
                            envio_gratis: Boolean(producto.envio_gratis),
                            max_cuotas: producto.max_cuotas ?? null,
                            cuotas_sin_interes: producto.cuotas_sin_interes ?? 0,
                          });
                        }}
                        className={`w-full py-1.5 px-2.5 rounded-lg font-semibold text-xs transition-all ${
                          producto.stock === 0
                            ? 'bg-slate-200 text-slate-500 cursor-not-allowed'
                            : 'bg-blue-600 text-white hover:bg-blue-700'
                        }`}
                      >
                        {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
                      </button>
                    </div>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      <CartPanel />
    </div>
  );
}
