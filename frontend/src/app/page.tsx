'use client';

import { Suspense, useEffect, useState } from 'react';
import { useSearchParams, useRouter, usePathname } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import CartPanel from '@/components/CartPanel';
import { useCategorias } from '@/context/CategoriasContext';
import { API_URL } from '@/lib/config';
import { formatoARS } from '@/lib/format';
import type { Producto } from '@/types';

const SORT_OPTIONS = [
  { value: '', label: 'Relevancia' },
  { value: 'price_asc', label: 'Menor a Mayor Precio' },
  { value: 'price_desc', label: 'Mayor a Menor Precio' },
  { value: 'newest', label: 'Últimos Ingresos' },
] as const;

type SortValue = (typeof SORT_OPTIONS)[number]['value'];

const esSortValue = (valor: string | null): valor is SortValue =>
  SORT_OPTIONS.some((op) => op.value === valor);

function CatalogoContent() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  const [productos, setProductos] = useState<Producto[]>([]);
  const [cargando, setCargando] = useState(true);
  const [busqueda, setBusqueda] = useState(() => searchParams.get('q') ?? '');
  const [busquedaDebounced, setBusquedaDebounced] = useState('');
  const { addToCart } = useCart();
  const { categorias } = useCategorias();

  // La búsqueda también puede llegar desde la barra del Navbar (?q=...).
  // Ajuste en render (patrón de React) en vez de setState dentro de un effect.
  const qParam = searchParams.get('q');
  const [qAplicado, setQAplicado] = useState<string | null>(qParam);
  if (qParam !== qAplicado) {
    setQAplicado(qParam);
    setBusqueda(qParam ?? '');
  }

  // La categoría activa se deriva de la URL (fuente de verdad navegable)
  const catParam = searchParams.get('categoria_id');
  const catIdParam = catParam !== null ? parseInt(catParam, 10) : NaN;
  const categoriaActiva: number | 'Todas' = Number.isNaN(catIdParam) ? 'Todas' : catIdParam;

  // El ordenamiento también vive en la URL (?sort=price_asc, etc.)
  const sortParam = searchParams.get('sort');
  const sortActivo: SortValue = esSortValue(sortParam) ? sortParam : '';

  // Debounce de la búsqueda (~300ms) para no disparar un fetch por tecla
  useEffect(() => {
    const timeout = setTimeout(() => setBusquedaDebounced(busqueda.trim()), 300);
    return () => clearTimeout(timeout);
  }, [busqueda]);

  useEffect(() => {
    let ignore = false;
    const params = new URLSearchParams();
    if (categoriaActiva !== 'Todas') {
      params.append('categoria_id', String(categoriaActiva));
    }
    if (busquedaDebounced) {
      params.append('nombre', busquedaDebounced);
    }
    if (sortActivo) {
      params.append('sort', sortActivo);
    }

    fetch(`${API_URL}/api/productos?${params.toString()}`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        if (!ignore && Array.isArray(data)) setProductos(data);
      })
      .catch((error) => console.error('Error cargando productos:', error))
      .finally(() => {
        if (!ignore) setCargando(false);
      });

    return () => {
      ignore = true;
    };
  }, [categoriaActiva, busquedaDebounced, sortActivo]);

  const handleCategoriaClick = (categoria: number | 'Todas') => {
    const params = new URLSearchParams(searchParams.toString());
    if (categoria === 'Todas') {
      params.delete('categoria_id');
    } else {
      params.set('categoria_id', String(categoria));
    }
    const query = params.toString();
    router.push(query ? `${pathname}?${query}` : pathname);
  };

  const handleSortChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const nuevoSort = e.target.value;
    const params = new URLSearchParams(searchParams.toString());
    if (nuevoSort) {
      params.set('sort', nuevoSort);
    } else {
      params.delete('sort');
    }
    const query = params.toString();
    router.push(query ? `${pathname}?${query}` : pathname);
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
          onChange={(e) => setBusqueda(e.target.value)}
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

      <div className="flex flex-col md:flex-row md:justify-end items-stretch md:items-center gap-3 mb-6">
        <label htmlFor="ordenar-productos" className="text-sm font-medium text-slate-600 md:text-right">
          Ordenar por:
        </label>
        <select
          id="ordenar-productos"
          value={sortActivo}
          onChange={handleSortChange}
          className="w-full md:w-auto border border-gray-200 rounded-lg px-4 py-2 text-sm text-slate-700 bg-white shadow-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all cursor-pointer"
        >
          {SORT_OPTIONS.map((opcion) => (
            <option key={opcion.value} value={opcion.value}>
              {opcion.label}
            </option>
          ))}
        </select>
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
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-6">
          {productos.map((producto) => (
            <Link key={producto.id} href={`/productos/${producto.id}`} className="group w-full">
              <div className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden hover:shadow-lg transition-shadow flex flex-col w-full">

              <div className="h-44 bg-gray-50 flex items-center justify-center border-b border-gray-100 group-hover:bg-gray-100 transition-colors relative overflow-hidden">
                {producto.imagenes && producto.imagenes.length > 0 ? (
                  <img
                    src={`${API_URL}${producto.imagenes[0].url}`}
                    alt={producto.nombre}
                    className="w-full h-full object-contain p-2"
                  />
                ) : (
                  <span className="text-gray-400 text-xs tracking-wider uppercase">[Imagen de Producto]</span>
                )}
                <span className="absolute top-2 left-2 text-[10px] uppercase tracking-wider font-bold text-slate-500 bg-slate-100 px-2 py-1 rounded-full">
                  {producto.categoria}
                </span>
              </div>

              <div className="p-4 flex flex-col gap-3">
                <div>
                  <div className="min-h-[2.75rem]">
                    <h3 className="font-semibold text-slate-800 text-base leading-snug line-clamp-2 group-hover:text-blue-600 transition-colors">{producto.nombre}</h3>
                  </div>
                  <p className="text-blue-600 font-extrabold text-xl mt-1">{formatoARS(producto.precio)}</p>
                  <p className="text-xs text-gray-500 mt-1">Stock disponible: {producto.stock}</p>
                </div>

                <button
                  onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    addToCart({ id: producto.id, nombre: producto.nombre, precio: producto.precio, stock: producto.stock });
                  }}
                  className={`w-full mt-auto py-2 rounded-lg font-semibold text-sm transition-all shadow-sm ${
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

export default function Home() {
  return (
    <Suspense
      fallback={<div className="py-16 text-center text-gray-500 text-sm">Cargando catálogo...</div>}
    >
      <CatalogoContent />
    </Suspense>
  );
}
