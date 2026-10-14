import { Metadata } from 'next';
import { notFound } from 'next/navigation';
import Link from 'next/link';
import { API_URL } from '@/lib/config';
import { formatoARS } from '@/lib/format';
import type { Producto } from '@/types';

async function getProducto(id: string): Promise<Producto | null> {
  try {
    const res = await fetch(`${API_URL}/api/productos/${id}`, {
      next: { revalidate: 60 },
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

interface PageProps {
  params: Promise<{ id: string }>;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { id } = await params;
  const producto = await getProducto(id);
  if (!producto) return { title: 'Producto no encontrado' };
  return {
    title: `${producto.nombre} | ElectroStore`,
    description: producto.descripcion ? producto.descripcion.slice(0, 160) : `Compra ${producto.nombre} al mejor precio`,
  };
}

export default async function ProductoPage({ params }: PageProps) {
  const { id } = await params;
  const producto = await getProducto(id);

  if (!producto) notFound();

  return (
    <main className="py-8 w-full max-w-[1600px] mx-auto px-4 lg:px-8">
      <div className="mb-6">
        <Link
          href="/"
          className="inline-flex items-center gap-2 text-sm text-blue-600 hover:text-blue-700 transition-colors mb-6"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
          </svg>
          Volver al catálogo
        </Link>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-8">
        {/* Columna Izquierda: Imagen, Info, Botón (1/5 = 20% en lg, apilado en móvil) */}
        <div className="lg:col-span-1 space-y-6">
          {/* Imagen del producto (placeholder) - más pequeño */}
          <div className="bg-gray-100 rounded-2xl aspect-[4/3] flex items-center justify-center overflow-hidden">
            <div className="w-full h-full bg-gradient-to-br from-gray-100 to-gray-200 flex items-center justify-center">
              <span className="text-gray-400 text-xs tracking-wider uppercase">[Imagen del Producto]</span>
            </div>
          </div>

          {/* Categoría, Título, Precio */}
          <div className="space-y-4">
            <p className="text-sm font-medium text-gray-500 uppercase tracking-wider mb-1">{producto.categoria}</p>
            <h1 className="text-2xl font-bold text-slate-900 mb-2">{producto.nombre}</h1>
            <p className="text-blue-600 font-extrabold text-2xl mb-4">{formatoARS(producto.precio)}</p>

            {/* Stock */}
            <p className="text-sm text-gray-500 mb-4">Stock disponible: {producto.stock} unidades</p>

            {/* Botón Agregar al Carrito */}
            <div className="pt-4 border-t border-gray-200">
              <button
                disabled={producto.stock === 0}
                className={`w-full py-4 rounded-xl font-bold text-base transition-all shadow-sm transition-colors ${
                  producto.stock === 0
                    ? 'bg-gray-300 text-gray-500 cursor-not-allowed'
                    : 'bg-blue-600 text-white hover:bg-blue-700'
                }`}
              >
                {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
              </button>
            </div>
          </div>
        </div>

        {/* Columna Derecha: Solo Descripción */}
        <div className="lg:col-span-4">
          {producto.descripcion && (
            <div className="mt-8 mb-6">
              <h3 className="text-lg font-bold text-slate-900 mb-3">Acerca de este producto</h3>
              <div className="text-slate-700 whitespace-pre-wrap leading-relaxed text-base">
                {producto.descripcion}
              </div>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}