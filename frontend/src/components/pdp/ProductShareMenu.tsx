'use client';

import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { formatoARS } from '@/lib/format';

interface ProductShareMenuProps {
  nombre: string;
  precio: number;
}

function subscribeLocation(callback: () => void) {
  window.addEventListener('popstate', callback);
  window.addEventListener('hashchange', callback);
  return () => {
    window.removeEventListener('popstate', callback);
    window.removeEventListener('hashchange', callback);
  };
}

const getClientHref = () => window.location.href;
const getServerHref = () => '';

export default function ProductShareMenu({ nombre, precio }: ProductShareMenuProps) {
  const [abierto, setAbierto] = useState(false);
  const [copiado, setCopiado] = useState(false);
  // Leer window.location.href únicamente en cliente mediante useSyncExternalStore (sin errores de hidratación SSR)
  const currentUrl = useSyncExternalStore(
    subscribeLocation,
    getClientHref,
    getServerHref
  );
  const containerRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  // Cerrar con clic afuera (mousedown) o tecla Escape
  useEffect(() => {
    if (!abierto) return;

    const handleMouseDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setAbierto(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setAbierto(false);
      }
    };

    document.addEventListener('mousedown', handleMouseDown);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [abierto]);

  const precioFormateado = formatoARS(precio);
  const textoBase = `Mirá este producto en ElectroStore: ${nombre} (${precioFormateado})`;
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(`${textoBase} ${currentUrl}`)}`;
  const telegramHref = `https://t.me/share/url?url=${encodeURIComponent(currentUrl)}&text=${encodeURIComponent(textoBase)}`;

  const copiarConFallback = (texto: string): boolean => {
    try {
      const textarea = document.createElement('textarea');
      textarea.value = texto;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.top = '-9999px';
      textarea.style.left = '-9999px';
      document.body.appendChild(textarea);
      textarea.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(textarea);
      return ok;
    } catch {
      return false;
    }
  };

  const handleCopiarLink = async () => {
    const url = typeof window !== 'undefined' ? window.location.href : currentUrl;
    if (!url) return;

    let exito = false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(url);
        exito = true;
      } else {
        exito = copiarConFallback(url);
      }
    } catch {
      exito = copiarConFallback(url);
    }

    if (exito) {
      setCopiado(true);
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopiado(false);
        timerRef.current = null;
      }, 2000);
    }
  };

  return (
    <div
      ref={containerRef}
      className="relative"
      onClick={(e) => e.stopPropagation()}
      onMouseEnter={(e) => e.stopPropagation()}
    >
      <button
        type="button"
        onClick={() => setAbierto((prev) => !prev)}
        title="Compartir producto"
        aria-label="Compartir producto"
        aria-expanded={abierto}
        aria-haspopup="menu"
        className="w-9 h-9 rounded-lg border border-slate-200 bg-white/95 shadow-sm hover:border-slate-300 hover:bg-white text-slate-700 flex items-center justify-center transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40"
      >
        <svg
          className="w-4 h-4"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <circle cx="18" cy="5" r="2.5" strokeWidth={2} />
          <circle cx="6" cy="12" r="2.5" strokeWidth={2} />
          <circle cx="18" cy="19" r="2.5" strokeWidth={2} />
          <path strokeLinecap="round" strokeWidth={2} d="M8.3 10.8l7.4-4.6M8.3 13.2l7.4 4.6" />
        </svg>
      </button>

      {abierto && (
        <div
          role="menu"
          aria-label="Opciones para compartir"
          className="absolute right-0 mt-1.5 rounded-xl border border-slate-100 bg-white shadow-lg py-1.5 min-w-[165px] z-20"
        >
          <a
            href={whatsappHref}
            target="_blank"
            rel="noopener noreferrer"
            role="menuitem"
            onClick={() => setAbierto(false)}
            className="flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:text-slate-900 transition-colors"
          >
            <svg
              className="w-4 h-4 text-emerald-600 shrink-0"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.9}
                d="M20.5 11.8a8.5 8.5 0 01-12.6 7.4L4 20l.9-3.7A8.5 8.5 0 1120.5 11.8z"
              />
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.9}
                d="M9.5 9.4c.2-.4.5-.4.8-.4h.5c.2 0 .4.1.5.4l.6 1.5c.1.2 0 .4-.1.6l-.4.5c.5.9 1.2 1.6 2.1 2.1l.5-.4c.2-.1.4-.2.6-.1l1.5.6c.3.1.4.3.4.5v.5c0 .3 0 .6-.4.8-.5.3-1.4.4-2.5 0-1.5-.6-3.4-2.5-4-4-.4-1.1-.3-2 0-2.5z"
              />
            </svg>
            <span>WhatsApp</span>
          </a>

          <a
            href={telegramHref}
            target="_blank"
            rel="noopener noreferrer"
            role="menuitem"
            onClick={() => setAbierto(false)}
            className="flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:text-slate-900 transition-colors"
          >
            <svg
              className="w-4 h-4 text-sky-500 shrink-0"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.9}
                d="M21 4L3 11.2l6.6 2.3L18 7.5l-5.6 7.6v4.4l3-2.9 3.6 2.5L21 4z"
              />
            </svg>
            <span>Telegram</span>
          </a>

          <div className="my-1 border-t border-slate-100" />

          <button
            type="button"
            role="menuitem"
            onClick={() => void handleCopiarLink()}
            className={`w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium transition-colors text-left ${
              copiado
                ? 'text-emerald-600 bg-emerald-50/60'
                : 'text-slate-700 hover:bg-slate-50 hover:text-slate-900'
            }`}
          >
            {copiado ? (
              <>
                <svg
                  className="w-4 h-4 text-emerald-600 shrink-0"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2.2}
                    d="M5 13l4 4L19 7"
                  />
                </svg>
                <span>¡Link copiado!</span>
              </>
            ) : (
              <>
                <svg
                  className="w-4 h-4 text-slate-500 shrink-0"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={1.9}
                    d="M10 13a5 5 0 007.07 0l2.12-2.12a5 5 0 00-7.07-7.07L10.9 5m3.1 6a5 5 0 00-7.07 0l-2.12 2.12a5 5 0 107.07 7.07L13.1 19"
                  />
                </svg>
                <span>Copiar link</span>
              </>
            )}
          </button>
        </div>
      )}
    </div>
  );
}
