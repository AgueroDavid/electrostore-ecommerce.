'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { toast } from 'sonner';
import { API_URL } from '@/lib/config';
import type { EspecificacionGrupo } from '@/types';

export type AdminUndoSection = 'categorias' | 'productos' | 'ordenes';

export type CategoriaUndoAction =
  | {
      tipo: 'crear';
      categoriaId: number;
      nombre: string;
    }
  | {
      tipo: 'renombrar';
      categoriaId: number;
      nombreAnterior: string;
      nombreNuevo: string;
    }
  | {
      tipo: 'eliminar';
      categoriaIdOriginal: number;
      nombre: string;
      orden: number;
      productoIds: number[];
    }
  | {
      tipo: 'reordenar';
      ordenAnterior: { id: number; orden: number }[];
    };

export type ProductoUndoAction =
  | {
      tipo: 'crear';
      productoId: number;
      nombre: string;
    }
  | {
      tipo: 'editar';
      productoId: number;
      nombreAnterior: string;
      precioAnterior: number;
      descripcionAnterior: string | null;
      categoriaIdAnterior: number | null;
      marcaAnterior: string | null;
      envioGratisAnterior: boolean;
      cuotasSinInteresAnterior: number;
      maxCuotasAnterior?: number | null;
      alicuotaIvaAnterior: number;
      especificacionesTecnicasAnterior: EspecificacionGrupo[];
      stockDelta: number;
    }
  | {
      tipo: 'baja_logica';
      productoId: number;
      nombre: string;
    };

export type OrdenUndoAction = {
  tipo: 'estado_envio';
  ordenId: number;
  estadoEnvioAnterior: string | null;
  estadoEnvioNuevo: string;
};

export type AdminUndoActionMap = {
  categorias: CategoriaUndoAction;
  productos: ProductoUndoAction;
  ordenes: OrdenUndoAction;
};

type AdminUndoStacks = {
  categorias: CategoriaUndoAction[];
  productos: ProductoUndoAction[];
  ordenes: OrdenUndoAction[];
};

export type AfterUndoPayload = {
  section: AdminUndoSection;
  renamedCategory?: { from: string; to: string };
  deletedCategoryName?: string;
};

interface AdminUndoContextValue {
  isUndoing: boolean;
  canUndo: (section: AdminUndoSection) => boolean;
  getStackCount: (section: AdminUndoSection) => number;
  getLastActionDescription: (section: AdminUndoSection) => string | null;
  registerUndoAction: <S extends AdminUndoSection>(
    section: S,
    entry: AdminUndoActionMap[S],
    toastMessage: string
  ) => void;
  undo: (section: AdminUndoSection) => Promise<void>;
}

const AdminUndoContext = createContext<AdminUndoContextValue | undefined>(undefined);

function esElementoEditable(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  return el.isContentEditable || Boolean(el.closest('[contenteditable="true"]'));
}

function extraerMensajeError(res: Response, errorData: { detail?: unknown } | null): string {
  const detalle = errorData?.detail;
  if (typeof detalle === 'string') return detalle;
  if (detalle) return JSON.stringify(detalle);
  return `Error ${res.status} ${res.statusText}`;
}

function describirAccion(
  section: AdminUndoSection,
  entry: CategoriaUndoAction | ProductoUndoAction | OrdenUndoAction
): string {
  if (section === 'categorias') {
    const e = entry as CategoriaUndoAction;
    if (e.tipo === 'crear') return `Deshacer alta de categoría "${e.nombre}"`;
    if (e.tipo === 'renombrar') return `Deshacer renombrado "${e.nombreNuevo}" → "${e.nombreAnterior}"`;
    if (e.tipo === 'eliminar') return `Deshacer eliminación de categoría "${e.nombre}"`;
    return 'Deshacer reordenamiento de categorías';
  }
  if (section === 'productos') {
    const e = entry as ProductoUndoAction;
    if (e.tipo === 'crear') return `Deshacer alta de producto "${e.nombre}" (baja lógica)`;
    if (e.tipo === 'baja_logica') return `Reactivar producto "${e.nombre}"`;
    return `Deshacer edición de producto "${e.nombreAnterior}"`;
  }
  const e = entry as OrdenUndoAction;
  return `Deshacer estado de envío de orden #${e.ordenId} → "${e.estadoEnvioAnterior ?? 'Sin estado'}"`;
}

interface AdminUndoProviderProps {
  children: ReactNode;
  onAfterUndo: (payload: AfterUndoPayload) => Promise<void>;
}

export function AdminUndoProvider({
  children,
  onAfterUndo,
}: AdminUndoProviderProps) {
  const [stacks, setStacks] = useState<AdminUndoStacks>({
    categorias: [],
    productos: [],
    ordenes: [],
  });
  const stacksRef = useRef<AdminUndoStacks>(stacks);
  useEffect(() => {
    stacksRef.current = stacks;
  }, [stacks]);

  const [isUndoing, setIsUndoing] = useState(false);
  const isUndoingRef = useRef(false);

  const onAfterUndoRef = useRef(onAfterUndo);
  useEffect(() => {
    onAfterUndoRef.current = onAfterUndo;
  }, [onAfterUndo]);

  const updateStacks = useCallback(
    (updater: (prev: AdminUndoStacks) => AdminUndoStacks) => {
      setStacks((prev) => {
        const next = updater(prev);
        stacksRef.current = next;
        return next;
      });
    },
    []
  );

  const undo = useCallback(
    async (section: AdminUndoSection) => {
      if (isUndoingRef.current) return;
      const currentList = stacksRef.current[section];
      if (currentList.length === 0) return;

      const entry = currentList[currentList.length - 1];
      isUndoingRef.current = true;
      setIsUndoing(true);

      const jsonHeaders: HeadersInit = {
        'Content-Type': 'application/json',
      };

      try {
        if (section === 'categorias') {
          const catEntry = entry as CategoriaUndoAction;

          if (catEntry.tipo === 'crear') {
            const res = await fetch(`${API_URL}/api/categorias/${catEntry.categoriaId}`, {
              method: 'DELETE',
              credentials: 'include',
            });
            if (!res.ok) {
              const err = await res.json().catch(() => null);
              toast.error(`No se pudo deshacer la creación: ${extraerMensajeError(res, err)}`);
              return;
            }
            updateStacks((prev) => ({
              ...prev,
              categorias: prev.categorias.slice(0, -1),
            }));
            toast.success(`Deshacer: categoría "${catEntry.nombre}" eliminada.`);
            await onAfterUndoRef.current({
              section: 'categorias',
              deletedCategoryName: catEntry.nombre,
            });
            return;
          }

          if (catEntry.tipo === 'renombrar') {
            const res = await fetch(`${API_URL}/api/categorias/${catEntry.categoriaId}`, {
              method: 'PUT',
              credentials: 'include',
              headers: jsonHeaders,
              body: JSON.stringify({ nombre: catEntry.nombreAnterior }),
            });
            if (!res.ok) {
              const err = await res.json().catch(() => null);
              toast.error(`No se pudo deshacer el renombrado: ${extraerMensajeError(res, err)}`);
              return;
            }
            updateStacks((prev) => ({
              ...prev,
              categorias: prev.categorias.slice(0, -1),
            }));
            toast.success(`Deshacer: categoría restaurada a "${catEntry.nombreAnterior}".`);
            await onAfterUndoRef.current({
              section: 'categorias',
              renamedCategory: { from: catEntry.nombreNuevo, to: catEntry.nombreAnterior },
            });
            return;
          }

          if (catEntry.tipo === 'reordenar') {
            const res = await fetch(`${API_URL}/api/categorias/reordenar`, {
              method: 'PUT',
              credentials: 'include',
              headers: jsonHeaders,
              body: JSON.stringify(catEntry.ordenAnterior),
            });
            if (!res.ok) {
              const err = await res.json().catch(() => null);
              toast.error(`No se pudo deshacer el reordenamiento: ${extraerMensajeError(res, err)}`);
              return;
            }
            updateStacks((prev) => ({
              ...prev,
              categorias: prev.categorias.slice(0, -1),
            }));
            toast.success('Deshacer: orden de categorías restaurado.');
            await onAfterUndoRef.current({ section: 'categorias' });
            return;
          }

          // catEntry.tipo === 'eliminar' -> CO-10 + remapeo de IDs (RN-17)
          const res = await fetch(`${API_URL}/api/categorias/restaurar`, {
            method: 'POST',
            credentials: 'include',
            headers: jsonHeaders,
            body: JSON.stringify({
              nombre: catEntry.nombre,
              orden: catEntry.orden,
              producto_ids: catEntry.productoIds,
            }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => null);
            toast.error(`No se pudo restaurar la categoría: ${extraerMensajeError(res, err)}`);
            return;
          }

          const data = await res.json().catch(() => null);
          const nuevoId: number | undefined = data?.categoria?.id;
          const viejoId = catEntry.categoriaIdOriginal;

          updateStacks((prev) => {
            const catRestantes = prev.categorias.slice(0, -1);
            if (typeof nuevoId !== 'number') {
              return { ...prev, categorias: catRestantes };
            }
            const categoriasRemapeadas = catRestantes.map((item): CategoriaUndoAction => {
              if (item.tipo === 'crear' && item.categoriaId === viejoId) {
                return { ...item, categoriaId: nuevoId };
              }
              if (item.tipo === 'renombrar' && item.categoriaId === viejoId) {
                return { ...item, categoriaId: nuevoId };
              }
              if (item.tipo === 'eliminar' && item.categoriaIdOriginal === viejoId) {
                return { ...item, categoriaIdOriginal: nuevoId };
              }
              if (item.tipo === 'reordenar') {
                return {
                  ...item,
                  ordenAnterior: item.ordenAnterior.map((o) =>
                    o.id === viejoId ? { ...o, id: nuevoId } : o
                  ),
                };
              }
              return item;
            });
            const productosRemapeados = prev.productos.map((item): ProductoUndoAction => {
              if (item.tipo === 'editar' && item.categoriaIdAnterior === viejoId) {
                return { ...item, categoriaIdAnterior: nuevoId };
              }
              return item;
            });
            return {
              ...prev,
              categorias: categoriasRemapeadas,
              productos: productosRemapeados,
            };
          });

          toast.success(data?.detail || `Categoría "${catEntry.nombre}" restaurada.`);
          await onAfterUndoRef.current({ section: 'categorias' });
          return;
        }

        if (section === 'productos') {
          const prodEntry = entry as ProductoUndoAction;

          if (prodEntry.tipo === 'crear') {
            const res = await fetch(`${API_URL}/api/productos/${prodEntry.productoId}`, {
              method: 'DELETE',
              credentials: 'include',
            });
            if (!res.ok) {
              const err = await res.json().catch(() => null);
              toast.error(`No se pudo deshacer el alta: ${extraerMensajeError(res, err)}`);
              return;
            }
            updateStacks((prev) => ({
              ...prev,
              productos: prev.productos.slice(0, -1),
            }));
            toast.success(`Deshacer: producto "${prodEntry.nombre}" dado de baja lógica.`);
            await onAfterUndoRef.current({ section: 'productos' });
            return;
          }

          if (prodEntry.tipo === 'baja_logica') {
            const res = await fetch(
              `${API_URL}/api/admin/productos/${prodEntry.productoId}/revertir`,
              {
                method: 'POST',
                credentials: 'include',
                headers: jsonHeaders,
                body: JSON.stringify({ activo: true }),
              }
            );
            if (!res.ok) {
              const err = await res.json().catch(() => null);
              toast.error(`No se pudo reactivar el producto: ${extraerMensajeError(res, err)}`);
              return;
            }
            const data = await res.json().catch(() => null);
            updateStacks((prev) => ({
              ...prev,
              productos: prev.productos.slice(0, -1),
            }));
            toast.success(data?.detail || `Producto "${prodEntry.nombre}" reactivado.`);
            await onAfterUndoRef.current({ section: 'productos' });
            return;
          }

          // prodEntry.tipo === 'editar' -> CO-11 con stock_delta = stockAnterior - stockNuevo
          const payload: Record<string, unknown> = {
            nombre: prodEntry.nombreAnterior,
            precio: prodEntry.precioAnterior,
            descripcion: prodEntry.descripcionAnterior,
            categoria_id: prodEntry.categoriaIdAnterior,
            marca: prodEntry.marcaAnterior,
            envio_gratis: prodEntry.envioGratisAnterior,
            cuotas_sin_interes: prodEntry.cuotasSinInteresAnterior,
            ...(prodEntry.maxCuotasAnterior !== undefined
              ? { max_cuotas: prodEntry.maxCuotasAnterior }
              : {}),
            alicuota_iva: prodEntry.alicuotaIvaAnterior,
            especificaciones_tecnicas: prodEntry.especificacionesTecnicasAnterior,
          };
          if (prodEntry.stockDelta !== 0) {
            payload.stock_delta = prodEntry.stockDelta;
          }

          const res = await fetch(
            `${API_URL}/api/admin/productos/${prodEntry.productoId}/revertir`,
            {
              method: 'POST',
              credentials: 'include',
              headers: jsonHeaders,
              body: JSON.stringify(payload),
            }
          );
          if (!res.ok) {
            const err = await res.json().catch(() => null);
            toast.error(`No se pudo deshacer la edición: ${extraerMensajeError(res, err)}`);
            return;
          }
          const data = await res.json().catch(() => null);
          updateStacks((prev) => ({
            ...prev,
            productos: prev.productos.slice(0, -1),
          }));
          toast.success(data?.detail || `Edición revertida en "${prodEntry.nombreAnterior}".`);
          await onAfterUndoRef.current({ section: 'productos' });
          return;
        }

        // section === 'ordenes' -> CO-12 (solo estado_envio, sin SMTP)
        const ordEntry = entry as OrdenUndoAction;
        const res = await fetch(
          `${API_URL}/api/admin/ordenes/${ordEntry.ordenId}/revertir-estado-envio`,
          {
            method: 'POST',
            credentials: 'include',
            headers: jsonHeaders,
            body: JSON.stringify({
              estado_envio_anterior: ordEntry.estadoEnvioAnterior,
              estado_envio_esperado: ordEntry.estadoEnvioNuevo,
            }),
          }
        );
        if (!res.ok) {
          const err = await res.json().catch(() => null);
          toast.error(
            `No se pudo deshacer el estado de envío: ${extraerMensajeError(res, err)}`
          );
          return;
        }
        const data = await res.json().catch(() => null);
        updateStacks((prev) => ({
          ...prev,
          ordenes: prev.ordenes.slice(0, -1),
        }));
        toast.success(
          data?.detail ||
            `Orden #${ordEntry.ordenId} revertida a "${ordEntry.estadoEnvioAnterior ?? 'Sin estado'}".`
        );
        await onAfterUndoRef.current({ section: 'ordenes' });
      } catch (error) {
        console.error('Error de red al deshacer acción:', error);
        toast.error('No se pudo conectar con el servidor al deshacer el cambio.');
      } finally {
        isUndoingRef.current = false;
        setIsUndoing(false);
      }
    },
    [updateStacks]
  );

  const undoRef = useRef(undo);
  useEffect(() => {
    undoRef.current = undo;
  }, [undo]);

  const registerUndoAction = useCallback(
    <S extends AdminUndoSection>(
      section: S,
      entry: AdminUndoActionMap[S],
      toastMessage: string
    ) => {
      updateStacks((prev) => ({
        ...prev,
        [section]: [...prev[section], entry] as AdminUndoStacks[S],
      }));
      toast.success(toastMessage, {
        action: {
          label: 'Deshacer (Ctrl+Z)',
          onClick: () => void undoRef.current(section),
        },
      });
    },
    [updateStacks]
  );

  const canUndo = useCallback(
    (section: AdminUndoSection) => stacks[section].length > 0,
    [stacks]
  );

  const getStackCount = useCallback(
    (section: AdminUndoSection) => stacks[section].length,
    [stacks]
  );

  const getLastActionDescription = useCallback(
    (section: AdminUndoSection): string | null => {
      const list = stacks[section];
      if (list.length === 0) return null;
      return describirAccion(section, list[list.length - 1]);
    },
    [stacks]
  );

  return (
    <AdminUndoContext.Provider
      value={{
        isUndoing,
        canUndo,
        getStackCount,
        getLastActionDescription,
        registerUndoAction,
        undo,
      }}
    >
      {children}
    </AdminUndoContext.Provider>
  );
}

export function useAdminUndo() {
  const ctx = useContext(AdminUndoContext);
  if (!ctx) throw new Error('useAdminUndo debe usarse dentro de AdminUndoProvider');
  return ctx;
}

export function useAdminUndoShortcut(
  activeSection: AdminUndoSection | null,
  disabled: boolean
) {
  const { undo, canUndo, isUndoing } = useAdminUndo();

  useEffect(() => {
    if (!activeSection || disabled) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey) return;
      if (e.key.toLowerCase() !== 'z') return;
      if (
        esElementoEditable(e.target) ||
        esElementoEditable(typeof document !== 'undefined' ? document.activeElement : null)
      ) {
        return;
      }
      if (isUndoing || !canUndo(activeSection)) return;

      e.preventDefault();
      void undo(activeSection);
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [activeSection, disabled, undo, canUndo, isUndoing]);
}
