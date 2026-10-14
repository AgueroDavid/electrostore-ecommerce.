'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import CartButton from '@/components/CartButton';
import { API_URL } from '@/lib/config';
import type { Categoria } from '@/types';

export default function Navbar() {
  const [categorias, setCategorias] = useState<Categoria[]>([]);

  useEffect(() => {
    fetch(`${API_URL}/api/categorias`)
      .then(res => res.json())
      .then(data => {
        if (Array.isArray(data)) {
          setCategorias(data);
        }
      })
      .catch(() => {});
  }, []);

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

          {/* Dropdown con group/group-hover - sin JS state */}
          <div className="relative group">
            <button className="hover:text-blue-400 transition-colors flex items-center gap-1">
              Categorías
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>

            {/* Menú: sin mt-2, usa pt-2 para separación visual sin gap */}
            <div className="absolute left-0 top-full w-56 bg-white rounded-lg shadow-lg border border-slate-100 py-2 z-50 opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-150 pt-2">
              {categorias.map((cat) => (
                <Link
                  key={cat.id}
                  href={`/?categoria_id=${cat.id}`}
                  className="block px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 hover:text-blue-600 transition-colors"
                >
                  {cat.nombre}
                </Link>
              ))}
            </div>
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