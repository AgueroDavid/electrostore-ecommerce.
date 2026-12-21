'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { API_URL, resolveImageUrl } from '@/lib/config';
import type { Banner } from '@/types';

const AUTOPLAY_MS = 5000;
const SWIPE_THRESHOLD_PX = 40;

function sanitizarEnlaceBanner(raw?: string | null): { href: string; esInterno: boolean } | null {
  const enlace = (raw ?? '').trim();
  if (!enlace || /[\x00-\x1f\x7f]/.test(enlace)) return null;

  // Permitir rutas internas relativas pero rechazar protocol-relative (//) o backslash (/\)
  if (enlace.startsWith('/')) {
    if (enlace.startsWith('//') || enlace.startsWith('/\\')) {
      return null;
    }
    return { href: enlace, esInterno: true };
  }

  try {
    const parsed = new URL(enlace);
    if (parsed.protocol === 'https:') {
      return { href: parsed.toString(), esInterno: false };
    }
  } catch {
    return null;
  }
  return null;
}

interface HeroBannerCarouselProps {
  oculto?: boolean;
}

export default function HeroBannerCarousel({ oculto = false }: HeroBannerCarouselProps) {
  const [banners, setBanners] = useState<Banner[]>([]);
  const [cargado, setCargado] = useState(false);
  const [indiceActivo, setIndiceActivo] = useState(0);
  const [pausado, setPausado] = useState(false);
  const touchStartXRef = useRef<number | null>(null);

  useEffect(() => {
    let ignore = false;
    fetch(`${API_URL}/api/banners`, { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        if (!ignore && Array.isArray(data)) {
          setBanners(data);
        }
      })
      .catch((error) => {
        console.error('Error cargando banners promocionales:', error);
      })
      .finally(() => {
        if (!ignore) setCargado(true);
      });

    return () => {
      ignore = true;
    };
  }, []);

  const total = banners.length;
  const indiceSeguro = total > 0 ? indiceActivo % total : 0;

  const irAnterior = useCallback(() => {
    if (total < 2) return;
    setIndiceActivo((prev) => (prev - 1 + total) % total);
  }, [total]);

  const irSiguiente = useCallback(() => {
    if (total < 2) return;
    setIndiceActivo((prev) => (prev + 1) % total);
  }, [total]);

  useEffect(() => {
    if (oculto || total < 2 || pausado) return;
    const timer = window.setInterval(() => {
      setIndiceActivo((prev) => (prev + 1) % total);
    }, AUTOPLAY_MS);
    return () => window.clearInterval(timer);
  }, [oculto, total, pausado]);

  if (oculto || !cargado || total === 0) {
    return null;
  }

  const handleTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    if (total < 2) return;
    touchStartXRef.current = e.touches[0]?.clientX ?? null;
    setPausado(true);
  };

  const handleTouchEnd = (e: React.TouchEvent<HTMLDivElement>) => {
    const startX = touchStartXRef.current;
    touchStartXRef.current = null;
    setPausado(false);

    if (startX === null || total < 2) return;
    const endX = e.changedTouches[0]?.clientX;
    if (typeof endX !== 'number') return;

    const deltaX = startX - endX;
    if (Math.abs(deltaX) >= SWIPE_THRESHOLD_PX) {
      if (deltaX > 0) irSiguiente();
      else irAnterior();
    }
  };

  return (
    <section aria-label="Banners promocionales" className="mb-5">
      <div
        onMouseEnter={() => setPausado(true)}
        onMouseLeave={() => setPausado(false)}
        onFocusCapture={() => setPausado(true)}
        onBlurCapture={() => setPausado(false)}
        onTouchStart={handleTouchStart}
        onTouchEnd={handleTouchEnd}
        className="group relative w-full h-[140px] sm:h-[200px] lg:h-[260px] rounded-xl overflow-hidden bg-slate-100 border border-slate-200/80 shadow-xs select-none"
      >
        {/* Pista deslizable de banners */}
        <div
          className="flex h-full transition-transform duration-500 ease-out"
          style={{ transform: `translateX(-${indiceSeguro * 100}%)` }}
        >
          {banners.map((banner) => {
            const imgEl = (
              <img
                src={resolveImageUrl(banner.imagen_url)}
                alt={banner.titulo}
                referrerPolicy="no-referrer"
                draggable={false}
                className="w-full h-full object-cover"
              />
            );

            const enlaceSeguro = sanitizarEnlaceBanner(banner.enlace_url);

            return (
              <div key={banner.id} className="min-w-full h-full relative">
                {enlaceSeguro ? (
                  enlaceSeguro.esInterno ? (
                    <Link
                      href={enlaceSeguro.href}
                      aria-label={banner.titulo}
                      className="block w-full h-full focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500"
                    >
                      {imgEl}
                    </Link>
                  ) : (
                    <a
                      href={enlaceSeguro.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={banner.titulo}
                      className="block w-full h-full focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500"
                    >
                      {imgEl}
                    </a>
                  )
                ) : (
                  imgEl
                )}
              </div>
            );
          })}
        </div>

        {/* Flechas laterales minimalistas y dots (solo si hay 2 o más banners activos) */}
        {total >= 2 && (
          <>
            <button
              type="button"
              onClick={irAnterior}
              aria-label="Banner anterior"
              className="absolute left-2.5 top-1/2 -translate-y-1/2 w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-white/80 hover:bg-white text-slate-800 shadow-sm backdrop-blur-[2px] flex items-center justify-center transition-all opacity-80 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M15 19l-7-7 7-7" />
              </svg>
            </button>

            <button
              type="button"
              onClick={irSiguiente}
              aria-label="Siguiente banner"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-white/80 hover:bg-white text-slate-800 shadow-sm backdrop-blur-[2px] flex items-center justify-center transition-all opacity-80 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M9 5l7 7-7 7" />
              </svg>
            </button>

            <div
              className="absolute bottom-2.5 left-1/2 -translate-x-1/2 flex items-center gap-1.5 px-2 py-1 rounded-full bg-slate-900/35 backdrop-blur-[2px]"
              role="tablist"
              aria-label="Seleccionar banner"
            >
              {banners.map((banner, idx) => {
                const activo = idx === indiceSeguro;
                return (
                  <button
                    key={banner.id}
                    type="button"
                    role="tab"
                    aria-selected={activo}
                    aria-label={`Ir al banner ${idx + 1}: ${banner.titulo}`}
                    onClick={() => setIndiceActivo(idx)}
                    className={`h-2 rounded-full transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-white ${
                      activo ? 'w-5 bg-white' : 'w-2 bg-white/60 hover:bg-white/90'
                    }`}
                  />
                );
              })}
            </div>
          </>
        )}
      </div>
    </section>
  );
}
