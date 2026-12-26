'use client';

import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams, useRouter, usePathname } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import CartPanel from '@/components/CartPanel';
import CatalogFiltersSidebar, {
  CATALOG_SORT_OPTIONS,
  type BrandFacetItem,
  type CatalogSortValue,
} from '@/components/CatalogFiltersSidebar';
import FavoriteButton from '@/components/FavoriteButton';
import HeroBannerCarousel from '@/components/HeroBannerCarousel';
import ProductImagePlaceholder from '@/components/ProductImagePlaceholder';
import { useCategorias } from '@/context/CategoriasContext';
import { API_URL, resolveImageUrl } from '@/lib/config';
import {
  CUOTAS_SIN_INTERES_OPCIONES,
  calcularPrecioSinImpuestos,
  formatoARS,
  normalizarMarcaVisible,
} from '@/lib/format';
import {
  obtenerResumenCuotasProducto,
  useConfigPagos,
} from '@/lib/useConfigPagos';
import type { Producto } from '@/types';

const esSortValue = (valor: string | null): valor is CatalogSortValue =>
  CATALOG_SORT_OPTIONS.some((op) => op.value === valor);

function parsearCuotasParam(raw: string | null): number[] {
  if (!raw) return [];
  const permitidas = new Set<number>(CUOTAS_SIN_INTERES_OPCIONES);
  return Array.from(
    new Set(
      raw
        .split(',')
        .map((t) => Number(t.trim()))
        .filter((n) => Number.isInteger(n) && permitidas.has(n))
    )
  ).sort((a, b) => a - b);
}

function parsearListaTextoParam(raw: string | null): string[] {
  if (!raw) return [];
  return Array.from(
    new Set(
      raw
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean)
    )
  );
}

function CatalogoContent() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  const [productos, setProductos] = useState<Producto[]>([]);
  const [cargando, setCargando] = useState(true);
  const [brokenImgIds, setBrokenImgIds] = useState<Set<number>>(() => new Set());
  const [drawerAbierto, setDrawerAbierto] = useState(false);

  const { addToCart } = useCart();
  const { categorias, hayProductosGeneral } = useCategorias();
  const configPagos = useConfigPagos();
  const cuotasSinInteresOpcionesCuenta = useMemo(
    () =>
      configPagos.cuotas_disponibles.filter(
        (c) => c > 1 && c <= configPagos.max_cuotas_sin_interes_cuenta
      ),
    [configPagos]
  );
  const hayCuotasSinInteres = cuotasSinInteresOpcionesCuenta.length > 0;

  // Lectura de parámetros de URL (fuente de verdad navegable)
  const qParam = searchParams.get('q');
  const q = qParam ? qParam.trim().toLowerCase() : '';

  const categoriaVirtualParam = (searchParams.get('categoria') || '').trim().toLowerCase();
  const catParam = searchParams.get('categoria_id');
  const catIdParam = catParam !== null ? parseInt(catParam, 10) : NaN;
  const categoriaPorNombre = useMemo(() => {
    if (!categoriaVirtualParam || categoriaVirtualParam === 'general') return null;
    return (
      categorias.find((c) => c.nombre.trim().toLowerCase() === categoriaVirtualParam)?.id ?? null
    );
  }, [categorias, categoriaVirtualParam]);
  const categoriaActiva: number | 'Todas' | 'General' =
    categoriaVirtualParam === 'general'
      ? 'General'
      : !Number.isNaN(catIdParam)
        ? catIdParam
        : categoriaPorNombre !== null
          ? categoriaPorNombre
          : 'Todas';

  const sortParam = searchParams.get('sort') ?? searchParams.get('orden');
  const sortActivo: CatalogSortValue = esSortValue(sortParam) ? sortParam : '';

  const soloCuotas = searchParams.get('solo_cuotas') === 'true';
  const envioGratis = searchParams.get('envio_gratis') === 'true';
  const retiroInmediato = searchParams.get('en_stock') === 'true';
  const cuotasSeleccionadas = useMemo(
    () => parsearCuotasParam(searchParams.get('cuotas')),
    [searchParams]
  );
  const marcasSeleccionadas = useMemo(
    () => parsearListaTextoParam(searchParams.get('marca')),
    [searchParams]
  );
  const precioMinParam = searchParams.get('precio_min') ?? '';
  const precioMaxParam = searchParams.get('precio_max') ?? '';

  // Cerrar drawer mobile con Escape
  useEffect(() => {
    if (!drawerAbierto) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDrawerAbierto(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerAbierto]);

  // Carga del universo base por categoría activa (para calcular facetas y contadores en vivo)
  useEffect(() => {
    let ignore = false;
    const params = new URLSearchParams();
    if (categoriaActiva === 'General') {
      params.append('categoria', 'general');
    } else if (categoriaActiva !== 'Todas') {
      params.append('categoria_id', String(categoriaActiva));
    }

    fetch(`${API_URL}/api/productos?${params.toString()}`, { cache: 'no-store' })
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
  }, [categoriaActiva]);

  // Actualización centralizada de query params en URL
  const actualizarParams = useCallback(
    (mutator: (params: URLSearchParams) => void) => {
      const params = new URLSearchParams(searchParams.toString());
      mutator(params);
      const query = params.toString();
      router.push(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [searchParams, router, pathname]
  );

  // Predicado reusable de filtros (AND entre secciones, OR dentro de cuotas y marcas)
  const coincideFiltros = useCallback(
    (
      producto: Producto,
      opciones?: { omitirCuotas?: boolean; omitirMarcas?: boolean }
    ): boolean => {
      const resumenCuotas = obtenerResumenCuotasProducto(
        producto.precio,
        producto,
        configPagos
      );
      if (q && !producto.nombre.toLowerCase().includes(q)) return false;
      if (hayCuotasSinInteres && soloCuotas && resumenCuotas.cuotasSinInteresEfectivas <= 1) {
        return false;
      }
      if (envioGratis && !producto.envio_gratis) return false;
      if (retiroInmediato && producto.stock <= 0) return false;

      if (precioMinParam !== '') {
        const minVal = Number(precioMinParam);
        if (Number.isFinite(minVal) && minVal >= 0 && producto.precio < minVal) {
          return false;
        }
      }
      if (precioMaxParam !== '') {
        const maxVal = Number(precioMaxParam);
        if (Number.isFinite(maxVal) && maxVal >= 0 && producto.precio > maxVal) {
          return false;
        }
      }

      if (hayCuotasSinInteres && !opciones?.omitirCuotas && cuotasSeleccionadas.length > 0) {
        if (!cuotasSeleccionadas.includes(resumenCuotas.cuotasSinInteresEfectivas)) {
          return false;
        }
      }

      if (!opciones?.omitirMarcas && marcasSeleccionadas.length > 0) {
        const marcaProd = normalizarMarcaVisible(producto.marca);
        if (!marcasSeleccionadas.includes(marcaProd)) {
          return false;
        }
      }

      return true;
    },
    [
      q,
      hayCuotasSinInteres,
      configPagos,
      soloCuotas,
      envioGratis,
      retiroInmediato,
      precioMinParam,
      precioMaxParam,
      cuotasSeleccionadas,
      marcasSeleccionadas,
    ]
  );

  // Productos filtrados y ordenados
  const productosFiltrados = useMemo(() => {
    const lista = productos.filter((p) => coincideFiltros(p));
    if (sortActivo === 'price_asc') {
      return [...lista].sort((a, b) => a.precio - b.precio);
    }
    if (sortActivo === 'price_desc') {
      return [...lista].sort((a, b) => b.precio - a.precio);
    }
    if (sortActivo === 'newest') {
      return [...lista].sort((a, b) => b.id - a.id);
    }
    return lista;
  }, [productos, coincideFiltros, sortActivo]);

  // Contadores dinámicos de FORMAS DE PAGO (sin auto-excluirse)
  const cuotasCounts = useMemo(() => {
    const mapa: Record<number, number> = { 3: 0, 6: 0, 9: 0, 12: 0, 18: 0 };
    if (!hayCuotasSinInteres) return mapa;
    for (const p of productos) {
      if (!coincideFiltros(p, { omitirCuotas: true })) continue;
      const c = obtenerResumenCuotasProducto(p.precio, p, configPagos).cuotasSinInteresEfectivas;
      if (c in mapa) mapa[c] += 1;
    }
    return mapa;
  }, [productos, coincideFiltros, hayCuotasSinInteres, configPagos]);

  // Marcas dinámicas con contador (N), ordenadas por cantidad descendente
  const marcasDisponibles = useMemo<BrandFacetItem[]>(() => {
    const conteo = new Map<string, number>();
    for (const p of productos) {
      if (!coincideFiltros(p, { omitirMarcas: true })) continue;
      const nombre = normalizarMarcaVisible(p.marca);
      conteo.set(nombre, (conteo.get(nombre) ?? 0) + 1);
    }
    // Asegurar que las marcas ya seleccionadas en URL permanezcan visibles para poder desmarcarlas
    for (const m of marcasSeleccionadas) {
      if (!conteo.has(m)) conteo.set(m, 0);
    }
    return Array.from(conteo.entries())
      .map(([nombre, count]) => ({ nombre, count }))
      .sort((a, b) => b.count - a.count || a.nombre.localeCompare(b.nombre, 'es'));
  }, [productos, coincideFiltros, marcasSeleccionadas]);

  // Handlers de filtros
  const handleCategoriaClick = (categoria: number | 'Todas' | 'General') => {
    actualizarParams((params) => {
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
    });
  };

  const handleSortChange = (nuevoSort: CatalogSortValue) => {
    actualizarParams((params) => {
      params.delete('orden');
      if (nuevoSort) params.set('sort', nuevoSort);
      else params.delete('sort');
    });
  };

  const handleToggleBoolParam = (key: 'solo_cuotas' | 'envio_gratis' | 'en_stock', actual: boolean) => {
    actualizarParams((params) => {
      if (actual) params.delete(key);
      else params.set(key, 'true');
    });
  };

  const handleToggleCuota = (cuota: number) => {
    actualizarParams((params) => {
      const next = cuotasSeleccionadas.includes(cuota)
        ? cuotasSeleccionadas.filter((c) => c !== cuota)
        : [...cuotasSeleccionadas, cuota].sort((a, b) => a - b);
      if (next.length > 0) params.set('cuotas', next.join(','));
      else params.delete('cuotas');
    });
  };

  const handleAplicarPrecio = (min: string, max: string) => {
    actualizarParams((params) => {
      if (min) params.set('precio_min', min);
      else params.delete('precio_min');
      if (max) params.set('precio_max', max);
      else params.delete('precio_max');
    });
  };

  const handleToggleMarca = (marca: string) => {
    actualizarParams((params) => {
      const next = marcasSeleccionadas.includes(marca)
        ? marcasSeleccionadas.filter((m) => m !== marca)
        : [...marcasSeleccionadas, marca];
      if (next.length > 0) params.set('marca', next.join(','));
      else params.delete('marca');
    });
  };

  const handleLimpiarFiltros = () => {
    actualizarParams((params) => {
      params.delete('solo_cuotas');
      params.delete('envio_gratis');
      params.delete('en_stock');
      params.delete('cuotas');
      params.delete('precio_min');
      params.delete('precio_max');
      params.delete('marca');
    });
  };

  // Chips removibles de filtros activos
  const chipsActivos = useMemo(() => {
    const chips: Array<{ id: string; label: string; onRemove: () => void }> = [];
    if (hayCuotasSinInteres && soloCuotas) {
      chips.push({
        id: 'solo_cuotas',
        label: 'Cuotas sin interés',
        onRemove: () => handleToggleBoolParam('solo_cuotas', true),
      });
    }
    if (envioGratis) {
      chips.push({
        id: 'envio_gratis',
        label: 'Envío gratis',
        onRemove: () => handleToggleBoolParam('envio_gratis', true),
      });
    }
    if (retiroInmediato) {
      chips.push({
        id: 'en_stock',
        label: 'Retiro inmediato',
        onRemove: () => handleToggleBoolParam('en_stock', true),
      });
    }
    if (hayCuotasSinInteres) {
      for (const c of cuotasSeleccionadas) {
        chips.push({
          id: `cuota-${c}`,
          label: `${c} cuotas sin interés`,
          onRemove: () => handleToggleCuota(c),
        });
      }
    }
    if (precioMinParam || precioMaxParam) {
      const minTxt = precioMinParam ? formatoARS(Number(precioMinParam)) : 'Min';
      const maxTxt = precioMaxParam ? formatoARS(Number(precioMaxParam)) : 'Max';
      chips.push({
        id: 'precio',
        label: `Precio: ${minTxt} - ${maxTxt}`,
        onRemove: () => handleAplicarPrecio('', ''),
      });
    }
    for (const m of marcasSeleccionadas) {
      chips.push({
        id: `marca-${m}`,
        label: `Marca: ${m}`,
        onRemove: () => handleToggleMarca(m),
      });
    }
    return chips;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    hayCuotasSinInteres,
    soloCuotas,
    envioGratis,
    retiroInmediato,
    cuotasSeleccionadas,
    precioMinParam,
    precioMaxParam,
    marcasSeleccionadas,
  ]);

  const getCategoriaNombre = (id: number | 'Todas' | 'General') => {
    if (id === 'Todas') return 'Todas';
    if (id === 'General') return 'General';
    const cat = categorias.find((c) => c.id === id);
    return cat ? cat.nombre : 'Desconocida';
  };

  const sidebarProps = {
    totalResultados: productosFiltrados.length,
    sortActivo,
    onSortChange: handleSortChange,
    mostrarFiltrosCuotas: hayCuotasSinInteres,
    cuotasOpciones: cuotasSinInteresOpcionesCuenta,
    soloCuotas,
    onToggleSoloCuotas: () => handleToggleBoolParam('solo_cuotas', soloCuotas),
    envioGratis,
    onToggleEnvioGratis: () => handleToggleBoolParam('envio_gratis', envioGratis),
    retiroInmediato,
    onToggleRetiroInmediato: () => handleToggleBoolParam('en_stock', retiroInmediato),
    cuotasSeleccionadas,
    cuotasCounts,
    onToggleCuota: handleToggleCuota,
    precioMin: precioMinParam,
    precioMax: precioMaxParam,
    onAplicarPrecio: handleAplicarPrecio,
    marcasDisponibles,
    marcasSeleccionadas,
    onToggleMarca: handleToggleMarca,
  };

  return (
    <div className="py-6 w-full max-w-6xl mx-auto px-4 lg:px-6 min-h-screen flex flex-col">
      {/* Carrusel de banners promocionales (se oculta si no hay activos o hay búsqueda por texto) */}
      <HeroBannerCarousel oculto={Boolean(q)} />

      {/* Encabezado */}
      <div className="mb-4 border-b border-gray-200 pb-3.5">
        <h2 className="text-2xl font-extrabold text-slate-900 mb-0.5">Catálogo de Tecnología</h2>
        <p className="text-sm text-gray-500">
          Encuentra smartphones, línea blanca y pequeños electrodomésticos.
        </p>
      </div>

      {/* Pills rápidas de categorías (incluyendo General cuando corresponda) */}
      <div className="flex flex-wrap justify-center gap-2 mb-5">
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

      {/* Barra móvil (< lg): botón Filtros con contador + contador resultados */}
      <div className="flex lg:hidden items-center justify-between gap-3 mb-4">
        <button
          type="button"
          onClick={() => setDrawerAbierto(true)}
          className="inline-flex items-center gap-2 h-9 px-3.5 rounded-lg bg-white border border-slate-200 text-xs font-semibold text-slate-800 shadow-xs hover:bg-slate-50"
        >
          <svg className="w-4 h-4 text-slate-600" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z" />
          </svg>
          <span>Filtros</span>
          {chipsActivos.length > 0 && (
            <span className="px-1.5 py-0.5 text-[10px] font-bold bg-blue-600 text-white rounded-full">
              {chipsActivos.length}
            </span>
          )}
        </button>

        <span className="text-xs font-semibold text-slate-500">
          <strong className="text-slate-900">{productosFiltrados.length}</strong>{' '}
          {productosFiltrados.length === 1 ? 'resultado' : 'resultados'}
        </span>
      </div>

      {/* Layout principal: Sidebar fijo 240px en desktop + Grilla de productos */}
      <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr] gap-6 items-start">
        <aside className="hidden lg:block sticky top-20">
          <CatalogFiltersSidebar {...sidebarProps} />
        </aside>

        <div className="min-w-0 space-y-4">
          {/* Chips removibles de filtros activos */}
          {chipsActivos.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 bg-white border border-slate-200 rounded-xl px-3 py-2.5 shadow-xs">
              {chipsActivos.map((chip) => (
                <span
                  key={chip.id}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-blue-50 text-blue-800 border border-blue-200"
                >
                  <span>{chip.label}</span>
                  <button
                    type="button"
                    onClick={chip.onRemove}
                    aria-label={`Quitar filtro ${chip.label}`}
                    className="text-blue-600 hover:text-blue-900 font-bold leading-none"
                  >
                    ×
                  </button>
                </span>
              ))}
              <button
                type="button"
                onClick={handleLimpiarFiltros}
                className="ml-auto text-xs font-semibold text-slate-600 hover:text-blue-600 underline underline-offset-2"
              >
                Limpiar filtros
              </button>
            </div>
          )}

          {cargando ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-4 gap-4 animate-pulse">
              {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
                <div key={i} className="bg-white rounded-xl border border-slate-200 p-3 space-y-3">
                  <div className="aspect-square max-h-40 w-full bg-slate-100 rounded-lg" />
                  <div className="h-4 w-5/6 bg-slate-200 rounded" />
                  <div className="h-5 w-1/2 bg-slate-200 rounded" />
                  <div className="h-8 w-full bg-slate-100 rounded-lg" />
                </div>
              ))}
            </div>
          ) : productosFiltrados.length === 0 ? (
            <div className="bg-white rounded-xl border border-slate-200 p-10 text-center space-y-3">
              <p className="text-slate-600 text-sm font-medium">
                {chipsActivos.length > 0
                  ? 'No se encontraron productos que coincidan con los filtros seleccionados.'
                  : qParam
                    ? `No se encontraron productos que coincidan con "${qParam}".`
                    : categoriaActiva !== 'Todas'
                      ? `No hay productos en la categoría ${getCategoriaNombre(categoriaActiva)}.`
                      : 'No hay productos disponibles.'}
              </p>
              {chipsActivos.length > 0 && (
                <button
                  type="button"
                  onClick={handleLimpiarFiltros}
                  className="inline-flex items-center px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 transition-colors"
                >
                  Limpiar filtros
                </button>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-4 gap-4">
              {productosFiltrados.map((producto) => {
                const portada =
                  producto.imagenes && producto.imagenes.length > 0
                    ? producto.imagenes[0]
                    : null;
                const imagenRota = portada ? brokenImgIds.has(portada.id) : false;
                const alicuotaIva = producto.alicuota_iva ?? 21;
                const resumenCuotas = obtenerResumenCuotasProducto(
                  producto.precio,
                  producto,
                  configPagos
                );
                const precioSinImpuestos =
                  producto.precio_sin_impuestos ??
                  calcularPrecioSinImpuestos(producto.precio, alicuotaIva);

                return (
                  <Link
                    key={producto.id}
                    href={`/productos/${producto.id}`}
                    className="group w-full flex"
                  >
                    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden hover:shadow-md hover:border-blue-200 transition-all flex flex-col w-full">
                      <div className="aspect-square max-h-40 w-full bg-slate-50 flex items-center justify-center border-b border-slate-100 group-hover:bg-slate-100/70 transition-colors relative overflow-hidden p-2.5">
                        {portada && !imagenRota ? (
                          <img
                            src={resolveImageUrl(portada.url)}
                            alt={producto.nombre}
                            referrerPolicy="no-referrer"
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
                        <div className="absolute top-2 right-2 z-10">
                          <FavoriteButton
                            productId={producto.id}
                            productName={producto.nombre}
                          />
                        </div>
                      </div>

                      <div className="p-3 flex flex-col flex-1 gap-2">
                        <div className="flex-1">
                          <div className="flex items-center justify-between gap-1.5 mb-0.5 min-h-[1.125rem]">
                            <span className="text-[10px] font-medium text-slate-400 truncate">
                              {normalizarMarcaVisible(producto.marca)}
                            </span>
                            {producto.envio_gratis && (
                              <span className="text-[10px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 rounded shrink-0">
                                Envío gratis
                              </span>
                            )}
                          </div>

                          <h3 className="font-semibold text-slate-800 text-sm leading-snug line-clamp-2 min-h-[2.5rem] group-hover:text-blue-600 transition-colors">
                            {producto.nombre}
                          </h3>
                          <p className="text-blue-600 font-extrabold text-lg mt-1 tabular-nums">
                            {formatoARS(producto.precio)}
                          </p>
                          <p className="mt-0.5 tabular-nums">
                            {alicuotaIva === 0 ? (
                              <span className="block text-[9.5px] leading-tight tracking-tighter text-slate-400">
                                Exento de impuestos nacionales
                              </span>
                            ) : (
                              <>
                                <span className="block text-[9.5px] leading-tight tracking-tighter text-slate-400">
                                  Precio sin Impuestos Nacionales
                                </span>
                                <span className="block text-[10.5px] leading-tight font-medium text-slate-500">
                                  {formatoARS(precioSinImpuestos)}
                                </span>
                              </>
                            )}
                          </p>
                          <p className="text-[11px] text-slate-500 mt-1.5">
                            {producto.stock === 0
                              ? 'Sin stock'
                              : producto.stock < 5
                                ? `¡Últimas ${producto.stock} u.!`
                                : `Stock: ${producto.stock} u.`}
                          </p>
                        </div>

                        <div className="mt-auto space-y-2 pt-1">
                          <p
                            className={`text-[10.5px] leading-tight tracking-tight rounded-lg px-1.5 py-1.5 text-center border tabular-nums ${
                              resumenCuotas.tipo === 'sin_interes'
                                ? 'font-semibold text-blue-700 bg-blue-50/70 border-blue-200/80'
                                : 'font-medium text-slate-600 bg-slate-50 border-slate-200/80'
                            }`}
                          >
                            {resumenCuotas.textoCorto}
                          </p>

                          <button
                            type="button"
                            onClick={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              addToCart({
                                id: producto.id,
                                nombre: producto.nombre,
                                precio: producto.precio,
                                stock: producto.stock,
                                alicuota_iva: alicuotaIva,
                                envio_gratis: Boolean(producto.envio_gratis),
                                max_cuotas: producto.max_cuotas ?? null,
                                cuotas_sin_interes: producto.cuotas_sin_interes ?? 0,
                              });
                            }}
                            disabled={producto.stock === 0}
                            className={`w-full py-1.5 px-2.5 rounded-lg font-semibold text-xs transition-all ${
                              producto.stock === 0
                                ? 'bg-slate-200 text-slate-500 cursor-not-allowed'
                                : 'bg-white text-blue-600 border border-blue-600 hover:bg-blue-600 hover:text-white'
                            }`}
                          >
                            {producto.stock === 0 ? 'Sin stock' : 'Agregar al carrito'}
                          </button>
                        </div>
                      </div>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Drawer lateral de filtros en mobile (< lg) */}
      {drawerAbierto && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Filtros del catálogo"
          className="fixed inset-0 z-50 lg:hidden flex"
        >
          <div
            className="fixed inset-0 bg-slate-950/50 backdrop-blur-[1px]"
            onClick={() => setDrawerAbierto(false)}
          />
          <div className="relative z-10 w-80 max-w-[85vw] bg-slate-50 h-full shadow-2xl flex flex-col overflow-hidden">
            <div className="flex items-center justify-between px-4 py-3 bg-white border-b border-slate-200">
              <span className="text-sm font-bold text-slate-900">Filtros</span>
              <div className="flex items-center gap-3">
                {chipsActivos.length > 0 && (
                  <button
                    type="button"
                    onClick={handleLimpiarFiltros}
                    className="text-xs font-semibold text-blue-600 hover:text-blue-700"
                  >
                    Limpiar
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setDrawerAbierto(false)}
                  aria-label="Cerrar filtros"
                  className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
                >
                  ✕
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-4">
              <CatalogFiltersSidebar {...sidebarProps} />
            </div>
            <div className="p-3 bg-white border-t border-slate-200">
              <button
                type="button"
                onClick={() => setDrawerAbierto(false)}
                className="w-full h-9 rounded-lg bg-blue-600 text-white text-xs font-bold hover:bg-blue-700 transition-colors"
              >
                Ver {productosFiltrados.length}{' '}
                {productosFiltrados.length === 1 ? 'resultado' : 'resultados'}
              </button>
            </div>
          </div>
        </div>
      )}

      <CartPanel />
    </div>
  );
}

export default function Home() {
  return (
    <Suspense
      fallback={
        <div className="py-16 text-center text-gray-500 text-sm">Cargando catálogo...</div>
      }
    >
      <CatalogoContent />
    </Suspense>
  );
}
