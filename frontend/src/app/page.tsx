'use client';

import { Suspense, useEffect, useState } from 'react';
import { useSearchParams, useRouter, usePathname } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import CartPanel from '@/components/CartPanel';
import ProductImagePlaceholder from '@/components/ProductImagePlaceholder';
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
  const [brokenImgIds, setBrokenImgIds] = useState<Set<number>>(() => new Set());
  const { addToCart } = useCart();
  const { categorias, hayProductosGeneral } = useCategorias();

  // La búsqueda vive solo en la URL (?q=...) que escribe el Navbar; el catálogo solo la lee.
  const qParam = searchParams.get('q');
  const q = qParam ? qParam.trim().toLowerCase() : '';

  // La categoría activa se deriva de la URL (fuente de verdad navegable)
  const categoriaVirtualParam = (searchParams.get('categoria') || '').trim().toLowerCase();
  const catParam = searchParams.get('categoria_id');
  const catIdParam = catParam !== null ? parseInt(catParam, 10) : NaN;
  const categoriaActiva: number | 'Todas' | 'General' =
    categoriaVirtualParam === 'general'
      ? 'General'
      : Number.isNaN(catIdParam)
        ? 'Todas'
        : catIdParam;

  // El ordenamiento también vive en la URL (?sort=price_asc, etc.)
  const sortParam = searchParams.get('sort');
  const sortActivo: SortValue = esSortValue(sortParam) ? sortParam : '';

  // El filtro por nombre (?q=) se aplica client-side sobre la lista ya cargada;
  // solo cambian categoría u ordenamiento, así que el fetch no depende de q.
  useEffect(() => {
    let ignore = false;
    const params = new URLSearchParams();
    if (categoriaActiva === 'General') {
      params.append('categoria', 'general');
    } else if (categoriaActiva !== 'Todas') {
      params.append('categoria_id', String(categoriaActiva));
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
  }, [categoriaActiva, sortActivo]);

  // Filtro dinámico por el parámetro q de la URL
  const productosFiltrados = q
    ? productos.filter((producto) => producto.nombre.toLowerCase().includes(q))
    : productos;

  const handleCategoriaClick = (categoria: number | 'Todas' | 'General') => {
    const params = new URLSearchParams(searchParams.toString());
    if (categoria === 'Todas') {
      params.delete('categoria_id');
      params.delete('categoria');
    } else if (categoria === 'General') {
      params.delete('categoria_id');
      params.set('categoria', 'general');
    } else {
      params.delete('categoria');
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

  const getCategoriaNombre = (id: number | 'Todas' | 'General') => {
    if (id === 'Todas') return 'Todas';
    if (id === 'General') return 'General';
    const cat = categorias.find(c => c.id === id);
    return cat ? cat.nombre : 'Desconocida';
  };

  return (
    <div className="py-6 w-full max-w-6xl mx-auto px-4 lg:px-6 min-h-screen flex flex-col">

      <div className="mb-5 border-b border-gray-200 pb-3.5">
        <h2 className="text-2xl font-extrabold text-slate-900 mb-0.5">Catálogo de Tecnología</h2>
        <p className="text-sm text-gray-500">Encuentra smartphones, línea blanca y pequeños electrodomésticos.</p>
      </div>

      <div className="flex flex-wrap justify-center gap-2 mb-3.5">
        <button
          onClick={() => handleCategoriaClick('Todas')}
          className={`px-3.5 py-1.5 rounded-full text-xs sm:text-sm font-medium transition-colors ${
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
            className={`px-3.5 py-1.5 rounded-full text-xs sm:text-sm font-medium transition-colors ${
              categoriaActiva === cat.id
                ? 'bg-slate-900 text-white'
                : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
            }`}
          >
            {cat.nombre}
          </button>
        ))}
        {(hayProductosGeneral || categoriaActiva === 'General') && (
          <button
            onClick={() => handleCategoriaClick('General')}
            className={`px-3.5 py-1.5 rounded-full text-xs sm:text-sm font-medium transition-colors ${
              categoriaActiva === 'General'
                ? 'bg-slate-900 text-white'
                : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
            }`}
          >
            General
          </button>
        )}
      </div>

      <div className="flex flex-col md:flex-row md:justify-end items-stretch md:items-center gap-2.5 mb-6">
        <label htmlFor="ordenar-productos" className="text-xs sm:text-sm font-medium text-slate-600 md:text-right">
          Ordenar por:
        </label>
        <select
          id="ordenar-productos"
          value={sortActivo}
          onChange={handleSortChange}
          className="w-full md:w-auto h-9 border border-gray-200 rounded-lg px-3 text-sm text-slate-700 bg-white shadow-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all cursor-pointer"
        >
          {SORT_OPTIONS.map((opcion) => (
            <option key={opcion.value} value={opcion.value}>
              {opcion.label}
            </option>
          ))}
        </select>
      </div>

      {cargando ? (
        <p className="text-center text-gray-500 my-10 text-sm">Cargando productos...</p>
      ) : productosFiltrados.length === 0 ? (
        <p className="text-center text-gray-500 my-10 text-sm">
          {qParam
            ? `No se encontraron productos que coincidan con "${qParam}".`
            : categoriaActiva !== 'Todas'
            ? `No hay productos en la categoría ${getCategoriaNombre(categoriaActiva)}.`
            : 'No hay productos disponibles.'}
        </p>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
          {productosFiltrados.map((producto) => {
            const portada = producto.imagenes && producto.imagenes.length > 0 ? producto.imagenes[0] : null;
            const imagenRota = portada ? brokenImgIds.has(portada.id) : false;
            return (
              <Link key={producto.id} href={`/productos/${producto.id}`} className="group w-full flex">
                <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden hover:shadow-md hover:border-blue-200 transition-all flex flex-col w-full">
                  <div className="aspect-square max-h-40 w-full bg-slate-50 flex items-center justify-center border-b border-slate-100 group-hover:bg-slate-100/70 transition-colors relative overflow-hidden p-2.5">
                    {portada && !imagenRota ? (
                      <img
                        src={`${API_URL}${portada.url}`}
                        alt={producto.nombre}
                        onError={() =>
                          setBrokenImgIds((prev) => {
                            const next = new Set(prev);
                            next.add(portada.id);
                            return next;
                          })
                        }
                        className="w-full h-full object-contain group-hover:scale-105 transition-transform duration-300"
                      />
                    ) : (
                      <ProductImagePlaceholder compact />
                    )}
                    <span className="absolute top-2 left-2 text-[10px] uppercase tracking-wider font-bold text-slate-600 bg-white/90 border border-slate-200/80 px-2 py-0.5 rounded-full">
                      {producto.categoria}
                    </span>
                  </div>

                  <div className="p-3 flex flex-col flex-1 gap-2">
                    <div className="flex-1">
                      <h3 className="font-semibold text-slate-800 text-sm leading-snug line-clamp-2 min-h-[2.5rem] group-hover:text-blue-600 transition-colors">
                        {producto.nombre}
                      </h3>
                      <p className="text-blue-600 font-extrabold text-lg mt-1 tabular-nums">
                        {formatoARS(producto.precio)}
                      </p>
                      <p className="text-[11px] text-slate-500 mt-0.5">
                        {producto.stock === 0
                          ? 'Sin stock'
                          : producto.stock < 5
                            ? `¡Últimas ${producto.stock} u.!`
                            : `Stock: ${producto.stock} u.`}
                      </p>
                    </div>

                    <button
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        addToCart({ id: producto.id, nombre: producto.nombre, precio: producto.precio, stock: producto.stock });
                      }}
                      disabled={producto.stock === 0}
                      className={`w-full mt-auto py-1.5 px-2.5 rounded-lg font-semibold text-xs transition-all ${
                        producto.stock === 0
                          ? 'bg-slate-200 text-slate-500 cursor-not-allowed'
                          : 'bg-white text-blue-600 border border-blue-600 hover:bg-blue-600 hover:text-white'
                      }`}
                    >
                      {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
                    </button>
                  </div>
                </div>
              </Link>
            );
          })}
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
