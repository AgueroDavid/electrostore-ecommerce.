'use client';

import { useEffect, useState, useCallback } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import CartPanel from '@/components/CartPanel';
import { API_URL } from '@/lib/config';
import { formatoARS } from '@/lib/format';
import type { Categoria, Producto } from '@/types';

export default function Home() {
  const [productos, setProductos] = useState<Producto[]>([]);
  const [cargando, setCargando] = useState(true);
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [categoriaActiva, setCategoriaActiva] = useState<number | 'Todas'>('Todas');
  const [busqueda, setBusqueda] = useState('');
  const { addToCart } = useCart();
  const searchParams = useSearchParams();
  const router = useRouter();

  const cargarCategorias = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/api/categorias`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data)) {
          setCategorias(data);
        }
      }
    } catch (error) {
      console.error("Error cargando categorías:", error);
    }
  }, []);

  const cargarProductos = useCallback(async (categoriaId?: number | 'Todas') => {
    setCargando(true);
    try {
      const params = new URLSearchParams();
      if (categoriaId && categoriaId !== 'Todas') {
        params.append('categoria_id', categoriaId.toString());
      }
      if (busqueda) {
        params.append('nombre', busqueda);
      }

      const res = await fetch(`${API_URL}/api/productos?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setProductos(data);
      }
    } catch (error) {
      console.error("Error cargando productos:", error);
    } finally {
      setCargando(false);
    }
  }, [busqueda]);

  useEffect(() => {
    cargarCategorias();
  }, [cargarCategorias]);

  useEffect(() => {
    const catParam = searchParams.get('categoria_id');
    if (catParam) {
      const catId = parseInt(catParam, 10);
      if (!isNaN(catId)) {
        setCategoriaActiva(catId);
        cargarProductos(catId);
      } else {
        setCategoriaActiva('Todas');
        cargarProductos();
      }
    } else {
      setCategoriaActiva('Todas');
      cargarProductos();
    }
  }, [searchParams, cargarProductos]);

  const handleCategoriaClick = (categoria: number | 'Todas') => {
    setCategoriaActiva(categoria);
    if (categoria === 'Todas') {
      router.push('/');
    } else {
      router.push(`/?categoria_id=${categoria}`);
    }
  };

  const handleBusquedaChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    setBusqueda(value);
    if (value) {
      setCategoriaActiva('Todas');
      router.push(`/?nombre=${encodeURIComponent(value)}`);
    } else {
      router.push('/');
    }
  };

  const getCategoriaNombre = (id: number | 'Todas') => {
    if (id === 'Todas') return 'Todas';
    const cat = categorias.find(c => c.id === id);
    return cat ? cat.nombre : 'Desconocida';
  };

  return (
    <div className="py-8 w-full max-w-[1600px] mx-auto px-4 lg:px-8 min-h-screen flex flex-col">

      <div className="mb-6 border-b border-gray-200 pb-4">
        <h2 className="text-3xl font-extrabold text-slate-900 mb-1">Catálogo de Tecnología</h2>
        <p className="text-sm text-gray-500">Encuentra smartphones, línea blanca y pequeños electrodomésticos.</p>
      </div>

      <div className="w-full max-w-xl mx-auto mb-6">
        <input
          type="text"
          placeholder="Buscar productos (ej. Samsung, Notebook...)"
          value={busqueda}
          onChange={handleBusquedaChange}
          className="w-full border border-gray-200 rounded-full px-6 py-3 text-base shadow-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
        />
      </div>

      <div className="flex flex-wrap justify-center gap-3 mb-8">
        <button
          onClick={() => handleCategoriaClick('Todas')}
          className={`px-4 py-2 rounded-full text-sm font-medium transition-colors ${
            categoriaActiva === 'Todas'
              ? 'bg-slate-900 text-white'
              : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
          }`}
        >
          Todas
        </button>
        {categorias.map((cat) => (
          <button
            key={cat.id}
            onClick={() => handleCategoriaClick(cat.id)}
            className={`px-4 py-2 rounded-full text-sm font-medium transition-colors ${
              categoriaActiva === cat.id
                ? 'bg-slate-900 text-white'
                : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
            }`}
          >
            {cat.nombre}
          </button>
        ))}
      </div>

      {cargando ? (
        <p className="text-center text-gray-500 my-16 text-sm">Cargando productos...</p>
      ) : productos.length === 0 ? (
        <p className="text-center text-gray-500 my-16 text-sm">
          {busqueda
            ? `No se encontraron productos que coincidan con "${busqueda}".`
            : categoriaActiva !== 'Todas'
            ? `No hay productos en la categoría ${getCategoriaNombre(categoriaActiva)}.`
            : 'No hay productos disponibles.'}
        </p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-5 min-h-[600px] min-h-[70vh]">
          {productos.map((producto) => (
            <Link key={producto.id} href={`/productos/${producto.id}`} className="group">
              <div className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden hover:shadow-lg transition-shadow flex flex-col group">

              <div className="h-44 bg-gray-50 flex items-center justify-center border-b border-gray-100 group-hover:bg-gray-100 transition-colors relative">
                <span className="text-gray-400 text-xs tracking-wider uppercase">[Imagen de Producto]</span>
                <span className="absolute top-2 left-2 text-[10px] uppercase tracking-wider font-bold text-slate-500 bg-slate-100 px-2 py-1 rounded-full">
                  {producto.categoria}
                </span>
              </div>

              <div className="p-4 flex flex-col flex-1 justify-between gap-3">
                <div>
                  <h3 className="font-semibold text-slate-800 text-base leading-tight mb-1 group-hover:text-blue-600 transition-colors">{producto.nombre}</h3>
                  <p className="text-blue-600 font-extrabold text-xl">{formatoARS(producto.precio)}</p>
                  <p className="text-xs text-gray-500 mt-1">Stock disponible: {producto.stock}</p>
                </div>

                <button
                  onClick={() => addToCart({ id: producto.id, nombre: producto.nombre, precio: producto.precio, stock: producto.stock })}
                  disabled={producto.stock === 0}
                  className={`w-full py-2 rounded-lg font-semibold text-sm transition-all shadow-sm ${
                    producto.stock === 0
                      ? 'bg-gray-300 text-gray-500 border border-gray-300 cursor-not-allowed'
                      : 'bg-white text-blue-600 border border-blue-600 hover:bg-blue-600 hover:text-white'
                  }`}
                >
                  {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
                </button>
              </div>
            </div>
            </Link>
          ))}
        </div>
      )}

      <CartPanel />
    </div>
  );
}