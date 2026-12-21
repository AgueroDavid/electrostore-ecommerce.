'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, usePathname } from 'next/navigation';
import CartButton from '@/components/CartButton';
import { useCategorias } from '@/context/CategoriasContext';
import { useFavorites } from '@/context/FavoritesContext';

export default function Navbar() {
  const { categorias, hayProductosGeneral } = useCategorias();
  const { count: favoritesCount } = useFavorites();
  const router = useRouter();
  const [isOpen, setIsOpen] = useState(false);
  const [menuMovilAbierto, setMenuMovilAbierto] = useState(false);
  const [busqueda, setBusqueda] = useState('');
  const dropdownRef = useRef<HTMLDivElement>(null);
  const menuMovilRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen && !menuMovilAbierto) return;

    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (isOpen && dropdownRef.current && !dropdownRef.current.contains(target)) {
        setIsOpen(false);
      }
      if (menuMovilAbierto && menuMovilRef.current && !menuMovilRef.current.contains(target)) {
        setMenuMovilAbierto(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsOpen(false);
        setMenuMovilAbierto(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isOpen, menuMovilAbierto]);

  // Búsqueda en tiempo real: cada tecla agenda un replace con debounce (300ms).
  // Se cancela si el usuario navega de ruta mientras el timer está pendiente.
  const pathname = usePathname();
  const busquedaTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const ejecutarBusqueda = (valor: string, cerrarMenus = false) => {
    if (busquedaTimeoutRef.current) {
      clearTimeout(busquedaTimeoutRef.current);
      busquedaTimeoutRef.current = null;
    }
    const termino = valor.trim();
    router.replace(termino ? `/?q=${encodeURIComponent(termino)}` : '/');
    if (cerrarMenus) {
      setIsOpen(false);
      setMenuMovilAbierto(false);
    }
  };

  const handleBusquedaChange = (valor: string) => {
    setBusqueda(valor);
    if (busquedaTimeoutRef.current) clearTimeout(busquedaTimeoutRef.current);
    busquedaTimeoutRef.current = setTimeout(() => ejecutarBusqueda(valor), 300);
  };

  const handleBusquedaKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      ejecutarBusqueda(busqueda, true);
    }
  };

  useEffect(() => {
    return () => {
      if (busquedaTimeoutRef.current) clearTimeout(busquedaTimeoutRef.current);
    };
  }, [pathname]);

  const cerrarMenuMovil = () => setMenuMovilAbierto(false);

  return (
    <header className="bg-slate-900 text-white shadow-md sticky top-0 z-40">
      <div className="max-w-6xl mx-auto px-4 lg:px-6 h-14 flex items-center justify-between gap-4">
        <Link href="/" className="text-xl font-extrabold tracking-tight hover:text-blue-400 transition-colors">
          ElectroStore
        </Link>

        <nav className="hidden md:flex items-center gap-6 text-sm font-medium">
          <Link href="/" className="hover:text-blue-400 transition-colors">
            Catálogo
          </Link>

          {/* Dropdown por clic con estado isOpen */}
          <div className="relative" ref={dropdownRef}>
            <button
              type="button"
              onClick={() => setIsOpen((prev) => !prev)}
              aria-haspopup="menu"
              aria-expanded={isOpen}
              className="hover:text-blue-400 transition-colors flex items-center gap-1"
            >
              Categorías
              <svg
                className={`w-4 h-4 transition-transform ${isOpen ? 'rotate-180' : ''}`}
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>

            {isOpen && (
              <div className="absolute left-0 top-full mt-2 w-56 bg-white rounded-lg shadow-lg border border-slate-100 py-2 z-[100]">
                {categorias.length === 0 && !hayProductosGeneral ? (
                  <span className="block px-4 py-2 text-sm text-slate-400">Sin categorías</span>
                ) : (
                  <>
                    {categorias.map((cat) => (
                      <Link
                        key={cat.id}
                        href={`/?categoria_id=${cat.id}`}
                        onClick={() => setIsOpen(false)}
                        className="block px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 hover:text-blue-600 transition-colors"
                      >
                        {cat.nombre}
                      </Link>
                    ))}
                    {hayProductosGeneral && (
                      <Link
                        href="/?categoria=general"
                        onClick={() => setIsOpen(false)}
                        className="block px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 hover:text-blue-600 transition-colors border-t border-slate-100 mt-1 pt-2"
                      >
                        General
                      </Link>
                    )}
                  </>
                )}
              </div>
            )}
          </div>

          <Link href="/mis-compras" className="hover:text-blue-400 transition-colors">
            Mis Compras
          </Link>
          <Link href="#" className="hover:text-blue-400 transition-colors">
            Soporte
          </Link>
        </nav>

        <div role="search" className="hidden md:flex items-center gap-2">
          <input
            type="search"
            placeholder="Buscar productos..."
            value={busqueda}
            onChange={(e) => handleBusquedaChange(e.target.value)}
            onKeyDown={handleBusquedaKeyDown}
            aria-label="Buscar productos"
            className="w-48 lg:w-60 h-9 bg-slate-800 border border-slate-700 rounded-full px-3.5 text-sm text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          />
          <button
            type="button"
            onClick={() => ejecutarBusqueda(busqueda, true)}
            className="w-9 h-9 bg-blue-600 hover:bg-blue-500 rounded-full transition-colors flex items-center justify-center shrink-0"
            aria-label="Buscar"
          >
            <svg className="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-4.35-4.35M17 11a6 6 0 11-12 0 6 6 0 0112 0z" />
            </svg>
          </button>
        </div>

        <div className="flex items-center gap-2.5">
          <Link
            href="/favoritos"
            aria-label={favoritesCount > 0 ? `Favoritos (${favoritesCount})` : 'Favoritos'}
            title="Mis Favoritos"
            className="relative p-2 bg-slate-800 hover:bg-slate-700 rounded-full transition-colors flex items-center justify-center border border-slate-700"
          >
            <svg
              className={`w-5 h-5 transition-colors ${favoritesCount > 0 ? 'text-rose-400 fill-rose-400' : 'text-white fill-none'}`}
              stroke="currentColor"
              viewBox="0 0 24 24"
              strokeWidth={2}
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12z"
              />
            </svg>
            {favoritesCount > 0 && (
              <span className="absolute -top-1 -right-1 bg-rose-500 text-white text-[11px] font-bold min-w-5 h-5 px-1 flex items-center justify-center rounded-full shadow-sm tabular-nums">
                {favoritesCount}
              </span>
            )}
          </Link>

          <CartButton />

          {/* Menú hamburguesa: solo móvil */}
          <div className="md:hidden" ref={menuMovilRef}>
            <button
              type="button"
              onClick={() => setMenuMovilAbierto((prev) => !prev)}
              aria-expanded={menuMovilAbierto}
              aria-controls="menu-movil"
              aria-label={menuMovilAbierto ? 'Cerrar menú' : 'Abrir menú'}
              className="p-2 rounded-lg hover:bg-slate-800 transition-colors"
            >
              {menuMovilAbierto ? (
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              ) : (
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              )}
            </button>

            {menuMovilAbierto && (
              <div
                id="menu-movil"
                className="absolute left-0 right-0 top-full bg-slate-900 border-t border-slate-700 shadow-lg px-4 py-4 flex flex-col gap-4 md:hidden"
              >
                <div role="search" className="flex items-center gap-2">
                  <input
                    type="search"
                    placeholder="Buscar productos..."
                    value={busqueda}
                    onChange={(e) => handleBusquedaChange(e.target.value)}
                    onKeyDown={handleBusquedaKeyDown}
                    aria-label="Buscar productos"
                    className="flex-1 min-w-0 bg-slate-800 border border-slate-700 rounded-full px-4 py-2 text-sm text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                  />
                  <button
                    type="button"
                    onClick={() => ejecutarBusqueda(busqueda, true)}
                    className="p-2 bg-blue-600 hover:bg-blue-500 rounded-full transition-colors flex items-center justify-center"
                    aria-label="Buscar"
                  >
                    <svg className="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-4.35-4.35M17 11a6 6 0 11-12 0 6 6 0 0112 0z" />
                    </svg>
                  </button>
                </div>

                <nav className="flex flex-col gap-1 font-medium">
                  <Link href="/" onClick={cerrarMenuMovil} className="py-2 hover:text-blue-400 transition-colors">
                    Catálogo
                  </Link>
                  <Link href="/favoritos" onClick={cerrarMenuMovil} className="py-2 hover:text-blue-400 transition-colors flex items-center justify-between">
                    <span>Favoritos</span>
                    {favoritesCount > 0 && (
                      <span className="px-2 py-0.5 text-xs font-bold bg-rose-500 text-white rounded-full">
                        {favoritesCount}
                      </span>
                    )}
                  </Link>
                  <Link href="/mis-compras" onClick={cerrarMenuMovil} className="py-2 hover:text-blue-400 transition-colors">
                    Mis Compras
                  </Link>
                  <Link href="#" onClick={cerrarMenuMovil} className="py-2 hover:text-blue-400 transition-colors">
                    Soporte
                  </Link>
                </nav>

                <div className="border-t border-slate-700 pt-3">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    Categorías
                  </p>
                  {categorias.length === 0 && !hayProductosGeneral ? (
                    <span className="block py-2 text-sm text-slate-400">Sin categorías</span>
                  ) : (
                    <div className="flex flex-col">
                      {categorias.map((cat) => (
                        <Link
                          key={cat.id}
                          href={`/?categoria_id=${cat.id}`}
                          onClick={cerrarMenuMovil}
                          className="py-2 text-sm text-slate-200 hover:text-blue-400 transition-colors"
                        >
                          {cat.nombre}
                        </Link>
                      ))}
                      {hayProductosGeneral && (
                        <Link
                          href="/?categoria=general"
                          onClick={cerrarMenuMovil}
                          className="py-2 text-sm text-slate-200 hover:text-blue-400 transition-colors"
                        >
                          General
                        </Link>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
