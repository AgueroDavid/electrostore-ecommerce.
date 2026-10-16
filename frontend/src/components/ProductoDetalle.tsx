'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import CartPanel from '@/components/CartPanel';
import { API_URL } from '@/lib/config';
import { formatoARS } from '@/lib/format';
import type { Producto } from '@/types';

export default function ProductoDetalle({ producto }: { producto: Producto }) {
  const { addToCart, setIsCartOpen } = useCart();
  const imagenes = producto.imagenes ?? [];
  const [indiceActivo, setIndiceActivo] = useState(0);

  const handleAgregarCarrito = (e: React.MouseEvent<HTMLButtonElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (producto.stock === 0) return;
    addToCart({
      id: producto.id,
      nombre: producto.nombre,
      precio: producto.precio,
      stock: producto.stock,
    });
    setIsCartOpen(true);
  };

  return (
    <main className="max-w-6xl mx-auto px-4 py-8">
      <Link
        href="/"
        className="inline-flex items-center gap-2 text-sm text-blue-600 hover:text-blue-700 transition-colors mb-8"
      >
        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
        </svg>
        Volver al catálogo
      </Link>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-8">
        {/* Columna Izquierda: Imagen + Categoría/Nombre/Precio */}
        <div className="md:col-span-5">
          <div className="w-full max-w-sm mx-auto h-72 bg-gray-50 rounded-2xl p-4 flex items-center justify-center overflow-hidden">
            {imagenes.length > 0 ? (
              <img
                src={`${API_URL}${imagenes[indiceActivo]?.url}`}
                alt={producto.nombre}
                className="w-full h-full object-contain"
              />
            ) : (
              <div className="w-full h-full bg-gradient-to-br from-gray-100 to-gray-200 rounded-xl flex items-center justify-center object-contain max-h-full">
                <span className="text-gray-400 text-xs tracking-wider uppercase text-center">[Imagen del Producto]</span>
              </div>
            )}
          </div>

          {imagenes.length > 1 && (
            <div className="flex flex-wrap justify-center gap-3 mt-4 max-w-sm mx-auto">
              {imagenes.map((img, idx) => (
                <button
                  key={img.id}
                  type="button"
                  onClick={() => setIndiceActivo(idx)}
                  aria-label={`Ver imagen ${idx + 1}`}
                  className={`w-16 h-16 rounded-lg overflow-hidden border-2 bg-gray-50 transition-colors ${
                    idx === indiceActivo ? 'border-blue-600' : 'border-transparent hover:border-gray-300'
                  }`}
                >
                  <img
                    src={`${API_URL}${img.url}`}
                    alt={`${producto.nombre} imagen ${idx + 1}`}
                    className="w-full h-full object-cover"
                  />
                </button>
              ))}
            </div>
          )}

          <div className="text-center max-w-sm mx-auto">
            <p className="text-sm text-gray-500 mt-6 uppercase tracking-wide">
              {producto.categoria}
            </p>

            <h1 className="text-2xl font-semibold text-gray-900 mt-1">
              {producto.nombre}
            </h1>

            <p className="text-3xl font-bold text-blue-600 mt-2">
              {formatoARS(producto.precio)}
            </p>
          </div>
        </div>

        {/* Columna Derecha: Descripción + Stock + Botón anclado al fondo */}
        <div className="md:col-span-7 flex flex-col h-full">
          <div>
            <h2 className="text-lg font-bold text-slate-900 mb-2">Descripción</h2>
            <p className="text-gray-700 whitespace-pre-wrap leading-relaxed">
              {producto.descripcion || 'Sin descripción disponible.'}
            </p>
          </div>

          <div className="mt-auto pt-6 flex flex-col gap-4">
            <p className={`text-sm font-medium ${producto.stock > 0 ? 'text-green-600' : 'text-red-600'}`}>
              {producto.stock > 0 ? `Stock disponible: ${producto.stock} unidades` : 'Sin stock'}
            </p>

            <button
              onClick={handleAgregarCarrito}
              disabled={producto.stock === 0}
              className={`w-full py-4 rounded-xl font-bold text-lg transition-all ${
                producto.stock === 0
                  ? 'bg-gray-300 text-gray-500 cursor-not-allowed'
                  : 'bg-blue-600 text-white hover:bg-blue-700 hover:shadow-lg'
              }`}
            >
              {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
            </button>
          </div>
        </div>
      </div>

      <CartPanel />
    </main>
  );
}