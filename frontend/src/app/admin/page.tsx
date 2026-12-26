'use client';

import { useEffect, useState, useCallback, useMemo, useRef, type MutableRefObject } from 'react';
import Link from 'next/link';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  verticalListSortingStrategy,
  useSortable,
  arrayMove,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { toast } from 'sonner';
import Modal from '@/components/Modal';
import AdminBannersTab from '@/components/AdminBannersTab';
import AdminTechSpecsEditor from '@/components/AdminTechSpecsEditor';
import {
  AdminUndoProvider,
  useAdminUndo,
  useAdminUndoShortcut,
  type AdminUndoSection,
  type AfterUndoPayload,
} from '@/context/AdminUndoContext';
import { useCategorias } from '@/context/CategoriasContext';
import { API_URL, resolveImageUrl } from '@/lib/config';
import {
  ALICUOTAS_IVA_OPCIONES,
  CUOTAS_SIN_INTERES_OPCIONES,
  calcularPrecioSinImpuestos,
  formatoARS,
  formatearFecha,
  getEstadoBadgeClass,
  getEstadoLabel,
  getStockBadgeClass,
} from '@/lib/format';
import {
  obtenerResumenCuotasProducto,
  resolverCuotasEfectivasProducto,
  resolverCuotasSinInteresEfectivas,
  useConfigPagos,
} from '@/lib/useConfigPagos';
import type { Categoria, Producto, Orden, ImagenProducto, EspecificacionGrupo } from '@/types';

import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';

type TabName = 'dashboard' | 'inventario' | 'categorias' | 'pedidos' | 'banners';

type IngresoPorDia = {
  fecha: string;
  total: number;
};

type TopProducto = {
  nombre: string;
  vendidos: number;
};

function UndoSectionButton({ section }: { section: AdminUndoSection }) {
  const { isUndoing, canUndo, getLastActionDescription, undo } = useAdminUndo();
  const lastDesc = getLastActionDescription(section);

  return (
    <button
      type="button"
      disabled={!canUndo(section) || isUndoing}
      onClick={() => void undo(section)}
      title={lastDesc ? `${lastDesc} (Ctrl+Z)` : 'No hay cambios para deshacer en esta sección'}
      className="inline-flex items-center gap-1.5 h-9 px-3 text-xs font-semibold text-slate-700 bg-slate-100 border border-slate-200 rounded-lg hover:bg-slate-200 disabled:opacity-40 disabled:cursor-not-allowed transition-colors shrink-0"
    >
      <span>↩ {isUndoing ? 'Deshaciendo...' : 'Deshacer'}</span>
      <kbd className="hidden sm:inline-block px-1.5 py-0.5 text-[10px] font-mono bg-white border border-slate-300 rounded">
        Ctrl+Z
      </kbd>
    </button>
  );
}

const normalizar = (texto: string) =>
  texto
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim();

const ESTADOS_PAGADOS = ['pagado', 'enviado', 'entregado'];
const ESTADOS_COMPROBANTE = ['pagado', 'enviado', 'entregado', 'reembolsado'];
const ESTADOS_NO_PAGADOS = ['pendiente', 'cancelado'];

function construirMensajeError(res: Response, errorData: { detail?: unknown } | null): string {
  const detalle = errorData?.detail;
  if (typeof detalle === 'string') return detalle;
  if (detalle) return JSON.stringify(detalle);
  return `Error ${res.status} ${res.statusText}`;
}

async function obtenerDatosPanel(): Promise<{
  productos: Producto[];
  categorias: Categoria[];
  ordenes: Orden[];
  unauthorized: boolean;
}> {
  const headers: HeadersInit = {
    Accept: 'application/json',
  };

  const [resProd, resCat, resOrd] = await Promise.all([
    fetch(`${API_URL}/api/productos?ver_todos=true`, {
      credentials: 'include',
      cache: 'no-store',
    }),
    fetch(`${API_URL}/api/categorias`, { cache: 'no-store' }),
    fetch(`${API_URL}/api/ordenes`, {
      credentials: 'include',
      cache: 'no-store',
      headers,
    }),
  ]);

  if (resOrd.status === 401 || resProd.status === 401) {
    return {
      productos: [],
      categorias: [],
      ordenes: [],
      unauthorized: true,
    };
  }

  return {
    productos: resProd.ok ? await resProd.json() : [],
    categorias: resCat.ok ? await resCat.json() : [],
    ordenes: resOrd.ok ? await resOrd.json() : [],
    unauthorized: false,
  };
}

type DireccionEntrega = {
  nombre_destinatario?: string;
  dni_destinatario?: string;
  telefono_destinatario?: string;
  calle?: string;
  numero?: string;
  piso?: string | null;
  localidad?: string;
  provincia?: string;
  codigo_postal?: string;
  indicaciones?: string | null;
};

type DireccionParseada =
  | { tipo: 'retiro' }
  | { tipo: 'domicilio'; dir: DireccionEntrega }
  | { tipo: 'texto'; texto: string };

function parsearDireccion(dirRaw: string | null | undefined): DireccionParseada {
  if (!dirRaw || dirRaw === 'Retiro en local' || dirRaw === 'null') {
    return { tipo: 'retiro' };
  }
  try {
    return { tipo: 'domicilio', dir: JSON.parse(dirRaw) as DireccionEntrega };
  } catch {
    return { tipo: 'texto', texto: dirRaw };
  }
}

interface SortableCategoriaItemProps {
  categoria: Categoria;
  posicion: number;
  cantidadProductos: number;
  estaEditando: boolean;
  nombreEditado: string;
  guardandoEdicion: boolean;
  onIniciarEdicion: (categoria: Categoria) => void;
  onCambiarNombreEditado: (valor: string) => void;
  onGuardarEdicion: (categoria: Categoria) => void;
  onCancelarEdicion: () => void;
  onSolicitarEliminar: (categoria: Categoria) => void;
}

function SortableCategoriaItem({
  categoria,
  posicion,
  cantidadProductos,
  estaEditando,
  nombreEditado,
  guardandoEdicion,
  onIniciarEdicion,
  onCambiarNombreEditado,
  onGuardarEdicion,
  onCancelarEdicion,
  onSolicitarEliminar,
}: SortableCategoriaItemProps) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({
    id: categoria.id,
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 py-2.5 px-3 bg-white border border-slate-200 rounded-xl shadow-sm hover:border-blue-300 transition-colors"
    >
      <div className="flex items-center gap-3 flex-1 min-w-0">
        <button
          type="button"
          {...attributes}
          {...listeners}
          aria-label={`Reordenar categoría ${categoria.nombre}`}
          title="Arrastrar para reordenar"
          className="text-slate-400 hover:text-slate-600 cursor-grab active:cursor-grabbing px-1 select-none"
        >
          ☰
        </button>

        {estaEditando ? (
          <div className="flex items-center gap-2 flex-1">
            <input
              type="text"
              value={nombreEditado}
              onChange={(e) => onCambiarNombreEditado(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  onGuardarEdicion(categoria);
                } else if (e.key === 'Escape') {
                  onCancelarEdicion();
                }
              }}
              autoFocus
              disabled={guardandoEdicion}
              aria-label={`Nuevo nombre para ${categoria.nombre}`}
              className="flex-1 h-9 px-3 border border-blue-400 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        ) : (
          <div className="min-w-0">
            <span className="font-medium text-slate-800 block truncate">{categoria.nombre}</span>
            <span className="text-xs text-slate-400">
              Orden #{posicion} · {cantidadProductos} producto{cantidadProductos === 1 ? '' : 's'}
            </span>
          </div>
        )}
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {estaEditando ? (
          <>
            <button
              type="button"
              disabled={guardandoEdicion || !nombreEditado.trim()}
              onClick={() => onGuardarEdicion(categoria)}
              className="px-3 py-1.5 text-xs font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 disabled:opacity-50"
            >
              {guardandoEdicion ? 'Guardando...' : 'Guardar'}
            </button>
            <button
              type="button"
              disabled={guardandoEdicion}
              onClick={onCancelarEdicion}
              className="px-3 py-1.5 text-xs font-medium text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200 disabled:opacity-50"
            >
              Cancelar
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              onClick={() => onIniciarEdicion(categoria)}
              className="px-3 py-1.5 text-xs font-medium text-blue-700 bg-blue-50 rounded-lg hover:bg-blue-100 transition-colors"
            >
              Editar
            </button>
            <button
              type="button"
              onClick={() => onSolicitarEliminar(categoria)}
              className="px-3 py-1.5 text-xs font-medium text-red-700 bg-red-50 rounded-lg hover:bg-red-100 transition-colors"
            >
              Eliminar
            </button>
          </>
        )}
      </div>
    </div>
  );
}

export default function AdminPanel() {
  const [authStatus, setAuthStatus] = useState<'checking' | 'authenticated' | 'unauthenticated'>('checking');
  const [adminKeyInput, setAdminKeyInput] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);
  const [iniciandoSesion, setIniciandoSesion] = useState(false);

  const afterUndoHandlerRef = useRef<(payload: AfterUndoPayload) => Promise<void>>(async () => {});
  const handleAfterUndo = useCallback(async (payload: AfterUndoPayload) => {
    await afterUndoHandlerRef.current(payload);
  }, []);

  useEffect(() => {
    let cancelado = false;
    fetch(`${API_URL}/api/admin/me`, {
      credentials: 'include',
      cache: 'no-store',
    })
      .then((res) => {
        if (!cancelado) {
          setAuthStatus(res.ok ? 'authenticated' : 'unauthenticated');
        }
      })
      .catch(() => {
        if (!cancelado) setAuthStatus('unauthenticated');
      });
    return () => {
      cancelado = true;
    };
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    const tokenLimpio = adminKeyInput.trim();
    if (!tokenLimpio) {
      setLoginError('Ingresá la clave de administrador.');
      return;
    }

    setIniciandoSesion(true);
    setLoginError(null);
    try {
      const res = await fetch(`${API_URL}/api/admin/login`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({ token: tokenLimpio }),
      });

      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setLoginError(
          res.status === 429
            ? 'Demasiados intentos fallidos. Esperá un minuto e intentá nuevamente.'
            : typeof data?.detail === 'string'
              ? data.detail
              : 'Credenciales inválidas.'
        );
        return;
      }

      setAdminKeyInput('');
      setAuthStatus('authenticated');
      toast.success('Sesión de administrador iniciada.');
    } catch {
      setLoginError('No se pudo conectar con el servidor para iniciar sesión.');
    } finally {
      setIniciandoSesion(false);
    }
  };

  const handleLogout = useCallback(async () => {
    try {
      await fetch(`${API_URL}/api/admin/logout`, {
        method: 'POST',
        credentials: 'include',
      });
    } catch {
      // Cerramos el estado local aunque falle la red
    }
    setAuthStatus('unauthenticated');
    toast.info('Sesión cerrada.');
  }, []);

  const handleUnauthorized = useCallback(() => {
    setAuthStatus('unauthenticated');
    setLoginError('Tu sesión expiró. Iniciá sesión nuevamente.');
  }, []);

  if (authStatus === 'checking') {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-8 text-center max-w-sm w-full">
          <div className="animate-spin rounded-full h-8 w-8 border-3 border-slate-900 border-t-transparent mx-auto mb-3" />
          <p className="text-sm text-slate-600">Verificando sesión de administrador...</p>
        </div>
      </div>
    );
  }

  if (authStatus !== 'authenticated') {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 sm:p-8 max-w-md w-full">
          <div className="mb-6">
            <h1 className="text-xl font-bold text-slate-900">Panel de Administración</h1>
            <p className="text-sm text-slate-500 mt-1">
              Iniciá sesión con la clave de administrador para gestionar ElectroStore.
            </p>
          </div>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label
                htmlFor="admin-token-input"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-700 mb-1.5"
              >
                Clave de administrador
              </label>
              <input
                id="admin-token-input"
                type="password"
                autoComplete="current-password"
                value={adminKeyInput}
                onChange={(e) => setAdminKeyInput(e.target.value)}
                placeholder="Ingresá tu clave de administrador"
                required
                className="w-full h-10 px-3 text-sm bg-slate-50 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900 focus:bg-white transition-colors"
              />
            </div>

            {loginError && (
              <div className="p-3 rounded-lg text-xs font-medium bg-red-50 text-red-700 border border-red-200">
                {loginError}
              </div>
            )}

            <button
              type="submit"
              disabled={iniciandoSesion}
              className="w-full h-10 bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors"
            >
              {iniciandoSesion ? 'Ingresando...' : 'Ingresar al Panel'}
            </button>
          </form>

          <div className="mt-5 pt-4 border-t border-slate-100 text-center">
            <Link
              href="/"
              className="text-xs font-medium text-blue-600 hover:text-blue-700"
            >
              ← Volver a la tienda
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <AdminUndoProvider onAfterUndo={handleAfterUndo}>
      <AdminPanelContent
        afterUndoHandlerRef={afterUndoHandlerRef}
        onLogout={handleLogout}
        onUnauthorized={handleUnauthorized}
      />
    </AdminUndoProvider>
  );
}

function AdminPanelContent({
  afterUndoHandlerRef,
  onLogout,
  onUnauthorized,
}: {
  afterUndoHandlerRef: MutableRefObject<(payload: AfterUndoPayload) => Promise<void>>;
  onLogout: () => Promise<void>;
  onUnauthorized: () => void;
}) {
  const { refrescarCategorias } = useCategorias();
  const { registerUndoAction } = useAdminUndo();
  const [activeTab, setActiveTab] = useState<TabName>('inventario');
  const [metricas, setMetricas] = useState<{
    ingresos_por_dia: IngresoPorDia[];
    top_productos: TopProducto[];
  } | null>(null);
  const [cargandoMetricas, setCargandoMetricas] = useState(true);

  // Estados de datos
  const [productos, setProductos] = useState<Producto[]>([]);
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [ordenes, setOrdenes] = useState<Orden[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [verPendientes, setVerPendientes] = useState<boolean>(false);
  const [reenviandoOrdenId, setReenviandoOrdenId] = useState<number | null>(null);
  const [reembolsandoOrdenId, setReembolsandoOrdenId] = useState<number | null>(null);

  // Filtros de inventario
  const [busqueda, setBusqueda] = useState('');
  const [filtroCategoria, setFiltroCategoria] = useState('');

  // Modal de Crear / Editar Producto
  const [modalAbierto, setModalAbierto] = useState(false);
  const [editandoProducto, setEditandoProducto] = useState<Producto | null>(null);
  const [nombre, setNombre] = useState('');
  const [precio, setPrecio] = useState('');
  const [stock, setStock] = useState('');
  const [categoriaId, setCategoriaId] = useState<string>('');
  const [marca, setMarca] = useState('');
  const [maxCuotas, setMaxCuotas] = useState<number>(12);
  const [envioGratis, setEnvioGratis] = useState<boolean>(false);
  const configPagos = useConfigPagos();
  const [alicuotaIva, setAlicuotaIva] = useState<number>(21);
  const [especificacionesTecnicas, setEspecificacionesTecnicas] = useState<EspecificacionGrupo[]>([]);
  const [descripcion, setDescripcion] = useState('');
  const [currentImages, setCurrentImages] = useState<ImagenProducto[]>([]);
  const [imagenes, setImagenes] = useState<{ file: File; previewUrl: string }[]>([]);
  const [imagenUrlExterna, setImagenUrlExterna] = useState('');
  const [urlsExternasPendientes, setUrlsExternasPendientes] = useState<string[]>([]);
  const [guardando, setGuardando] = useState(false);
  const MAX_PRODUCT_IMAGES = 6;

  // Importación masiva de productos desde Excel
  const [importando, setImportando] = useState(false);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  // Categoría nueva, edición y eliminación
  const [nuevaCategoria, setNuevaCategoria] = useState('');
  const [editandoCategoriaId, setEditandoCategoriaId] = useState<number | null>(null);
  const [nombreCategoriaEditado, setNombreCategoriaEditado] = useState('');
  const [guardandoCategoria, setGuardandoCategoria] = useState(false);
  const [categoriaAEliminar, setCategoriaAEliminar] = useState<Categoria | null>(null);
  const [eliminandoCategoria, setEliminandoCategoria] = useState(false);

  // Modal de Detalle de Orden
  const [ordenSeleccionada, setOrdenSeleccionada] = useState<Orden | null>(null);

  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  const cargarDatos = useCallback(async () => {
    setLoading(true);
    try {
      const { productos, categorias, ordenes, unauthorized } = await obtenerDatosPanel();
      if (unauthorized) {
        onUnauthorized();
        return;
      }
      setProductos(productos);
      setCategorias(categorias);
      setOrdenes(ordenes);
    } catch (error) {
      console.error('Error cargando datos del panel:', error);
    } finally {
      setLoading(false);
    }
  }, [onUnauthorized]);

  const handleImportarExcel = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const archivo = e.target.files?.[0];
    if (!archivo) return;

    setImportando(true);
    try {
      const formData = new FormData();
      // El backend espera el campo "archivo" (parámetro de File(...) en FastAPI)
      formData.append('archivo', archivo);

      const res = await fetch(`${API_URL}/api/productos/importar`, {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });

      const data = await res.json().catch(() => null);

      if (!res.ok) {
        toast.error(data?.detail ?? 'No se pudo importar el archivo.');
        return;
      }

      const creados = Number(data?.creados) || 0;
      const actualizados = Number(data?.actualizados) || 0;
      const errores = Number(data?.errores) || 0;

      const resumenPartes = [`${creados} creado(s)`];
      if (actualizados > 0) resumenPartes.push(`${actualizados} actualizado(s)`);
      if (errores > 0) {
        toast.warning(`Importación completada: ${resumenPartes.join(', ')}, ${errores} fila(s) con errores.`);
      } else {
        toast.success(`Importación completada: ${resumenPartes.join(', ')}.`);
      }

      await cargarDatos();
    } catch (error) {
      console.error('Error al importar el Excel:', error);
      toast.error('Error de conexión al importar el Excel.');
    } finally {
      setImportando(false);
      if (importInputRef.current) importInputRef.current.value = '';
    }
  };

  const cargarMetricas = useCallback(async () => {
    try {
      setCargandoMetricas(true);
      const res = await fetch(`${API_URL}/api/metricas`, {
        credentials: 'include',
        cache: 'no-store',
      });
      if (res.status === 401) {
        onUnauthorized();
        return;
      }
      if (!res.ok) throw new Error(`Error ${res.status}`);
      const data = await res.json();
      setMetricas(data);
    } catch (error) {
      console.error('Error cargando métricas:', error);
      setMetricas(null);
    } finally {
      setCargandoMetricas(false);
    }
  }, [onUnauthorized]);

  useEffect(() => {
    (async () => {
      await cargarDatos();
      await cargarMetricas();
    })();
  }, [cargarDatos, cargarMetricas]);

  // Abrir modal para crear
  const abrirModalCrear = () => {
    setEditandoProducto(null);
    setNombre('');
    setPrecio('');
    setStock('');
    setCategoriaId(categorias[0]?.id ? String(categorias[0].id) : '');
    setMarca('');
    const maxDisponible =
      configPagos.cuotas_disponibles[configPagos.cuotas_disponibles.length - 1] ?? 1;
    setMaxCuotas(maxDisponible);
    setEnvioGratis(false);
    setAlicuotaIva(21);
    setEspecificacionesTecnicas([]);
    setDescripcion('');
    setImagenes([]);
    setCurrentImages([]);
    setImagenUrlExterna('');
    setUrlsExternasPendientes([]);
    setModalAbierto(true);
  };

  // Abrir modal para editar
  const abrirModalEditar = (producto: Producto) => {
    setEditandoProducto(producto);
    setNombre(producto.nombre);
    setPrecio(String(producto.precio));
    setStock(String(producto.stock));
    setCategoriaId(producto.categoria_id ? String(producto.categoria_id) : '');
    setMarca(producto.marca ?? '');
    setMaxCuotas(
      resolverCuotasEfectivasProducto(producto, configPagos.cuotas_disponibles)
    );
    setEnvioGratis(Boolean(producto.envio_gratis));
    setAlicuotaIva(producto.alicuota_iva ?? 21);
    setEspecificacionesTecnicas(
      (producto.especificaciones_tecnicas ?? []).map((g) => ({
        grupo: g.grupo,
        items: g.items.map((it) => ({ clave: it.clave, valor: it.valor })),
      }))
    );
    setDescripcion(producto.descripcion ?? '');
    setImagenes([]);
    setCurrentImages([...(producto.imagenes ?? [])].sort((a, b) => a.orden - b.orden));
    setImagenUrlExterna('');
    setUrlsExternasPendientes([]);
    setModalAbierto(true);
  };

  const handleImagenesChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const nuevas = e.target.files ? Array.from(e.target.files) : [];
    const ocupadas = currentImages.length + imagenes.length + urlsExternasPendientes.length;
    const disponibles = Math.max(0, MAX_PRODUCT_IMAGES - ocupadas);
    if (disponibles === 0) {
      toast.warning(`Máximo ${MAX_PRODUCT_IMAGES} imágenes por producto.`);
      e.target.value = '';
      return;
    }
    const seleccionadas = nuevas.slice(0, disponibles);
    if (nuevas.length > disponibles) {
      toast.warning(
        `Solo se agregaron ${disponibles} imagen(es) para respetar el máximo de ${MAX_PRODUCT_IMAGES}.`
      );
    }
    setImagenes((prev) => [
      ...prev,
      ...seleccionadas.map((file) => ({ file, previewUrl: URL.createObjectURL(file) })),
    ]);
    e.target.value = '';
  };

  const removeCurrentImage = (id: number) => {
    setCurrentImages((prev) => prev.filter((img) => img.id !== id));
  };

  const makePrimaryCurrentImage = (index: number) => {
    if (index <= 0) return;
    setCurrentImages((prev) => {
      if (index >= prev.length) return prev;
      const objetivo = prev[index];
      return [objetivo, ...prev.filter((_, i) => i !== index)];
    });
  };

  const moveCurrentImage = (index: number, direction: -1 | 1) => {
    setCurrentImages((prev) => {
      const destino = index + direction;
      if (destino < 0 || destino >= prev.length) return prev;
      const next = [...prev];
      [next[index], next[destino]] = [next[destino], next[index]];
      return next;
    });
  };

  const removeNewImage = (index: number) => {
    setImagenes((prev) => {
      const objetivo = prev[index];
      if (objetivo) URL.revokeObjectURL(objetivo.previewUrl);
      return prev.filter((_, i) => i !== index);
    });
  };

  const handleAgregarUrlExterna = () => {
    const raw = imagenUrlExterna.trim();
    if (!raw) return;

    const candidatos = raw
      .replace(/\r\n/g, '\n')
      .replace(/\|/g, '\n')
      .split('\n')
      .map((u) => u.trim())
      .filter(Boolean);

    const invalidas = candidatos.filter((u) => !u.startsWith('https://'));
    if (invalidas.length > 0) {
      toast.error('Ingresá URLs válidas que comiencen con https://');
      return;
    }

    const yaExistentes = new Set([
      ...currentImages.map((img) => img.url),
      ...urlsExternasPendientes,
    ]);
    const nuevasUnicas = candidatos.filter((u) => !yaExistentes.has(u));
    if (nuevasUnicas.length === 0) {
      toast.warning('Esa URL ya está en la galería del producto.');
      setImagenUrlExterna('');
      return;
    }

    const ocupadas = currentImages.length + imagenes.length + urlsExternasPendientes.length;
    const disponibles = Math.max(0, MAX_PRODUCT_IMAGES - ocupadas);
    if (disponibles === 0) {
      toast.warning(`Máximo ${MAX_PRODUCT_IMAGES} imágenes por producto.`);
      return;
    }

    const aAgregar = nuevasUnicas.slice(0, disponibles);
    if (nuevasUnicas.length > disponibles) {
      toast.warning(
        `Solo se agregaron ${disponibles} URL(s) para respetar el máximo de ${MAX_PRODUCT_IMAGES}.`
      );
    }

    setUrlsExternasPendientes((prev) => [...prev, ...aAgregar]);
    setImagenUrlExterna('');
  };

  const removePendingExternalUrl = (index: number) => {
    setUrlsExternasPendientes((prev) => prev.filter((_, i) => i !== index));
  };

  // Guardar Producto (POST si es nuevo, PUT si es edición)
  const handleGuardarProducto = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nombre.trim() || Number(precio) <= 0 || Number(stock) < 0) {
      alert('Por favor completa nombre, precio (> 0) y stock (>= 0).');
      return;
    }

    // Validar y sanear características técnicas antes de enviar
    const especsSaneadas: EspecificacionGrupo[] = [];
    for (let gIdx = 0; gIdx < especificacionesTecnicas.length; gIdx++) {
      const g = especificacionesTecnicas[gIdx];
      const nombreGrupo = g.grupo.trim();
      const itemsValidos: { clave: string; valor: string }[] = [];
      for (const item of g.items) {
        const clave = item.clave.trim();
        const valor = item.valor.trim();
        if (!clave && !valor) continue;
        if (!clave || !valor) {
          toast.error(
            `En "${nombreGrupo || `Grupo #${gIdx + 1}`}" completá tanto clave como valor (o eliminá la fila vacía).`
          );
          return;
        }
        itemsValidos.push({ clave, valor });
      }
      if (!nombreGrupo && itemsValidos.length === 0) continue;
      if (!nombreGrupo) {
        toast.error(`El grupo #${gIdx + 1} de Características Técnicas necesita un nombre.`);
        return;
      }
      if (itemsValidos.length === 0) {
        toast.error(`El grupo "${nombreGrupo}" debe tener al menos una característica completa.`);
        return;
      }
      especsSaneadas.push({ grupo: nombreGrupo, items: itemsValidos });
    }

    setGuardando(true);
    try {
      const formData = new FormData();
      formData.append('nombre', nombre.trim());
      formData.append('precio', String(Number(precio)));
      formData.append('stock', String(Number(stock)));
      // Enviar siempre categoria_id ("" desvincula explícitamente a General / NULL)
      formData.append('categoria_id', categoriaId || '');
      formData.append('marca', marca.trim());
      formData.append('envio_gratis', envioGratis ? 'true' : 'false');
      const maxCuotasValido = resolverCuotasEfectivasProducto(
        { max_cuotas: maxCuotas },
        configPagos.cuotas_disponibles
      );
      const cuotasSiEfectivas = resolverCuotasSinInteresEfectivas(
        maxCuotasValido,
        configPagos.max_cuotas_sin_interes_cuenta
      );
      const cuotasLegacySync = (CUOTAS_SIN_INTERES_OPCIONES as readonly number[]).includes(
        cuotasSiEfectivas
      )
        ? cuotasSiEfectivas
        : 0;
      formData.append('max_cuotas', String(maxCuotasValido));
      formData.append('cuotas_sin_interes', String(cuotasLegacySync));
      formData.append('alicuota_iva', String(alicuotaIva));
      formData.append('especificaciones_tecnicas', JSON.stringify(especsSaneadas));
      if (descripcion.trim()) formData.append('descripcion', descripcion.trim());
      const urlsParaEnviar = [...urlsExternasPendientes];
      if (imagenUrlExterna.trim()) {
        const extraUrls = imagenUrlExterna
          .replace(/\r\n/g, '\n')
          .replace(/\|/g, '\n')
          .split('\n')
          .map((u) => u.trim())
          .filter(Boolean);
        for (const u of extraUrls) {
          if (!urlsParaEnviar.includes(u)) urlsParaEnviar.push(u);
        }
      }
      if (urlsParaEnviar.length > 0) {
        formData.append('imagenes_urls', JSON.stringify(urlsParaEnviar));
      }
      imagenes.forEach((imagen) => formData.append('images', imagen.file));

      if (editandoProducto) {
        const snapshotAnterior = editandoProducto;
        const stockNuevo = Number(stock);
        const stockDelta = snapshotAnterior.stock - stockNuevo;

        formData.append('imagenes_existentes', JSON.stringify(currentImages.map((img) => img.id)));
        const res = await fetch(`${API_URL}/api/admin/productos/${snapshotAnterior.id}`, {
          method: 'PUT',
          credentials: 'include',
          body: formData,
        });

        if (!res.ok) {
          const errorData = await res.json().catch(() => null);
          console.error('Error al actualizar producto:', res.status, errorData);
          alert(`No se pudo actualizar el producto: ${construirMensajeError(res, errorData)}`);
          return;
        }

        const actualizado: Producto = await res.json();

        setProductos((prev) =>
          prev.map((p) => (p.id === actualizado.id ? { ...p, ...actualizado } : p))
        );
        setCurrentImages([...(actualizado.imagenes ?? [])].sort((a, b) => a.orden - b.orden));
        setImagenUrlExterna('');
        setUrlsExternasPendientes([]);
        void refrescarCategorias();

        registerUndoAction(
          'productos',
          {
            tipo: 'editar',
            productoId: snapshotAnterior.id,
            nombreAnterior: snapshotAnterior.nombre,
            precioAnterior: Number(snapshotAnterior.precio),
            descripcionAnterior: snapshotAnterior.descripcion ?? null,
            categoriaIdAnterior: snapshotAnterior.categoria_id ?? null,
            marcaAnterior: snapshotAnterior.marca ?? null,
            envioGratisAnterior: Boolean(snapshotAnterior.envio_gratis),
            cuotasSinInteresAnterior: snapshotAnterior.cuotas_sin_interes ?? 0,
            maxCuotasAnterior: snapshotAnterior.max_cuotas ?? null,
            alicuotaIvaAnterior: snapshotAnterior.alicuota_iva ?? 21,
            especificacionesTecnicasAnterior: snapshotAnterior.especificaciones_tecnicas ?? [],
            stockDelta,
          },
          `Producto "${actualizado.nombre}" actualizado`
        );
      } else {
        const res = await fetch(`${API_URL}/api/productos`, {
          method: 'POST',
          credentials: 'include',
          body: formData,
        });

        if (!res.ok) {
          const errorData = await res.json().catch(() => null);
          console.error('Error al crear producto:', res.status, errorData);
          alert(`No se pudo crear el producto: ${construirMensajeError(res, errorData)}`);
          return;
        }

        const creado: Producto = await res.json();
        await Promise.all([cargarDatos(), refrescarCategorias()]);
        registerUndoAction(
          'productos',
          {
            tipo: 'crear',
            productoId: creado.id,
            nombre: creado.nombre,
          },
          `Producto "${creado.nombre}" creado`
        );
      }

      setModalAbierto(false);
    } catch (error) {
      console.error(error);
      alert('Hubo un error al guardar el producto.');
    } finally {
      setGuardando(false);
    }
  };

  const handleEliminarProducto = async (id: number) => {
    if (!window.confirm('¿Estás seguro de que deseas eliminar este producto?')) return;
    const prodActual = productos.find((p) => p.id === id);

    try {
      const res = await fetch(`${API_URL}/api/productos/${id}`, {
        method: 'DELETE',
        credentials: 'include',
      });

      if (!res.ok) throw new Error('Error al eliminar el producto');

      setProductos((prev) => prev.filter((p) => p.id !== id));
      registerUndoAction(
        'productos',
        {
          tipo: 'baja_logica',
          productoId: id,
          nombre: prodActual?.nombre ?? `#${id}`,
        },
        `Producto "${prodActual?.nombre ?? `#${id}`}" dado de baja`
      );
    } catch (error) {
      console.error('Error eliminando producto:', error);
      alert('No se pudo eliminar el producto. Verifica la conexión con el backend.');
    }
  };

  const handleEliminarOrden = async (id: number) => {
    if (!window.confirm('¿Eliminar este intento de orden? Solo se pueden eliminar órdenes pendientes o canceladas.')) return;

    try {
      const res = await fetch(`${API_URL}/api/admin/ordenes/${id}`, {
        method: 'DELETE',
        credentials: 'include',
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        throw new Error(construirMensajeError(res, errorData));
      }

      setOrdenes((prev) => prev.filter((orden) => orden.id !== id));
      setOrdenSeleccionada((prev) => (prev?.id === id ? null : prev));
    } catch (error) {
      console.error('Error eliminando orden:', error);
      alert('No se pudo eliminar la orden. Verificá que esté en estado pendiente o cancelado.');
    }
  };

  const actualizarEstadoEnvio = async (ordenId: number, nuevoEstadoEnvio: string) => {
    if (!ordenId) return;
    const ordenPrevia = ordenes.find((o) => o.id === ordenId);
    const estadoEnvioAnterior = ordenPrevia?.estado_envio ?? null;
    if (estadoEnvioAnterior === nuevoEstadoEnvio) return;

    try {
      const res = await fetch(`${API_URL}/api/admin/ordenes/${ordenId}/estado_envio`, {
        method: 'PUT',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ estado_envio: nuevoEstadoEnvio }),
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        toast.error(construirMensajeError(res, errorData));
        return;
      }

      setOrdenes((prevOrdenes) =>
        prevOrdenes.map((orden) =>
          orden.id === ordenId ? { ...orden, estado_envio: nuevoEstadoEnvio } : orden
        )
      );

      // Solo apilar si la orden sigue elegible en estado pagado o enviado (RN-17 / CO-12)
      if (ordenPrevia && (ordenPrevia.estado === 'pagado' || ordenPrevia.estado === 'enviado')) {
        registerUndoAction(
          'ordenes',
          {
            tipo: 'estado_envio',
            ordenId,
            estadoEnvioAnterior,
            estadoEnvioNuevo: nuevoEstadoEnvio,
          },
          `Orden #${ordenId} actualizada a "${nuevoEstadoEnvio}"`
        );
      } else {
        toast.success(`Orden #${ordenId} actualizada a "${nuevoEstadoEnvio}"`);
      }
    } catch (error) {
      console.error(error);
      toast.error('Error al actualizar el estado de envío.');
    }
  };

  const descargarEtiquetaEnvio = async (ordenId: number) => {
    try {
      const res = await fetch(`${API_URL}/api/ordenes/${ordenId}/etiqueta-envio`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`Error ${res.status}`);

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `etiqueta_envio_orden_${ordenId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Error descargando etiqueta de envío:', error);
      toast.error('No se pudo descargar la etiqueta de envío');
    }
  };

  const descargarComprobantePDF = async (ordenId: number) => {
    try {
      const res = await fetch(`${API_URL}/api/admin/ordenes/${ordenId}/comprobante.pdf`, {
        credentials: 'include',
      });
      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        throw new Error(construirMensajeError(res, errorData));
      }

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `comprobante_orden_${ordenId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Error descargando comprobante PDF:', error);
      toast.error(
        error instanceof Error ? error.message : 'No se pudo descargar el comprobante PDF'
      );
    }
  };

  const reenviarComprobanteEmail = async (ordenId: number) => {
    if (reenviandoOrdenId !== null) return;
    setReenviandoOrdenId(ordenId);
    try {
      const res = await fetch(`${API_URL}/api/admin/ordenes/${ordenId}/reenviar-comprobante`, {
        method: 'POST',
        credentials: 'include',
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(construirMensajeError(res, data));
      }
      const destino = typeof data?.destinatario === 'string' ? data.destinatario : 'el cliente';
      const etiqueta = data?.anulado ? 'Comprobante ANULADO - REEMBOLSADO' : 'Comprobante PDF';
      toast.success(`${etiqueta} enviado a ${destino}`);
    } catch (error) {
      console.error('Error reenviando comprobante por correo:', error);
      toast.error(
        error instanceof Error ? error.message : 'No se pudo reenviar el comprobante por correo'
      );
    } finally {
      setReenviandoOrdenId(null);
    }
  };

  const handleCrearCategoria = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nuevaCategoria.trim()) return;
    try {
      const res = await fetch(`${API_URL}/api/categorias`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ nombre: nuevaCategoria.trim() }),
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        console.error('Error al crear categoría:', res.status, errorData);
        alert(`No se pudo crear la categoría: ${construirMensajeError(res, errorData)}`);
        return;
      }

      const creada: Categoria = await res.json();
      setNuevaCategoria('');
      registerUndoAction(
        'categorias',
        {
          tipo: 'crear',
          categoriaId: creada.id,
          nombre: creada.nombre,
        },
        `Categoría "${creada.nombre}" creada`
      );
      await Promise.all([cargarDatos(), refrescarCategorias()]);
    } catch (error) {
      console.error('Error de red al crear categoría:', error);
      toast.error('No se pudo conectar con el servidor al crear la categoría.');
    }
  };

  const handleIniciarEdicionCategoria = (cat: Categoria) => {
    setEditandoCategoriaId(cat.id);
    setNombreCategoriaEditado(cat.nombre);
  };

  const handleCancelarEdicionCategoria = () => {
    setEditandoCategoriaId(null);
    setNombreCategoriaEditado('');
  };

  const handleRenombrarCategoria = async (cat: Categoria) => {
    const nuevoNombre = nombreCategoriaEditado.trim();
    if (!nuevoNombre) {
      toast.error('El nombre de la categoría no puede estar vacío');
      return;
    }

    setGuardandoCategoria(true);
    try {
      const res = await fetch(`${API_URL}/api/categorias/${cat.id}`, {
        method: 'PUT',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ nombre: nuevoNombre }),
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        toast.error(construirMensajeError(res, errorData));
        return;
      }

      if (filtroCategoria === cat.nombre) {
        setFiltroCategoria(nuevoNombre);
      }
      setEditandoCategoriaId(null);
      setNombreCategoriaEditado('');
      if (cat.nombre !== nuevoNombre) {
        registerUndoAction(
          'categorias',
          {
            tipo: 'renombrar',
            categoriaId: cat.id,
            nombreAnterior: cat.nombre,
            nombreNuevo: nuevoNombre,
          },
          `Categoría renombrada a "${nuevoNombre}"`
        );
      } else {
        toast.success(`Categoría actualizada: "${nuevoNombre}"`);
      }
      await Promise.all([cargarDatos(), refrescarCategorias()]);
    } catch (error) {
      console.error('Error de red al renombrar categoría:', error);
      toast.error('No se pudo conectar con el servidor al renombrar la categoría.');
    } finally {
      setGuardandoCategoria(false);
    }
  };

  const handleConfirmarEliminarCategoria = async () => {
    if (!categoriaAEliminar) return;
    setEliminandoCategoria(true);
    try {
      const res = await fetch(`${API_URL}/api/categorias/${categoriaAEliminar.id}`, {
        method: 'DELETE',
        credentials: 'include',
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        toast.error(construirMensajeError(res, errorData));
        return;
      }

      const data = await res.json().catch(() => null);
      if (filtroCategoria === categoriaAEliminar.nombre) {
        setFiltroCategoria('');
      }
      if (editandoCategoriaId === categoriaAEliminar.id) {
        handleCancelarEdicionCategoria();
      }
      registerUndoAction(
        'categorias',
        {
          tipo: 'eliminar',
          categoriaIdOriginal: categoriaAEliminar.id,
          nombre: data?.nombre ?? categoriaAEliminar.nombre,
          orden: typeof data?.orden === 'number' ? data.orden : (categoriaAEliminar.orden ?? 0),
          productoIds: Array.isArray(data?.productos_desvinculados_ids)
            ? data.productos_desvinculados_ids
            : [],
        },
        data?.detail ||
          `Categoría "${categoriaAEliminar.nombre}" eliminada. Los productos asociados pasaron a "General".`
      );
      setCategoriaAEliminar(null);
      await Promise.all([cargarDatos(), refrescarCategorias()]);
    } catch (error) {
      console.error('Error de red al eliminar categoría:', error);
      toast.error('No se pudo conectar con el servidor al eliminar la categoría.');
    } finally {
      setEliminandoCategoria(false);
    }
  };

  // Sincronización post-undo y atajo global Ctrl+Z / Cmd+Z (AdminUndoContext — RN-17)
  useEffect(() => {
    afterUndoHandlerRef.current = async (payload: AfterUndoPayload) => {
      if (payload.renamedCategory && filtroCategoria === payload.renamedCategory.from) {
        setFiltroCategoria(payload.renamedCategory.to);
      }
      if (payload.deletedCategoryName && filtroCategoria === payload.deletedCategoryName) {
        setFiltroCategoria('');
      }
      await Promise.all([cargarDatos(), refrescarCategorias()]);
    };
  }, [afterUndoHandlerRef, filtroCategoria, cargarDatos, refrescarCategorias]);

  const activeUndoSection: AdminUndoSection | null =
    activeTab === 'inventario'
      ? 'productos'
      : activeTab === 'categorias'
        ? 'categorias'
        : activeTab === 'pedidos'
          ? 'ordenes'
          : null;

  useAdminUndoShortcut(
    activeUndoSection,
    modalAbierto || ordenSeleccionada !== null || categoriaAEliminar !== null
  );

  const handleDragEndCategorias = async (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;

    const ordenAnterior = categorias.map((c, idx) => ({
      id: c.id,
      orden: c.orden ?? idx,
    }));
    const oldIndex = categorias.findIndex((c) => c.id === active.id);
    const newIndex = categorias.findIndex((c) => c.id === over.id);
    const nuevoOrden = arrayMove(categorias, oldIndex, newIndex).map((cat, idx) => ({
      ...cat,
      orden: idx,
    }));

    setCategorias(nuevoOrden);

    try {
      const res = await fetch(`${API_URL}/api/categorias/reordenar`, {
        method: 'PUT',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(nuevoOrden.map((c) => ({ id: c.id, orden: c.orden }))),
      });
      if (res.ok) {
        registerUndoAction(
          'categorias',
          { tipo: 'reordenar', ordenAnterior },
          'Orden de categorías actualizado'
        );
        await refrescarCategorias();
      }
    } catch (error) {
      console.error('Error al reordenar categorías:', error);
    }
  };

  const productosFiltrados = useMemo(() => {
    const termino = normalizar(busqueda);
    const categoria = filtroCategoria.trim();
    const categoriaFisica =
      categoria && categoria !== 'general'
        ? categorias.find((c) => c.nombre === categoria) ?? null
        : null;

    return productos.filter((p) => {
      const coincideTexto = !termino || normalizar(p.nombre).includes(termino);
      const coincideCat = !categoria
        ? true
        : categoria === 'general'
          ? p.categoria_id === null || p.categoria_id === undefined
          : categoriaFisica
            ? p.categoria_id === categoriaFisica.id
            : p.categoria === categoria;
      return coincideTexto && coincideCat;
    });
  }, [productos, categorias, busqueda, filtroCategoria]);

  const cantidadProductosSinCategoria = useMemo(
    () =>
      productos.filter(
        (p) => p.activo !== false && (p.categoria_id === null || p.categoria_id === undefined)
      ).length,
    [productos]
  );

  const ventasEfectivas = useMemo(
    () =>
      ordenes.filter((orden) =>
        ESTADOS_COMPROBANTE.includes((orden.estado || '').toLowerCase())
      ),
    [ordenes]
  );
  const intentosNoPagados = useMemo(
    () =>
      ordenes.filter((orden) =>
        ESTADOS_NO_PAGADOS.includes((orden.estado || '').toLowerCase())
      ),
    [ordenes]
  );
  const ordenesVisibles = verPendientes ? intentosNoPagados : ventasEfectivas;

  return (
    <div className="min-h-screen bg-slate-50 p-4 lg:p-6">
      <div className="max-w-6xl mx-auto space-y-4">
        {/* Encabezado */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-white p-4 rounded-xl shadow-sm border border-slate-200">
          <div>
            <h1 className="text-xl font-bold text-slate-900">Panel de Administración</h1>
            <p className="text-xs sm:text-sm text-slate-500">Gestiona inventario, categorías y pedidos de ElectroStore</p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/"
              className="inline-flex items-center justify-center gap-2 h-9 px-3.5 text-sm font-medium text-blue-600 bg-blue-50 rounded-lg hover:bg-blue-100 transition-colors"
            >
              ← Ir a la Tienda
            </Link>
            <button
              type="button"
              onClick={() => void onLogout()}
              className="inline-flex items-center justify-center h-9 px-3.5 text-sm font-medium text-slate-700 bg-slate-100 border border-slate-200 rounded-lg hover:bg-slate-200 transition-colors"
            >
              Cerrar sesión
            </button>
          </div>
        </div>

        {/* Pestañas */}
        <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2">
          {(['inventario', 'pedidos', 'categorias', 'banners', 'dashboard'] as TabName[]).map((tab) => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab)}
              className={`h-9 px-3.5 rounded-lg text-sm font-semibold transition-colors capitalize ${
                activeTab === tab
                  ? 'bg-slate-900 text-white shadow-sm'
                  : 'text-slate-600 hover:bg-gray-100'
              }`}
            >
              {tab === 'dashboard'
                ? 'Métricas'
                : tab === 'inventario'
                  ? 'Inventario'
                  : tab === 'pedidos'
                    ? 'Pedidos'
                    : tab === 'banners'
                      ? 'Banners'
                      : 'Categorías'}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="bg-white p-8 rounded-xl text-center text-slate-500 shadow-sm text-sm">
            Cargando datos...
          </div>
        ) : (
          <>
            {/* TAB: DASHBOARD */}
            {activeTab === 'dashboard' && (
              <div className="space-y-4">
                <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
                  <h2 className="text-base font-bold text-slate-900 mb-3">Ingresos por día (últimos 30 días)</h2>
                  {cargandoMetricas || !metricas ? (
                    <div className="h-[260px] flex items-center justify-center text-slate-500 text-sm">
                      Cargando métricas...
                    </div>
                  ) : metricas.ingresos_por_dia.length === 0 ? (
                    <div className="h-[260px] flex items-center justify-center text-slate-500 text-sm">
                      No hay ventas registradas en los últimos 30 días.
                    </div>
                  ) : (
                    <ResponsiveContainer width="100%" height={260}>
                      <AreaChart
                        data={metricas.ingresos_por_dia}
                        margin={{
                          top: 10,
                          right: 30,
                          left: 0,
                          bottom: 0,
                        }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis dataKey="fecha" tick={{ fontSize: 12 }} stroke="#64748b" />
                        <YAxis
                          tick={{ fontSize: 12 }}
                          stroke="#64748b"
                          tickFormatter={(value) => formatoARS(Number(value) || 0)}
                        />
                        <Tooltip
                          formatter={(value: unknown) => [formatoARS(Number(value) || 0), 'Ingresos']}
                          labelStyle={{ color: '#0f172a' }}
                          contentStyle={{ borderRadius: '8px', border: '1px solid #e2e8f0' }}
                        />
                        <Area type="monotone" dataKey="total" stroke="#2563eb" fill="#3b82f6" fillOpacity={0.2} />
                      </AreaChart>
                    </ResponsiveContainer>
                  )}
                </div>

                <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
                  <h2 className="text-base font-bold text-slate-900 mb-3">Top 3 Productos más vendidos</h2>
                  {cargandoMetricas || !metricas ? (
                    <div className="py-6 text-center text-slate-500 text-sm">Cargando ranking...</div>
                  ) : metricas.top_productos.length === 0 ? (
                    <div className="py-6 text-center text-slate-500 text-sm">No hay productos vendidos en los últimos 30 días.</div>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      {metricas.top_productos.map((prod, index) => (
                        <div
                          key={prod.nombre}
                          className="bg-gradient-to-br from-slate-50 to-white border border-slate-200 rounded-xl p-3.5 hover:shadow-md transition-shadow"
                        >
                          <div className="flex items-center gap-2.5 mb-1.5">
                            <div className="w-7 h-7 rounded-full bg-blue-600 text-white font-bold text-xs flex items-center justify-center shrink-0">
                              {index + 1}
                            </div>
                            <h3 className="font-semibold text-slate-900 text-sm line-clamp-2">{prod.nombre}</h3>
                          </div>
                          <p className="text-xl font-extrabold text-blue-600">{prod.vendidos}</p>
                          <p className="text-xs text-slate-500">unidades vendidas</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB: INVENTARIO */}
            {activeTab === 'inventario' && (
              <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-4">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="flex flex-1 flex-wrap gap-2.5">
                    <input
                      type="text"
                      placeholder="Buscar producto..."
                      value={busqueda}
                      onChange={(e) => setBusqueda(e.target.value)}
                      className="min-w-0 flex-1 max-w-xs h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    <select
                      id="filtro-categoria"
                      name="filtro-categoria"
                      value={filtroCategoria}
                      onChange={(e) => setFiltroCategoria(e.target.value)}
                      className="relative z-10 shrink-0 h-9 px-3 border border-slate-300 rounded-lg text-sm bg-white cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500"
                    >
                      <option value="">Todas las categorías</option>
                      {categorias.map((c) => (
                        <option key={c.id} value={c.nombre}>
                          {c.nombre}
                        </option>
                      ))}
                      <option value="general">General (sin categoría)</option>
                    </select>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <UndoSectionButton section="productos" />
                    <input
                      ref={importInputRef}
                      type="file"
                      accept=".xlsx,.xls"
                      className="hidden"
                      onChange={handleImportarExcel}
                      disabled={importando}
                    />
                    <button
                      type="button"
                      onClick={() => importInputRef.current?.click()}
                      disabled={importando}
                      title="Columnas obligatorias: nombre, precio. Opcionales: descripcion, stock, categoria, marca, envio_gratis (si/no), cuotas_sin_interes (0, 3, 6, 9, 12, 18), alicuota_iva (21, 10.5, 0), especificaciones_tecnicas, imagen_url (múltiples separadas por | o columnas imagen_url_2..5)"
                      className="h-9 px-3.5 bg-emerald-600 text-white font-semibold text-sm rounded-lg hover:bg-emerald-700 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                    >
                      {importando ? 'Cargando...' : 'Importar Excel'}
                    </button>
                    <button
                      onClick={abrirModalCrear}
                      className="h-9 px-3.5 bg-blue-600 text-white font-semibold text-sm rounded-lg hover:bg-blue-700 transition-colors"
                    >
                      + Nuevo Producto
                    </button>
                  </div>
                </div>

                <div className="w-full overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs font-semibold text-slate-500 uppercase">
                        <th className="py-2 px-3">ID</th>
                        <th className="py-2 px-3">Producto</th>
                        <th className="py-2 px-3">Categoría</th>
                        <th className="py-2 px-3 text-right">Precio</th>
                        <th className="py-2 px-3 text-center">Stock</th>
                        <th className="py-2 px-3 text-center">Acciones</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-sm">
                      {productosFiltrados.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="py-8 px-3 text-center text-slate-500">
                            No hay productos que coincidan con los filtros.
                          </td>
                        </tr>
                      ) : (
                        productosFiltrados.map((prod) => (
                        <tr key={prod.id} className="hover:bg-slate-50 transition-colors">
                          <td className="py-2 px-3 text-slate-500">#{prod.id}</td>
                          <td className="py-2 px-3">
                            <div className="font-semibold text-slate-900">{prod.nombre}</div>
                            {(prod.marca || prod.envio_gratis) && (
                              <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                                {prod.marca && (
                                  <span className="text-[11px] font-medium text-slate-500">
                                    {prod.marca}
                                  </span>
                                )}
                                {prod.envio_gratis && (
                                  <span className="inline-block px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-semibold">
                                    Envío gratis
                                  </span>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="py-2 px-3 text-slate-600">{prod.categoria}</td>
                          <td className="py-2 px-3 text-right font-medium text-slate-900 tabular-nums">
                            <div>{formatoARS(prod.precio)}</div>
                            {(() => {
                              const resumen = obtenerResumenCuotasProducto(
                                prod.precio,
                                prod,
                                configPagos
                              );
                              if (resumen.tipo === 'sin_interes') {
                                return (
                                  <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-semibold">
                                    {resumen.cuotasSinInteresEfectivas} cuotas s/i
                                  </span>
                                );
                              }
                              if (resumen.tipo === 'un_pago') {
                                return (
                                  <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 text-[10px] font-semibold">
                                    Solo 1 pago
                                  </span>
                                );
                              }
                              return (
                                <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-slate-50 text-slate-600 border border-slate-200 text-[10px] font-medium">
                                  Hasta {resumen.cuotasProducto} c/interés
                                </span>
                              );
                            })()}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <span
                              className={`inline-block px-2 py-0.5 rounded-full text-xs font-semibold ${getStockBadgeClass(
                                prod.stock
                              )}`}
                            >
                              {prod.stock} u.
                            </span>
                          </td>
                          <td className="py-2 px-3 text-center">
                            <div className="flex items-center justify-center gap-1.5">
                              <button
                                onClick={() => abrirModalEditar(prod)}
                                className="p-1.5 text-slate-500 hover:text-blue-600 hover:bg-blue-50 rounded-lg transition-colors"
                                title="Editar"
                              >
                                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                                </svg>
                              </button>
                              <button
                                onClick={() => handleEliminarProducto(prod.id)}
                                className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                                title="Eliminar"
                              >
                                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                                </svg>
                              </button>
                            </div>
                          </td>
                        </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* TAB: PEDIDOS */}
            {activeTab === 'pedidos' && (
              <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => setVerPendientes(false)}
                      className={`h-9 px-3.5 rounded-lg text-xs font-semibold transition-colors ${
                        !verPendientes
                          ? 'bg-blue-600 text-white'
                          : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                      }`}
                    >
                      Ventas efectivas ({ventasEfectivas.length})
                    </button>
                    <button
                      onClick={() => setVerPendientes(true)}
                      className={`h-9 px-3.5 rounded-lg text-xs font-semibold transition-colors ${
                        verPendientes
                          ? 'bg-amber-600 text-white'
                          : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                      }`}
                    >
                      Ver intentos pendientes ({intentosNoPagados.length})
                    </button>
                  </div>
                  <UndoSectionButton section="ordenes" />
                </div>
                <div className="w-full overflow-x-auto">
                  <table className="w-full min-w-[900px] text-left border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs font-semibold text-slate-500 uppercase">
                        <th className="py-2 px-3">ID</th>
                        <th className="py-2 px-3">Fecha</th>
                        <th className="py-2 px-3">Cliente</th>
                        <th className="py-2 px-3">Envío</th>
                        <th className="py-2 px-3 text-right">Total</th>
                        <th className="py-2 px-3 text-center">Estado</th>
                        <th className="py-2 px-3 text-center">Estado de Envío</th>
                        <th className="py-2 px-3 text-center">Acciones</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-sm">
                      {ordenesVisibles.length === 0 && (
                        <tr>
                          <td colSpan={8} className="py-8 px-3 text-center text-slate-500">
                            {verPendientes
                              ? 'No hay intentos pendientes o fallidos para revisar.'
                              : 'Todavía no hay ventas efectivas.'}
                          </td>
                        </tr>
                      )}
                      {ordenesVisibles.map((orden) => (
                        <tr key={orden.id} className="hover:bg-slate-50">
                          <td className="py-2 px-3 font-medium text-slate-700">#{orden.id}</td>
                          <td className="py-2 px-3 text-slate-500 whitespace-nowrap">{formatearFecha(orden.fecha_creacion)}</td>
                          <td className="py-2 px-3 text-slate-700">
                            {orden.cliente?.nombre || 'Cliente'}
                          </td>
                          <td className="py-2 px-3 text-slate-600 capitalize">{orden.tipo_envio}</td>
                          <td className="py-2 px-3 text-right font-bold text-slate-900 tabular-nums whitespace-nowrap">
                            {formatoARS(orden.total)}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <span
                              className={`inline-block px-2.5 py-0.5 rounded-full text-xs font-semibold ${getEstadoBadgeClass(
                                orden.estado
                              )}`}
                            >
                              {getEstadoLabel(orden.estado)}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-center">
                            {ESTADOS_NO_PAGADOS.includes((orden.estado || '').toLowerCase()) ? (
                              <span className="inline-block px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 text-slate-500">
                                Sin pago
                              </span>
                            ) : (orden.estado || '').toLowerCase() === 'reembolsado' ? (
                              <span className="inline-block px-2.5 py-1 rounded-lg text-xs font-semibold bg-rose-50 text-rose-600">
                                Reembolsado
                              </span>
                            ) : (
                              <select
                                value={orden.estado_envio || 'Preparando'}
                                onChange={(e) => actualizarEstadoEnvio(orden.id, e.target.value)}
                                className="h-8 px-2.5 border border-slate-300 rounded-lg text-xs font-medium text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                              >
                                <option value="Preparando">Preparando</option>
                                <option value="Listo para Retiro">Listo para Retiro</option>
                                {orden.tipo_envio !== 'retiro_local' && (
                                  <option value="Enviado">Enviado</option>
                                )}
                                <option value="Entregado">Entregado</option>
                              </select>
                            )}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <div className="flex items-center justify-center gap-1.5">
                              {orden.tipo_envio !== 'retiro_local' ? (
                                <button
                                  onClick={() => descargarEtiquetaEnvio(orden.id)}
                                  className="p-1.5 text-slate-500 hover:text-emerald-600 hover:bg-emerald-50 rounded-lg transition-colors"
                                  title="Etiqueta de envío"
                                >
                                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 17a2 2 0 11-4 0 2 2 0 014 0zM19 17a2 2 0 11-4 0 2 2 0 014 0z" />
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16V6a1 1 0 00-1-1H4a1 1 0 00-1 1v10a1 1 0 001 1h1m8-1a1 1 0 01-1 1H9m4-1V8a1 1 0 011-1h2.586a1 1 0 01.707.293l3.414 3.414a1 1 0 01.293.707V16a1 1 0 01-1 1h-1m-6-1a1 1 0 001 1h1M5 17a2 2 0 104 0m-4 0a2 2 0 114 0m6 0a2 2 0 104 0 2 2 0 00-4 0m-2 0a2 2 0 114 0" />
                                  </svg>
                                </button>
                              ) : (
                                <span className="inline-block w-7 h-7" aria-hidden="true" />
                              )}
                              {ESTADOS_COMPROBANTE.includes((orden.estado || '').toLowerCase()) && (
                                <>
                                  <button
                                    type="button"
                                    onClick={() => descargarComprobantePDF(orden.id)}
                                    className="px-2 py-1 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors whitespace-nowrap"
                                    title="Descargar comprobante PDF"
                                  >
                                    Comprobante PDF
                                  </button>
                                  <button
                                    type="button"
                                    disabled={reenviandoOrdenId === orden.id}
                                    onClick={() => reenviarComprobanteEmail(orden.id)}
                                    className="px-2 py-1 text-xs font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 rounded-lg hover:bg-indigo-100 disabled:opacity-50 transition-colors whitespace-nowrap"
                                    title="Reenviar comprobante PDF por correo al cliente"
                                  >
                                    {reenviandoOrdenId === orden.id
                                      ? 'Enviando...'
                                      : 'Reenviar comprobante'}
                                  </button>
                                </>
                              )}
                              <button
                                onClick={() => setOrdenSeleccionada(orden)}
                                className="px-2.5 py-1 text-xs font-semibold text-slate-700 bg-slate-100 rounded-lg hover:bg-slate-200 transition-colors whitespace-nowrap"
                              >
                                Ver Detalle
                              </button>
                              {ESTADOS_NO_PAGADOS.includes((orden.estado || '').toLowerCase()) && (
                                <button
                                  onClick={() => handleEliminarOrden(orden.id)}
                                  className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                                  title="Eliminar intento de orden"
                                >
                                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                                  </svg>
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* TAB: CATEGORÍAS */}
            {activeTab === 'categorias' && (
              <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-4 max-w-2xl">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">Gestión de Categorías</h2>
                    <p className="text-xs text-slate-500">
                      Arrastrá desde ☰ para reordenar, editá nombres o usá Ctrl+Z para deshacer el último cambio.
                    </p>
                  </div>
                  <UndoSectionButton section="categorias" />
                </div>

                <form onSubmit={handleCrearCategoria} className="flex gap-2.5">
                  <input
                    type="text"
                    placeholder="Nueva categoría..."
                    value={nuevaCategoria}
                    onChange={(e) => setNuevaCategoria(e.target.value)}
                    className="flex-1 h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="submit"
                    className="h-9 px-4 bg-blue-600 text-white font-semibold text-sm rounded-lg hover:bg-blue-700"
                  >
                    Agregar
                  </button>
                </form>

                <DndContext
                  sensors={sensors}
                  collisionDetection={closestCenter}
                  onDragEnd={handleDragEndCategorias}
                >
                  <SortableContext
                    items={categorias.map((c) => c.id)}
                    strategy={verticalListSortingStrategy}
                  >
                    <div className="space-y-2">
                      {categorias.map((cat, idx) => (
                        <SortableCategoriaItem
                          key={cat.id}
                          categoria={cat}
                          posicion={idx + 1}
                          cantidadProductos={
                            productos.filter((p) => p.categoria_id === cat.id || p.categoria === cat.nombre).length
                          }
                          estaEditando={editandoCategoriaId === cat.id}
                          nombreEditado={nombreCategoriaEditado}
                          guardandoEdicion={guardandoCategoria}
                          onIniciarEdicion={handleIniciarEdicionCategoria}
                          onCambiarNombreEditado={setNombreCategoriaEditado}
                          onGuardarEdicion={handleRenombrarCategoria}
                          onCancelarEdicion={handleCancelarEdicionCategoria}
                          onSolicitarEliminar={setCategoriaAEliminar}
                        />
                      ))}
                    </div>
                  </SortableContext>
                </DndContext>

                {/* Fila informativa de solo lectura para la categoría virtual General (RN-16) */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 py-2.5 px-3 bg-slate-50/90 border border-dashed border-slate-200 rounded-xl">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-slate-700 text-sm">General (por defecto)</span>
                      <span className="px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500 bg-slate-200/70 rounded-full">
                        Virtual
                      </span>
                    </div>
                    <span className="text-xs text-slate-500">
                      {cantidadProductosSinCategoria} producto
                      {cantidadProductosSinCategoria === 1 ? '' : 's'} sin categoría
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-400 shrink-0">Solo lectura</span>
                </div>
              </div>
            )}

            {/* TAB: BANNERS */}
            {activeTab === 'banners' && <AdminBannersTab />}
          </>
        )}
      </div>

      {/* MODAL CREAR / EDITAR PRODUCTO */}
      <Modal
        isOpen={modalAbierto}
        onClose={() => setModalAbierto(false)}
        title={editandoProducto ? `Editar: ${editandoProducto.nombre}` : 'Nuevo Producto'}
        maxWidth="w-11/12 max-w-5xl"
        bodyClassName="flex flex-1 min-h-0 flex-col overflow-hidden"
      >
        <form
          id="producto-form"
          onSubmit={handleGuardarProducto}
          className="grid flex-1 min-h-0 grid-cols-1 gap-8 overflow-y-auto p-6 lg:grid-cols-2"
        >
          <div className="space-y-3.5">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">Nombre</label>
              <input
                type="text"
                required
                value={nombre}
                onChange={(e) => setNombre(e.target.value)}
                className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Precio</label>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={precio}
                  onChange={(e) => setPrecio(e.target.value)}
                  className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Stock</label>
                <input
                  type="number"
                  required
                  value={stock}
                  onChange={(e) => setStock(e.target.value)}
                  className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Categoría</label>
                <select
                  value={categoriaId}
                  onChange={(e) => setCategoriaId(e.target.value)}
                  className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <option value="">General (sin categoría)</option>
                  {categorias.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nombre}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Marca</label>
                <input
                  type="text"
                  maxLength={80}
                  value={marca}
                  onChange={(e) => setMarca(e.target.value)}
                  placeholder="Ej: MSI, Logitech (vacío = Genérico)"
                  className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-start">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">
                  Cuotas en Checkout Pro (Mercado Pago)
                </label>
                <select
                  value={resolverCuotasEfectivasProducto(
                    { max_cuotas: maxCuotas },
                    configPagos.cuotas_disponibles
                  )}
                  onChange={(e) => setMaxCuotas(Number(e.target.value))}
                  className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {configPagos.cuotas_disponibles.map((c) => {
                    const esUnPago = c === 1;
                    const esSinInteres =
                      !esUnPago && c <= configPagos.max_cuotas_sin_interes_cuenta;
                    const etiqueta = esUnPago
                      ? 'Solo 1 pago (Sin Interés)'
                      : esSinInteres
                        ? `${c} cuotas (Sin Interés)`
                        : `Hasta ${c} cuotas (Con interés de MP)`;
                    return (
                      <option key={c} value={c}>
                        {etiqueta}
                      </option>
                    );
                  })}
                </select>
                {Number(precio) > 0 && (() => {
                  const resumenPreview = obtenerResumenCuotasProducto(
                    Number(precio),
                    { max_cuotas: maxCuotas },
                    configPagos
                  );
                  return (
                    <p
                      className={`mt-1.5 text-xs font-medium rounded-lg px-2.5 py-1 border ${
                        resumenPreview.tipo === 'sin_interes'
                          ? 'text-blue-700 bg-blue-50 border-blue-200'
                          : 'text-slate-700 bg-slate-50 border-slate-200'
                      }`}
                    >
                      En tienda se mostrará: <strong>{resumenPreview.textoCorto}</strong>
                    </p>
                  );
                })()}
                <p className="mt-1.5 text-[11px] leading-snug text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5">
                  Planes detectados de tu cuenta de Mercado Pago:{' '}
                  <strong>{configPagos.cuotas_disponibles.join(', ')} cuotas</strong>.{' '}
                  {configPagos.max_cuotas_sin_interes_cuenta > 1
                    ? `Hasta ${configPagos.max_cuotas_sin_interes_cuenta} cuotas sin interés activas en tu cuenta.`
                    : 'Sin cuotas sin interés activas en tu cuenta de MP.'}
                </p>
              </div>

              <div className="pt-1 sm:pt-6">
                <label className="inline-flex items-center gap-2.5 h-9 px-3 rounded-lg border border-slate-200 bg-slate-50 cursor-pointer select-none w-full">
                  <input
                    type="checkbox"
                    checked={envioGratis}
                    onChange={(e) => setEnvioGratis(e.target.checked)}
                    className="w-4 h-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                  />
                  <span className="text-sm font-medium text-slate-700">Envío gratis</span>
                </label>
              </div>
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                Alícuota IVA
              </label>
              <select
                value={alicuotaIva}
                onChange={(e) => setAlicuotaIva(Number(e.target.value))}
                className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                {ALICUOTAS_IVA_OPCIONES.map((op) => (
                  <option key={op.value} value={op.value}>
                    {op.label}
                  </option>
                ))}
              </select>
              {Number(precio) > 0 && (
                <p className="mt-1.5 text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 tabular-nums">
                  {alicuotaIva === 0 ? (
                    <span>Exento de impuestos nacionales ({formatoARS(Number(precio))})</span>
                  ) : (
                    <>
                      Precio sin Impuestos Nacionales:{' '}
                      <strong className="text-slate-800">
                        {formatoARS(calcularPrecioSinImpuestos(Number(precio), alicuotaIva))}
                      </strong>
                    </>
                  )}
                </p>
              )}
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                Descripción del Producto
              </label>
              <textarea
                rows={4}
                value={descripcion}
                onChange={(e) => setDescripcion(e.target.value)}
                placeholder="Detalles técnicos, características, materiales..."
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div>
            <div>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label className="block text-sm font-medium text-slate-700">
                  Imágenes del Producto
                </label>
                <span className="text-xs font-semibold text-slate-500">
                  Imágenes actuales ({currentImages.length + imagenes.length + urlsExternasPendientes.length}/{MAX_PRODUCT_IMAGES})
                </span>
              </div>

              {editandoProducto && (
                <div className="mb-3">
                  {currentImages.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 px-4 py-3 text-xs text-slate-400 text-center">
                      No hay imágenes guardadas. Agregá archivos o URLs externas abajo.
                    </div>
                  ) : (
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                      {currentImages.map((img, index) => (
                        <div
                          key={img.id}
                          className={`relative group rounded-xl overflow-hidden border bg-slate-50 flex flex-col ${
                            index === 0 ? 'border-blue-500 ring-1 ring-blue-200' : 'border-slate-200'
                          }`}
                        >
                          <div className="relative h-24 w-full bg-white">
                            <img
                              src={resolveImageUrl(img.url)}
                              alt={`Imagen ${index + 1}`}
                              referrerPolicy="no-referrer"
                              className="h-full w-full object-contain p-1"
                            />
                            {index === 0 ? (
                              <span className="absolute top-1 left-1 rounded-md bg-blue-600 px-1.5 py-0.5 text-[10px] font-bold text-white shadow-xs">
                                Principal
                              </span>
                            ) : (
                              <span className="absolute top-1 left-1 rounded-md bg-slate-800/75 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                #{index + 1}
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => removeCurrentImage(img.id)}
                              aria-label={`Eliminar imagen ${index + 1}`}
                              title="Quitar imagen"
                              className="absolute top-1 right-1 flex h-6 w-6 items-center justify-center rounded-md bg-red-600/90 text-xs font-bold text-white shadow-xs hover:bg-red-700 transition-colors"
                            >
                              ×
                            </button>
                          </div>

                          <div className="flex items-center justify-between gap-1 px-1.5 py-1 bg-slate-50 border-t border-slate-100">
                            {index > 0 ? (
                              <button
                                type="button"
                                onClick={() => makePrimaryCurrentImage(index)}
                                className="text-[10px] font-semibold text-blue-700 hover:text-blue-900 truncate"
                              >
                                Hacer principal
                              </button>
                            ) : (
                              <span className="text-[10px] font-medium text-blue-600">
                                Portada
                              </span>
                            )}
                            <div className="flex items-center gap-0.5 shrink-0">
                              <button
                                type="button"
                                onClick={() => moveCurrentImage(index, -1)}
                                disabled={index === 0}
                                aria-label="Mover imagen hacia atrás"
                                className="h-5 w-5 inline-flex items-center justify-center rounded text-[10px] font-bold text-slate-600 hover:bg-slate-200 disabled:opacity-30"
                              >
                                ‹
                              </button>
                              <button
                                type="button"
                                onClick={() => moveCurrentImage(index, 1)}
                                disabled={index === currentImages.length - 1}
                                aria-label="Mover imagen hacia adelante"
                                className="h-5 w-5 inline-flex items-center justify-center rounded text-[10px] font-bold text-slate-600 hover:bg-slate-200 disabled:opacity-30"
                              >
                                ›
                              </button>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              <p className="text-xs font-medium text-slate-500 mb-1">
                {editandoProducto ? 'Subir nuevas imágenes locales' : 'Seleccioná imágenes locales'}
              </p>
              <input
                type="file"
                multiple
                accept="image/*"
                disabled={currentImages.length + imagenes.length + urlsExternasPendientes.length >= MAX_PRODUCT_IMAGES}
                onChange={handleImagenesChange}
                className="w-full text-sm text-slate-600 file:mr-4 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100 disabled:opacity-50"
              />
              {imagenes.length > 0 && (
                <div className="mt-2 grid grid-cols-3 sm:grid-cols-4 gap-2">
                  {imagenes.map((nueva, index) => (
                    <div
                      key={nueva.previewUrl}
                      className="relative group rounded-xl overflow-hidden border border-blue-200 bg-blue-50"
                    >
                      <img
                        src={nueva.previewUrl}
                        alt={nueva.file.name}
                        className="h-24 w-full object-cover"
                      />
                      <span className="absolute bottom-1 left-1 rounded bg-blue-600/80 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                        Nueva
                      </span>
                      <button
                        type="button"
                        onClick={() => removeNewImage(index)}
                        aria-label={`Quitar imagen nueva ${index + 1}`}
                        className="absolute top-1 right-1 flex h-6 w-6 items-center justify-center rounded-md bg-red-600/90 text-xs font-bold text-white hover:bg-red-700"
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="mt-3 space-y-2">
                <label className="block text-xs font-medium text-slate-600">
                  O agregar imágenes por URL externa (https://... · hasta {MAX_PRODUCT_IMAGES} en total)
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={imagenUrlExterna}
                    onChange={(e) => setImagenUrlExterna(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleAgregarUrlExterna();
                      }
                    }}
                    disabled={currentImages.length + imagenes.length + urlsExternasPendientes.length >= MAX_PRODUCT_IMAGES}
                    placeholder="https://ejemplo.com/foto.jpg (podés pegar varias separadas por |)"
                    className="flex-1 h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-slate-100"
                  />
                  <button
                    type="button"
                    onClick={handleAgregarUrlExterna}
                    disabled={
                      !imagenUrlExterna.trim() ||
                      currentImages.length + imagenes.length + urlsExternasPendientes.length >= MAX_PRODUCT_IMAGES
                    }
                    className="h-9 px-3 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 disabled:opacity-40 shrink-0 transition-colors"
                  >
                    + Agregar URL
                  </button>
                </div>

                {urlsExternasPendientes.length > 0 && (
                  <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 pt-1">
                    {urlsExternasPendientes.map((urlExt, idx) => (
                      <div
                        key={`${urlExt}-${idx}`}
                        className="relative rounded-xl overflow-hidden border border-emerald-200 bg-emerald-50/40"
                      >
                        <img
                          src={resolveImageUrl(urlExt)}
                          alt={`URL nueva ${idx + 1}`}
                          referrerPolicy="no-referrer"
                          className="h-20 w-full object-contain bg-white p-1"
                        />
                        <span className="absolute bottom-1 left-1 rounded bg-emerald-600/90 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                          URL
                        </span>
                        <button
                          type="button"
                          onClick={() => removePendingExternalUrl(idx)}
                          aria-label={`Quitar URL externa ${idx + 1}`}
                          className="absolute top-1 right-1 flex h-5 w-5 items-center justify-center rounded-md bg-red-600/90 text-xs font-bold text-white hover:bg-red-700"
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {editandoProducto && imagenes.length === 0 && urlsExternasPendientes.length === 0 && currentImages.length > 0 && (
                  <p className="text-xs text-slate-400">
                    Las imágenes que no quites se conservan con el orden mostrado (la primera es la Principal).
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="lg:col-span-2">
            <AdminTechSpecsEditor
              key={editandoProducto ? `specs-${editandoProducto.id}` : 'specs-nuevo'}
              value={especificacionesTecnicas}
              onChange={setEspecificacionesTecnicas}
            />
          </div>
        </form>

        <div className="flex shrink-0 justify-end gap-3 border-t border-slate-100 bg-white p-4">
          <button
            type="button"
            onClick={() => setModalAbierto(false)}
            className="px-4 py-2 text-sm font-medium text-slate-600 bg-slate-100 rounded-xl hover:bg-slate-200"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={guardando}
            form="producto-form"
            className="px-5 py-2 text-sm font-semibold text-white bg-blue-600 rounded-xl hover:bg-blue-700 disabled:opacity-50"
          >
            {guardando ? 'Guardando...' : 'Guardar Cambios'}
          </button>
        </div>
      </Modal>

      {/* MODAL CONFIRMAR ELIMINACIÓN DE CATEGORÍA */}
      <Modal
        isOpen={categoriaAEliminar !== null}
        onClose={() => !eliminandoCategoria && setCategoriaAEliminar(null)}
        title="Eliminar categoría"
      >
        <div className="space-y-4 text-sm text-slate-700">
          <p>
            ¿Seguro que deseas eliminar la categoría{' '}
            <strong className="text-slate-900">{categoriaAEliminar?.nombre}</strong>?
          </p>
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-amber-900">
            Todos los productos asociados a esta categoría (incluyendo los dados de baja lógica)
            pasarán automáticamente a la categoría <strong>&quot;General&quot;</strong>. No se eliminará
            ningún producto.
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              disabled={eliminandoCategoria}
              onClick={() => setCategoriaAEliminar(null)}
              className="px-4 py-2 text-sm font-medium text-slate-600 bg-slate-100 rounded-xl hover:bg-slate-200 disabled:opacity-50"
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={eliminandoCategoria}
              onClick={handleConfirmarEliminarCategoria}
              className="px-4 py-2 text-sm font-semibold text-white bg-red-600 rounded-xl hover:bg-red-700 disabled:opacity-50"
            >
              {eliminandoCategoria ? 'Eliminando...' : 'Eliminar categoría'}
            </button>
          </div>
        </div>
      </Modal>

      {/* MODAL DETALLE DE ORDEN */}
      <Modal
        isOpen={ordenSeleccionada !== null}
        onClose={() => setOrdenSeleccionada(null)}
        title={`Detalle del Pedido #${ordenSeleccionada?.id ?? ''}`}
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-sm text-slate-700">
          
          {/* Columna Izquierda: Datos del Comprador */}
          <div className="space-y-2 bg-slate-50 p-4 rounded-xl border border-slate-100">
            <h4 className="font-semibold text-slate-900 border-b border-slate-200 pb-2 mb-3">Datos del Comprador</h4>
            <p><strong>Nombre:</strong> {ordenSeleccionada?.cliente?.nombre || 'N/A'}</p>
            <p><strong>Email:</strong> {ordenSeleccionada?.cliente?.email || 'N/A'}</p>
            <p><strong>Teléfono:</strong> {ordenSeleccionada?.cliente?.telefono || 'N/A'}</p>
          </div>

          {/* Columna Derecha: Datos de Envío */}
          <div className="space-y-2 bg-slate-50 p-4 rounded-xl border border-slate-100">
            <h4 className="font-semibold text-slate-900 border-b border-slate-200 pb-2 mb-3">
              {ordenSeleccionada?.direccion_envio && ordenSeleccionada.direccion_envio !== 'Retiro en local' 
                ? 'Envío a Domicilio' 
                : 'Retiro en Sucursal'}
            </h4>
            
            {(() => {
              const parsed = parsearDireccion(ordenSeleccionada?.direccion_envio);

              if (parsed.tipo === 'retiro') {
                return <p className="text-slate-500 italic">El cliente retirará el pedido en el local.</p>;
              }

              if (parsed.tipo === 'texto') {
                return <p>{parsed.texto}</p>;
              }

              const dir = parsed.dir;

              return (
                <div className="space-y-1 text-xs sm:text-sm">
                  <p><strong className="text-slate-900">Recibe:</strong> {dir.nombre_destinatario || ordenSeleccionada?.cliente?.nombre}</p>
                  {dir.dni_destinatario && <p><strong className="text-slate-900">DNI:</strong> {dir.dni_destinatario}</p>}
                  {dir.telefono_destinatario && <p><strong className="text-slate-900">Tel. Contacto:</strong> {dir.telefono_destinatario}</p>}
                  <p className="mt-2 pt-2 border-t border-slate-200">
                    <strong className="text-slate-900">Dirección:</strong><br />
                    {dir.calle} {dir.numero} {dir.piso ? ` - Piso/Depto: ${dir.piso}` : ''}
                  </p>
                  <p>{dir.localidad}, {dir.provincia} (CP: {dir.codigo_postal})</p>
                  {dir.indicaciones && (
                    <p className="mt-1 text-slate-500"><strong className="text-slate-700">Ref:</strong> {dir.indicaciones}</p>
                  )}
                </div>
              );
            })()}
          </div>
        </div>

        {/* Lista de Productos */}
        <div className="mt-6 border border-slate-200 rounded-xl overflow-hidden">
          <div className="bg-slate-50 px-4 py-2 border-b border-slate-200">
            <h4 className="font-semibold text-sm text-slate-900">Productos del Pedido</h4>
          </div>
          <ul className="divide-y divide-slate-100 text-sm">
            {ordenSeleccionada?.items?.map((item, idx) => (
              <li key={idx} className="flex justify-between items-center p-4 bg-white hover:bg-slate-50 transition-colors">
                <span className="text-slate-700">
                  <span className="font-semibold text-slate-900 mr-2">{item.cantidad}x</span> 
                  {item.producto?.nombre || `Producto #${item.producto_id}`}
                </span>
                <span className="font-medium text-slate-900">{formatoARS(item.precio_unitario * item.cantidad)}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Totales */}
        <div className="mt-4 flex flex-col items-end gap-1 px-2 text-sm">
          {/* Si hay un costo de envío mayor a 0, lo mostramos sin importar cómo se llame el tipo de envío */}
          {ordenSeleccionada?.costo_envio && ordenSeleccionada.costo_envio > 0 ? (
            <div className="flex justify-between w-48 text-slate-500">
              <span>Costo de envío:</span>
              <span>{formatoARS(ordenSeleccionada.costo_envio)}</span>
            </div>
          ) : null}
          <div className="flex justify-between w-48 pt-2 border-t border-slate-200 font-bold text-lg text-blue-600">
            <span>Total:</span>
            <span>{formatoARS(ordenSeleccionada?.total ?? 0)}</span>
          </div>
          <div className="pt-4 mt-4 w-full flex flex-wrap justify-end gap-3">
            {ordenSeleccionada &&
              ESTADOS_COMPROBANTE.includes((ordenSeleccionada.estado || '').toLowerCase()) && (
                <>
                  <button
                    type="button"
                    onClick={() => descargarComprobantePDF(ordenSeleccionada.id)}
                    className="px-4 py-2 text-sm font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors"
                  >
                    Comprobante PDF
                  </button>
                  <button
                    type="button"
                    disabled={reenviandoOrdenId === ordenSeleccionada.id}
                    onClick={() => reenviarComprobanteEmail(ordenSeleccionada.id)}
                    className="px-4 py-2 text-sm font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 rounded-lg hover:bg-indigo-100 disabled:opacity-50 transition-colors"
                  >
                    {reenviandoOrdenId === ordenSeleccionada.id
                      ? 'Enviando...'
                      : 'Reenviar comprobante'}
                  </button>
                </>
              )}
            {ordenSeleccionada &&
              ESTADOS_PAGADOS.includes((ordenSeleccionada.estado || '').toLowerCase()) && (
                <button
                  type="button"
                  disabled={reembolsandoOrdenId === ordenSeleccionada.id}
                  onClick={async () => {
                    if (reembolsandoOrdenId === ordenSeleccionada.id) return;
                    const ordenId = ordenSeleccionada.id;
                    const yaDespachada = ['enviado', 'entregado'].includes(
                      (ordenSeleccionada.estado || '').toLowerCase()
                    );
                    const mensajeConfirm = yaDespachada
                      ? '¿Confirmas el reembolso total vía Mercado Pago? Esta orden ya fue despachada/entregada, por lo que el stock NO se restaurará automáticamente. Esta acción es irreversible.'
                      : '¿Confirmas el reembolso total vía Mercado Pago? Se restaurará el stock y esta acción es irreversible.';
                    if (!window.confirm(mensajeConfirm)) {
                      return;
                    }
                    setReembolsandoOrdenId(ordenId);
                    try {
                      const res = await fetch(`${API_URL}/api/ordenes/${ordenId}/reembolso`, {
                        method: 'POST',
                        credentials: 'include',
                      });
                      const data = await res.json().catch(() => null);
                      if (res.ok) {
                        setOrdenes((prev) =>
                          prev.map((o) =>
                            o.id === ordenId ? { ...o, estado: 'reembolsado' } : o
                          )
                        );
                        setOrdenSeleccionada((prev) => (prev ? { ...prev, estado: 'reembolsado' } : prev));
                        if (data?.comprobante_enviado === false) {
                          toast.warning(
                            'Reembolso procesado, pero no se pudo enviar el comprobante por correo. Podés usar "Reenviar comprobante".'
                          );
                        } else {
                          toast.success(
                            'Reembolso procesado y comprobante ANULADO - REEMBOLSADO enviado por correo.'
                          );
                        }
                      } else {
                        toast.error(construirMensajeError(res, data));
                      }
                    } catch {
                      toast.error('Error al procesar el reembolso');
                    } finally {
                      setReembolsandoOrdenId(null);
                    }
                  }}
                  className="px-4 py-2 text-sm font-semibold text-white bg-red-600 rounded-lg hover:bg-red-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  {reembolsandoOrdenId === ordenSeleccionada.id
                    ? 'Procesando reembolso...'
                    : 'Procesar Reembolso'}
                </button>
              )}
          </div>
        </div>
      </Modal>
    </div>
  );
}