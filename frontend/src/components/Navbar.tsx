'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import CartButton from '@/components/CartButton';
import { useCategorias } from '@/context/CategoriasContext';

export default function Navbar() {
  const { categorias } = useCategorias();
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) return;

    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsOpen(false);
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isOpen]);

  return (
    <header className="bg-slate-900 text-white shadow-md sticky top-0 z-40">
      <div className="max-w-[1600px] mx-auto px-4 lg:px-8 h-16 flex items-center justify-between">
        <Link href="/" className="text-2xl font-extrabold tracking-tight hover:text-blue-400 transition-colors">
          ElectroStore
        </Link>

        <nav className="hidden md:flex gap-8 font-medium">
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
                {categorias.length === 0 ? (
                  <span className="block px-4 py-2 text-sm text-slate-400">Sin categorías</span>
                ) : (
                  categorias.map((cat) => (
                    <Link
                      key={cat.id}
                      href={`/?categoria_id=${cat.id}`}
                      onClick={() => setIsOpen(false)}
                      className="block px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 hover:text-blue-600 transition-colors"
                    >
                      {cat.nombre}
                    </Link>
                  ))
                )}
              </div>
            )}
          </div>

          <Link href="/mis-pedidos" className="hover:text-blue-400 transition-colors">
            Mis Pedidos
          </Link>
          <Link href="#" className="hover:text-blue-400 transition-colors">
            Soporte
          </Link>
        </nav>

        <div className="flex items-center">
          <CartButton />
        </div>
      </div>
    </header>
  );
}