'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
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
import { API_URL, resolveImageUrl } from '@/lib/config';
import type { Banner } from '@/types';

const ALLOWED_EXT_REGEX = /\.(jpe?g|png|webp)$/i;
const MAX_BANNER_BYTES = 5 * 1024 * 1024;

interface SortableBannerRowProps {
  banner: Banner;
  posicion: number;
  togglingId: number | null;
  onToggleActivo: (banner: Banner) => void;
  onEditar: (banner: Banner) => void;
  onSolicitarEliminar: (banner: Banner) => void;
}

function SortableBannerRow({
  banner,
  posicion,
  togglingId,
  onToggleActivo,
  onEditar,
  onSolicitarEliminar,
}: SortableBannerRowProps) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({
    id: banner.id,
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3 bg-white border border-slate-200 rounded-xl shadow-xs hover:border-blue-300 transition-colors"
    >
      <div className="flex items-center gap-3 flex-1 min-w-0">
        <button
          type="button"
          {...attributes}
          {...listeners}
          aria-label={`Reordenar banner ${banner.titulo}`}
          title="Arrastrar para reordenar"
          className="text-slate-400 hover:text-slate-600 cursor-grab active:cursor-grabbing px-1 text-base leading-none select-none shrink-0"
        >
          ≡
        </button>

        {/* Miniatura panorámica 4:1 */}
        <div className="w-32 sm:w-44 aspect-[4/1] rounded-lg overflow-hidden bg-slate-100 border border-slate-200 shrink-0">
          <img
            src={resolveImageUrl(banner.imagen_url)}
            alt={banner.titulo}
            referrerPolicy="no-referrer"
            className="w-full h-full object-cover"
          />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-sm text-slate-900 truncate">
              {banner.titulo}
            </span>
            <span
              className={`inline-flex items-center px-2 py-0.5 text-[11px] font-semibold rounded-full ${
                banner.activo
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-slate-100 text-slate-600 border border-slate-200'
              }`}
            >
              {banner.activo ? 'Activo' : 'Inactivo'}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-0.5 text-xs text-slate-500">
            <span className="font-medium text-slate-600">Orden #{posicion}</span>
            {banner.enlace_url ? (
              <span className="truncate max-w-xs text-blue-600" title={banner.enlace_url}>
                · {banner.enlace_url}
              </span>
            ) : (
              <span className="text-slate-400">· Sin enlace</span>
            )}
          </div>
        </div>
      </div>

      {/* Acciones */}
      <div className="flex items-center gap-2 shrink-0 justify-end">
        <label
          className="inline-flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer select-none mr-1"
          title={banner.activo ? 'Pausar banner' : 'Activar banner'}
        >
          <input
            type="checkbox"
            checked={banner.activo}
            disabled={togglingId === banner.id}
            onChange={() => onToggleActivo(banner)}
            className="sr-only peer"
          />
          <span className="relative w-9 h-5 bg-slate-200 rounded-full peer-checked:bg-emerald-500 peer-disabled:opacity-50 transition-colors after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:w-4 after:h-4 after:bg-white after:rounded-full after:shadow-xs after:transition-transform peer-checked:after:translate-x-4" />
          <span className="hidden sm:inline text-[11px] font-medium">
            {banner.activo ? 'Visible' : 'Pausado'}
          </span>
        </label>

        <button
          type="button"
          onClick={() => onEditar(banner)}
          className="px-2.5 py-1.5 text-xs font-medium text-blue-700 bg-blue-50 rounded-lg hover:bg-blue-100 transition-colors"
        >
          Editar
        </button>
        <button
          type="button"
          onClick={() => onSolicitarEliminar(banner)}
          className="px-2.5 py-1.5 text-xs font-medium text-red-700 bg-red-50 rounded-lg hover:bg-red-100 transition-colors"
        >
          Eliminar
        </button>
      </div>
    </div>
  );
}

export default function AdminBannersTab() {
  const [banners, setBanners] = useState<Banner[]>([]);
  const [cargando, setCargando] = useState(true);

  // Estado del formulario compacto (Crear / Editar)
  const [editandoBanner, setEditandoBanner] = useState<Banner | null>(null);
  const [titulo, setTitulo] = useState('');
  const [enlaceUrl, setEnlaceUrl] = useState('');
  const [imagenUrlInput, setImagenUrlInput] = useState('');
  const [activo, setActivo] = useState(true);
  const [archivoImagen, setArchivoImagen] = useState<File | null>(null);
  const [previewObjectUrl, setPreviewObjectUrl] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);

  // Estados auxiliares
  const [togglingId, setTogglingId] = useState<number | null>(null);
  const [bannerAEliminar, setBannerAEliminar] = useState<Banner | null>(null);
  const [eliminando, setEliminando] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const formContainerRef = useRef<HTMLDivElement | null>(null);

  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  const obtenerBannersAdmin = useCallback(async (): Promise<Banner[] | null> => {
    try {
      const res = await fetch(`${API_URL}/api/admin/banners`, {
        credentials: 'include',
        cache: 'no-store',
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        toast.error(err?.detail ?? 'No se pudieron cargar los banners.');
        return null;
      }
      const data = await res.json();
      return Array.isArray(data) ? data : null;
    } catch (error) {
      console.error('Error cargando banners:', error);
      toast.error('Error de conexión al cargar los banners.');
      return null;
    }
  }, []);

  const cargarBanners = useCallback(async () => {
    setCargando(true);
    try {
      const data = await obtenerBannersAdmin();
      if (data) setBanners(data);
    } finally {
      setCargando(false);
    }
  }, [obtenerBannersAdmin]);

  useEffect(() => {
    let cancelado = false;
    void obtenerBannersAdmin().then((data) => {
      if (cancelado) return;
      if (data) setBanners(data);
      setCargando(false);
    });
    return () => {
      cancelado = true;
    };
  }, [obtenerBannersAdmin]);

  useEffect(() => {
    return () => {
      if (previewObjectUrl) {
        URL.revokeObjectURL(previewObjectUrl);
      }
    };
  }, [previewObjectUrl]);

  const limpiarFormulario = () => {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
    }
    setEditandoBanner(null);
    setTitulo('');
    setEnlaceUrl('');
    setImagenUrlInput('');
    setActivo(true);
    setArchivoImagen(null);
    setPreviewObjectUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleSeleccionarArchivo = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (!ALLOWED_EXT_REGEX.test(file.name)) {
      toast.error('Formato no permitido. Usá imágenes JPG, JPEG, PNG o WebP.');
      e.target.value = '';
      return;
    }
    if (file.size > MAX_BANNER_BYTES) {
      toast.error('La imagen supera el máximo de 5 MB.');
      e.target.value = '';
      return;
    }

    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
    }
    setArchivoImagen(file);
    setPreviewObjectUrl(URL.createObjectURL(file));
  };

  const handleEditar = (banner: Banner) => {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
    }
    setEditandoBanner(banner);
    setTitulo(banner.titulo);
    setEnlaceUrl(banner.enlace_url ?? '');
    setImagenUrlInput(banner.imagen_url.startsWith('/static/') ? '' : banner.imagen_url);
    setActivo(banner.activo);
    setArchivoImagen(null);
    setPreviewObjectUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    formContainerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const tituloLimpio = titulo.trim();
    if (!tituloLimpio) {
      toast.error('Ingresá un título para el banner.');
      return;
    }

    if (!editandoBanner && !archivoImagen && !imagenUrlInput.trim()) {
      toast.error('Subí una imagen panorámica o ingresá una URL de imagen.');
      return;
    }

    setGuardando(true);
    try {
      const formData = new FormData();
      formData.append('titulo', tituloLimpio);
      formData.append('enlace_url', enlaceUrl.trim());
      formData.append('activo', String(activo));

      if (archivoImagen) {
        formData.append('imagen', archivoImagen);
      } else if (imagenUrlInput.trim()) {
        formData.append('imagen_url', imagenUrlInput.trim());
      }

      const url = editandoBanner
        ? `${API_URL}/api/admin/banners/${editandoBanner.id}`
        : `${API_URL}/api/admin/banners`;
      const method = editandoBanner ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method,
        credentials: 'include',
        body: formData,
      });

      const data = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(data?.detail ?? 'No se pudo guardar el banner.');
        return;
      }

      toast.success(
        editandoBanner
          ? `Banner "${data.titulo}" actualizado.`
          : `Banner "${data.titulo}" creado.`
      );
      limpiarFormulario();
      await cargarBanners();
    } catch (error) {
      console.error('Error guardando banner:', error);
      toast.error('Error de conexión al guardar el banner.');
    } finally {
      setGuardando(false);
    }
  };

  const handleToggleActivo = async (banner: Banner) => {
    const nuevoEstado = !banner.activo;
    setTogglingId(banner.id);
    setBanners((prev) =>
      prev.map((b) => (b.id === banner.id ? { ...b, activo: nuevoEstado } : b))
    );

    try {
      const formData = new FormData();
      formData.append('activo', String(nuevoEstado));

      const res = await fetch(`${API_URL}/api/admin/banners/${banner.id}`, {
        method: 'PUT',
        credentials: 'include',
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.detail ?? 'Error al actualizar el estado del banner.');
      }
      toast.success(
        nuevoEstado
          ? `Banner "${banner.titulo}" activado en la tienda.`
          : `Banner "${banner.titulo}" pausado.`
      );
    } catch (error) {
      setBanners((prev) =>
        prev.map((b) => (b.id === banner.id ? { ...b, activo: banner.activo } : b))
      );
      toast.error(error instanceof Error ? error.message : 'No se pudo cambiar el estado.');
    } finally {
      setTogglingId(null);
    }
  };

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;

    const oldIndex = banners.findIndex((b) => b.id === active.id);
    const newIndex = banners.findIndex((b) => b.id === over.id);
    if (oldIndex === -1 || newIndex === -1) return;

    const prevBanners = banners;
    const reordenados = arrayMove(banners, oldIndex, newIndex).map((b, idx) => ({
      ...b,
      orden: idx,
    }));
    setBanners(reordenados);

    try {
      const res = await fetch(`${API_URL}/api/admin/banners/reordenar`, {
        method: 'PUT',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(reordenados.map((b, idx) => ({ id: b.id, orden: idx }))),
      });
      if (!res.ok) {
        throw new Error('No se pudo guardar el nuevo orden.');
      }
      const actualizados = await res.json();
      if (Array.isArray(actualizados)) setBanners(actualizados);
      toast.success('Orden de banners actualizado.');
    } catch (error) {
      setBanners(prevBanners);
      toast.error(error instanceof Error ? error.message : 'Error al reordenar banners.');
    }
  };

  const handleConfirmarEliminar = async () => {
    if (!bannerAEliminar) return;
    setEliminando(true);
    try {
      const res = await fetch(`${API_URL}/api/admin/banners/${bannerAEliminar.id}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        toast.error(err?.detail ?? 'No se pudo eliminar el banner.');
        return;
      }
      if (editandoBanner?.id === bannerAEliminar.id) {
        limpiarFormulario();
      }
      toast.success(`Banner "${bannerAEliminar.titulo}" eliminado.`);
      setBannerAEliminar(null);
      await cargarBanners();
    } catch (error) {
      console.error('Error eliminando banner:', error);
      toast.error('Error de conexión al eliminar el banner.');
    } finally {
      setEliminando(false);
    }
  };

  const previewSrc =
    previewObjectUrl ??
    (imagenUrlInput.trim() ? resolveImageUrl(imagenUrlInput.trim()) : null) ??
    (editandoBanner ? resolveImageUrl(editandoBanner.imagen_url) : null);

  const activosCount = banners.filter((b) => b.activo).length;

  return (
    <div className="space-y-4">
      {/* Formulario compacto Crear / Editar */}
      <div
        ref={formContainerRef}
        className="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-3.5"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              {editandoBanner ? `Editar banner: ${editandoBanner.titulo}` : 'Nuevo Banner Promocional'}
            </h2>
            <p className="text-xs text-slate-500">
              Tamaño sugerido: <strong>1600×400 px</strong> (relación panorámica <strong>4:1</strong> · JPG, PNG o WebP hasta 5 MB).
            </p>
          </div>
          {editandoBanner && (
            <button
              type="button"
              onClick={limpiarFormulario}
              className="h-8 px-3 text-xs font-medium text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200 transition-colors self-start sm:self-auto"
            >
              Cancelar edición
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {/* Vista previa panorámica 4:1 */}
          <div className="w-full aspect-[4/1] rounded-xl overflow-hidden bg-slate-50 border border-dashed border-slate-300 flex items-center justify-center relative">
            {previewSrc ? (
              <img
                src={previewSrc}
                alt={titulo || 'Vista previa del banner'}
                referrerPolicy="no-referrer"
                className="w-full h-full object-cover"
              />
            ) : (
              <div className="text-center px-4">
                <p className="text-xs font-semibold text-slate-600">
                  Vista previa panorámica (4:1 · 1600×400 px)
                </p>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Seleccioná una imagen o pegá una URL para previsualizar el recorte en la tienda
                </p>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Imagen del banner {editandoBanner ? '(opcional para reemplazar)' : '*'}
              </label>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
                onChange={handleSeleccionarArchivo}
                className="block w-full h-9 text-xs text-slate-600 file:mr-3 file:h-9 file:px-3 file:rounded-l-lg file:border-0 file:text-xs file:font-semibold file:bg-slate-900 file:text-white hover:file:bg-slate-800 border border-slate-300 rounded-lg bg-white cursor-pointer"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                O URL de imagen externa (opcional)
              </label>
              <input
                type="text"
                value={imagenUrlInput}
                onChange={(e) => {
                  setImagenUrlInput(e.target.value);
                  if (e.target.value.trim()) {
                    setArchivoImagen(null);
                    if (previewObjectUrl) {
                      URL.revokeObjectURL(previewObjectUrl);
                      setPreviewObjectUrl(null);
                    }
                    if (fileInputRef.current) fileInputRef.current.value = '';
                  }
                }}
                placeholder="https://... (alternativa a subir archivo)"
                className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Título *
              </label>
              <input
                type="text"
                required
                maxLength={120}
                value={titulo}
                onChange={(e) => setTitulo(e.target.value)}
                placeholder="Ej: Promo 12 Cuotas Sin Interés en Tecnología"
                className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Enlace destino (opcional)
              </label>
              <input
                type="text"
                maxLength={500}
                value={enlaceUrl}
                onChange={(e) => setEnlaceUrl(e.target.value)}
                placeholder="Ej: /?solo_cuotas=true o /?categoria=Componentes"
                className="w-full h-9 px-3 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <label className="inline-flex items-center gap-2.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={activo}
                onChange={(e) => setActivo(e.target.checked)}
                className="sr-only peer"
              />
              <span className="relative w-10 h-5 bg-slate-200 rounded-full peer-checked:bg-blue-600 transition-colors after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:w-4 after:h-4 after:bg-white after:rounded-full after:shadow-xs after:transition-transform peer-checked:after:translate-x-5" />
              <span className="text-xs font-semibold text-slate-700">
                Banner activo (visible en la tienda)
              </span>
            </label>

            <button
              type="submit"
              disabled={guardando}
              className="h-9 px-4 bg-blue-600 text-white text-sm font-semibold rounded-lg hover:bg-blue-700 disabled:opacity-50 transition-colors"
            >
              {guardando
                ? 'Guardando...'
                : editandoBanner
                  ? 'Guardar cambios'
                  : 'Crear banner'}
            </button>
          </div>
        </form>
      </div>

      {/* Listado de banners con reordenamiento */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Banners cargados</h2>
            <p className="text-xs text-slate-500">
              Arrastrá desde ≡ para definir el orden del carrusel. {activosCount} activo
              {activosCount === 1 ? '' : 's'} de {banners.length}.
            </p>
          </div>
        </div>

        {cargando ? (
          <div className="py-8 text-center text-sm text-slate-500">Cargando banners...</div>
        ) : banners.length === 0 ? (
          <div className="py-8 text-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70">
            <p className="text-sm font-medium text-slate-600">
              Todavía no hay banners promocionales.
            </p>
            <p className="text-xs text-slate-400 mt-1">
              Mientras no haya banners activos, el catálogo se muestra directamente sin espacio vacío.
            </p>
          </div>
        ) : (
          <DndContext
            sensors={sensors}
            collisionDetection={closestCenter}
            onDragEnd={handleDragEnd}
          >
            <SortableContext
              items={banners.map((b) => b.id)}
              strategy={verticalListSortingStrategy}
            >
              <div className="space-y-2.5">
                {banners.map((banner, idx) => (
                  <SortableBannerRow
                    key={banner.id}
                    banner={banner}
                    posicion={idx + 1}
                    togglingId={togglingId}
                    onToggleActivo={handleToggleActivo}
                    onEditar={handleEditar}
                    onSolicitarEliminar={setBannerAEliminar}
                  />
                ))}
              </div>
            </SortableContext>
          </DndContext>
        )}
      </div>

      {/* Modal de confirmación de eliminación */}
      <Modal
        isOpen={Boolean(bannerAEliminar)}
        onClose={() => !eliminando && setBannerAEliminar(null)}
        title="Eliminar banner"
        maxWidth="w-11/12 max-w-md"
      >
        <div className="p-5 space-y-4">
          <p className="text-sm text-slate-600">
            ¿Seguro que querés eliminar el banner{' '}
            <strong className="text-slate-900">&quot;{bannerAEliminar?.titulo}&quot;</strong>? Esta
            acción elimina el registro y su archivo de imagen local si corresponde.
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={eliminando}
              onClick={() => setBannerAEliminar(null)}
              className="h-9 px-3.5 text-xs font-semibold text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200 disabled:opacity-50"
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={eliminando}
              onClick={() => void handleConfirmarEliminar()}
              className="h-9 px-3.5 text-xs font-semibold text-white bg-red-600 rounded-lg hover:bg-red-700 disabled:opacity-50"
            >
              {eliminando ? 'Eliminando...' : 'Sí, eliminar'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
