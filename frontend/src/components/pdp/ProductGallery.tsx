'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { resolveImageUrl } from '@/lib/config';
import ProductImagePlaceholder from '@/components/ProductImagePlaceholder';
import ProductShareMenu from '@/components/pdp/ProductShareMenu';
import type { ImagenProducto } from '@/types';

interface ProductGalleryProps {
  nombre: string;
  precio: number;
  imagenes?: ImagenProducto[];
}

export default function ProductGallery({ nombre, precio, imagenes = [] }: ProductGalleryProps) {
  const imagenesOrdenadas = useMemo(
    () => [...imagenes].sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0)),
    [imagenes]
  );

  const [indiceActivo, setIndiceActivo] = useState(0);
  const [brokenIds, setBrokenIds] = useState<Set<number>>(() => new Set());
  const [zoomActivo, setZoomActivo] = useState(false);
  const [zoomPos, setZoomPos] = useState({ x: 50, y: 50 });
  const [lightboxAbierto, setLightboxAbierto] = useState(false);
  const touchStartXRef = useRef<number | null>(null);

  const total = imagenesOrdenadas.length;
  const indiceSeguro = total > 0 ? Math.min(indiceActivo, total - 1) : 0;
  const imagenActual = total > 0 ? imagenesOrdenadas[indiceSeguro] : null;
  const imagenActualRota = imagenActual ? brokenIds.has(imagenActual.id) : false;

  const marcarImagenRota = useCallback((id: number) => {
    setBrokenIds((prev) => {
      if (prev.has(id)) return prev;
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  }, []);

  const irAnterior = useCallback(() => {
    if (total <= 1) return;
    setIndiceActivo((prev) => (prev - 1 + total) % total);
  }, [total]);

  const irSiguiente = useCallback(() => {
    if (total <= 1) return;
    setIndiceActivo((prev) => (prev + 1) % total);
  }, [total]);

  // Navegación por teclado cuando el lightbox está abierto
  useEffect(() => {
    if (!lightboxAbierto) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setLightboxAbierto(false);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        irAnterior();
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        irSiguiente();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [lightboxAbierto, irAnterior, irSiguiente]);

  const handleGalleryKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      irAnterior();
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      irSiguiente();
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;
    const x = Math.min(100, Math.max(0, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.min(100, Math.max(0, ((e.clientY - rect.top) / rect.height) * 100));
    setZoomPos({ x, y });
  };

  const handleTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    touchStartXRef.current = e.touches[0]?.clientX ?? null;
  };

  const handleTouchEnd = (e: React.TouchEvent<HTMLDivElement>) => {
    if (touchStartXRef.current === null || total <= 1) return;
    const endX = e.changedTouches[0]?.clientX ?? touchStartXRef.current;
    const diff = touchStartXRef.current - endX;
    touchStartXRef.current = null;
    if (Math.abs(diff) < 40) return;
    if (diff > 0) irSiguiente();
    else irAnterior();
  };

  const puedeAmpliar = Boolean(imagenActual && !imagenActualRota);

  return (
    <div
      className="flex flex-col outline-none"
      tabIndex={0}
      onKeyDown={handleGalleryKeyDown}
      aria-label={`Galería de imágenes de ${nombre}`}
    >
      {/* Visor principal */}
      <div className="relative w-full bg-white rounded-2xl border border-slate-200 shadow-sm">
        {/* Botón flotante de compartir en esquina superior derecha (aislado de zoom/lightbox) */}
        <div className="absolute top-3 right-3 z-20 flex flex-col gap-2">
          <ProductShareMenu nombre={nombre} precio={precio} />
        </div>

        <div
          className={`relative h-[340px] sm:h-[420px] lg:h-[460px] w-full flex items-center justify-center bg-white p-2 overflow-hidden rounded-2xl ${
            puedeAmpliar ? 'cursor-zoom-in' : ''
          }`}
          onMouseEnter={() => puedeAmpliar && setZoomActivo(true)}
          onMouseLeave={() => setZoomActivo(false)}
          onMouseMove={puedeAmpliar ? handleMouseMove : undefined}
          onTouchStart={handleTouchStart}
          onTouchEnd={handleTouchEnd}
          onClick={() => puedeAmpliar && setLightboxAbierto(true)}
        >
          {imagenActual && !imagenActualRota ? (
            <img
              src={resolveImageUrl(imagenActual.url)}
              alt={`${nombre} - vista ${indiceSeguro + 1}`}
              referrerPolicy="no-referrer"
              onError={() => marcarImagenRota(imagenActual.id)}
              style={
                zoomActivo
                  ? {
                      transformOrigin: `${zoomPos.x}% ${zoomPos.y}%`,
                    }
                  : undefined
              }
              className={`w-full h-full object-contain transition-transform duration-200 select-none ${
                zoomActivo ? 'lg:scale-[1.75]' : 'scale-100'
              }`}
              draggable={false}
            />
          ) : (
            <ProductImagePlaceholder label="Sin imagen disponible" />
          )}

          {/* Indicador de zoom en desktop */}
          {puedeAmpliar && (
            <span className="hidden lg:inline-flex items-center gap-1.5 absolute bottom-4 right-4 px-3 py-1.5 rounded-full bg-slate-900/70 text-white text-xs font-medium pointer-events-none">
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M21 21l-4.35-4.35M11 19a8 8 0 100-16 8 8 0 000 16zm0-11v6m-3-3h6"
                />
              </svg>
              Clic para ampliar
            </span>
          )}

          {/* Contador de imágenes */}
          {total > 1 && (
            <span className="absolute top-4 left-4 px-2.5 py-1 rounded-full bg-slate-900/70 text-white text-xs font-semibold tabular-nums pointer-events-none">
              {indiceSeguro + 1} / {total}
            </span>
          )}
        </div>

        {/* Botones anterior / siguiente */}
        {total > 1 && (
          <>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                irAnterior();
              }}
              aria-label="Imagen anterior"
              className="absolute left-3 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-white/90 hover:bg-white text-slate-700 border border-slate-200 shadow-sm flex items-center justify-center transition-colors"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
              </svg>
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                irSiguiente();
              }}
              aria-label="Imagen siguiente"
              className="absolute right-3 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-white/90 hover:bg-white text-slate-700 border border-slate-200 shadow-sm flex items-center justify-center transition-colors"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
              </svg>
            </button>
          </>
        )}
      </div>

      {/* Tira horizontal de miniaturas fija al pie del bloque */}
      {total > 1 && (
        <div className="mt-3 shrink-0 flex items-center justify-center gap-3">
          {total > 5 && (
            <button
              type="button"
              onClick={irAnterior}
              aria-label="Miniatura anterior"
              className="w-8 h-8 shrink-0 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 hover:text-slate-900 flex items-center justify-center shadow-2xs transition-colors"
            >
              ‹
            </button>
          )}

          <div
            className="flex items-center justify-center gap-2.5 overflow-x-auto py-1"
            role="tablist"
            aria-label="Miniaturas del producto"
          >
            {imagenesOrdenadas.map((img, idx) => {
              const esActiva = idx === indiceSeguro;
              const estaRota = brokenIds.has(img.id);
              return (
                <button
                  key={img.id}
                  type="button"
                  role="tab"
                  aria-selected={esActiva}
                  aria-label={`Ver imagen ${idx + 1} de ${total}`}
                  onClick={() => setIndiceActivo(idx)}
                  className={`relative w-20 h-20 sm:w-24 sm:h-24 shrink-0 rounded-xl bg-white overflow-hidden p-1 border-2 transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 ${
                    esActiva
                      ? 'border-blue-600 ring-2 ring-blue-100'
                      : 'border-slate-200 hover:border-slate-400 opacity-80 hover:opacity-100'
                  }`}
                >
                  {estaRota ? (
                    <div className="w-full h-full bg-slate-100 flex items-center justify-center text-[10px] text-slate-400">
                      N/D
                    </div>
                  ) : (
                    <img
                      src={resolveImageUrl(img.url)}
                      alt={`${nombre} - miniatura ${idx + 1}`}
                      referrerPolicy="no-referrer"
                      onError={() => marcarImagenRota(img.id)}
                      className="w-full h-full object-contain"
                    />
                  )}
                </button>
              );
            })}
          </div>

          {total > 5 && (
            <button
              type="button"
              onClick={irSiguiente}
              aria-label="Siguiente miniatura"
              className="w-8 h-8 shrink-0 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 hover:text-slate-900 flex items-center justify-center shadow-2xs transition-colors"
            >
              ›
            </button>
          )}
        </div>
      )}

      {/* Modal Lightbox a pantalla completa */}
      {lightboxAbierto && imagenActual && !imagenActualRota && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Vista ampliada de ${nombre}`}
          className="fixed inset-0 z-50 bg-slate-950/90 backdrop-blur-sm flex flex-col items-center justify-center p-4 sm:p-8"
          onClick={() => setLightboxAbierto(false)}
        >
          <div className="w-full max-w-4xl flex items-center justify-between text-white mb-4">
            <span className="text-sm font-medium truncate pr-4">
              {nombre} {total > 1 ? `(${indiceSeguro + 1} / ${total})` : ''}
            </span>
            <button
              type="button"
              onClick={() => setLightboxAbierto(false)}
              aria-label="Cerrar vista ampliada"
              className="w-10 h-10 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors shrink-0"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <div
            className="relative w-full max-w-4xl max-h-[75vh] aspect-square sm:aspect-[4/3] bg-white rounded-2xl p-4 sm:p-6 flex items-center justify-center overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <img
              src={resolveImageUrl(imagenActual.url)}
              alt={`${nombre} - ampliada ${indiceSeguro + 1}`}
              referrerPolicy="no-referrer"
              className="w-full h-full object-contain select-none"
              draggable={false}
            />

            {total > 1 && (
              <>
                <button
                  type="button"
                  onClick={irAnterior}
                  aria-label="Imagen anterior"
                  className="absolute left-3 top-1/2 -translate-y-1/2 w-11 h-11 rounded-full bg-slate-900/75 hover:bg-slate-900 text-white flex items-center justify-center transition-colors"
                >
                  <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                  </svg>
                </button>
                <button
                  type="button"
                  onClick={irSiguiente}
                  aria-label="Imagen siguiente"
                  className="absolute right-3 top-1/2 -translate-y-1/2 w-11 h-11 rounded-full bg-slate-900/75 hover:bg-slate-900 text-white flex items-center justify-center transition-colors"
                >
                  <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                  </svg>
                </button>
              </>
            )}
          </div>

          {total > 1 && (
            <div
              className="flex items-center justify-center gap-2 mt-4 max-w-full overflow-x-auto py-1"
              onClick={(e) => e.stopPropagation()}
            >
              {imagenesOrdenadas.map((img, idx) => (
                <button
                  key={img.id}
                  type="button"
                  onClick={() => setIndiceActivo(idx)}
                  aria-label={`Ir a imagen ${idx + 1}`}
                  className={`w-12 h-12 rounded-lg overflow-hidden border-2 bg-white transition-all shrink-0 ${
                    idx === indiceSeguro
                      ? 'border-blue-400 scale-105'
                      : 'border-transparent opacity-60 hover:opacity-100'
                  }`}
                >
                  <img
                    src={resolveImageUrl(img.url)}
                    alt={`${nombre} miniatura ${idx + 1}`}
                    referrerPolicy="no-referrer"
                    onError={() => marcarImagenRota(img.id)}
                    className="w-full h-full object-cover"
                  />
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
