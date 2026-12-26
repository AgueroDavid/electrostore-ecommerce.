'use client';

import { useState } from 'react';
import { CUOTAS_SIN_INTERES_OPCIONES } from '@/lib/format';

export const CATALOG_SORT_OPTIONS = [
  { value: '', label: 'Más relevantes' },
  { value: 'price_asc', label: 'Menor precio' },
  { value: 'price_desc', label: 'Mayor precio' },
  { value: 'newest', label: 'Más recientes' },
] as const;

export type CatalogSortValue = (typeof CATALOG_SORT_OPTIONS)[number]['value'];

export interface BrandFacetItem {
  nombre: string;
  count: number;
}

interface CatalogFiltersSidebarProps {
  totalResultados: number;
  sortActivo: CatalogSortValue;
  onSortChange: (value: CatalogSortValue) => void;
  mostrarFiltrosCuotas?: boolean;
  cuotasOpciones?: readonly number[];
  soloCuotas: boolean;
  onToggleSoloCuotas: () => void;
  envioGratis: boolean;
  onToggleEnvioGratis: () => void;
  retiroInmediato: boolean;
  onToggleRetiroInmediato: () => void;
  cuotasSeleccionadas: number[];
  cuotasCounts: Record<number, number>;
  onToggleCuota: (cuota: number) => void;
  precioMin: string;
  precioMax: string;
  onAplicarPrecio: (min: string, max: string) => void;
  marcasDisponibles: BrandFacetItem[];
  marcasSeleccionadas: string[];
  onToggleMarca: (marca: string) => void;
}

function ToggleRow({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: () => void;
}) {
  return (
    <label className="flex items-center justify-between gap-2 cursor-pointer select-none">
      <span className="text-xs font-medium text-slate-700">{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={onChange}
        className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 ${
          checked ? 'bg-blue-600' : 'bg-slate-200'
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow-xs transition-transform ${
            checked ? 'translate-x-4.5' : 'translate-x-1'
          }`}
        />
      </button>
    </label>
  );
}

export default function CatalogFiltersSidebar({
  totalResultados,
  sortActivo,
  onSortChange,
  mostrarFiltrosCuotas = false,
  cuotasOpciones = CUOTAS_SIN_INTERES_OPCIONES,
  soloCuotas,
  onToggleSoloCuotas,
  envioGratis,
  onToggleEnvioGratis,
  retiroInmediato,
  onToggleRetiroInmediato,
  cuotasSeleccionadas,
  cuotasCounts,
  onToggleCuota,
  precioMin,
  precioMax,
  onAplicarPrecio,
  marcasDisponibles,
  marcasSeleccionadas,
  onToggleMarca,
}: CatalogFiltersSidebarProps) {
  const [minDraft, setMinDraft] = useState(precioMin);
  const [maxDraft, setMaxDraft] = useState(precioMax);
  const [prevPropMin, setPrevPropMin] = useState(precioMin);
  const [prevPropMax, setPrevPropMax] = useState(precioMax);
  const [mostrarTodasMarcas, setMostrarTodasMarcas] = useState(false);

  // Sincronizar inputs locales si la URL cambia externamente (ej. "Limpiar filtros" o chip)
  if (precioMin !== prevPropMin) {
    setPrevPropMin(precioMin);
    setMinDraft(precioMin);
  }
  if (precioMax !== prevPropMax) {
    setPrevPropMax(precioMax);
    setMaxDraft(precioMax);
  }

  const normalizarNumeroNoNegativo = (valor: string): string => {
    const limpio = valor.replace(/[^\d.]/g, '').trim();
    if (!limpio) return '';
    const num = Number(limpio);
    if (!Number.isFinite(num) || num < 0) return '';
    return String(num);
  };

  const handleSubmitPrecio = (e: React.FormEvent) => {
    e.preventDefault();
    onAplicarPrecio(
      normalizarNumeroNoNegativo(minDraft),
      normalizarNumeroNoNegativo(maxDraft)
    );
  };

  const marcasVisibles = mostrarTodasMarcas
    ? marcasDisponibles
    : marcasDisponibles.slice(0, 6);

  return (
    <div className="space-y-4">
      {/* 1. Contador en vivo + ORDENAR POR */}
      <div className="space-y-2.5">
        <p className="text-xs font-semibold text-slate-500">
          <strong className="text-slate-900">{totalResultados}</strong>{' '}
          {totalResultados === 1 ? 'resultado' : 'resultados'}
        </p>

        <div className="space-y-1">
          <label
            htmlFor="sidebar-ordenar"
            className="block text-[11px] font-bold uppercase tracking-wider text-slate-500"
          >
            Ordenar por
          </label>
          <select
            id="sidebar-ordenar"
            value={sortActivo}
            onChange={(e) => onSortChange(e.target.value as CatalogSortValue)}
            className="w-full h-9 border border-slate-200 rounded-lg px-2.5 text-xs font-medium text-slate-700 bg-white shadow-xs focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
          >
            {CATALOG_SORT_OPTIONS.map((op) => (
              <option key={op.value} value={op.value}>
                {op.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* 2. Tarjeta blanca de toggles */}
      <div className="bg-white rounded-xl border border-slate-200 p-3.5 space-y-2.5 shadow-xs">
        {mostrarFiltrosCuotas && (
          <ToggleRow
            label="Cuotas sin interés"
            checked={soloCuotas}
            onChange={onToggleSoloCuotas}
          />
        )}
        <ToggleRow
          label="Envío gratis"
          checked={envioGratis}
          onChange={onToggleEnvioGratis}
        />
        <ToggleRow
          label="Retiro inmediato"
          checked={retiroInmediato}
          onChange={onToggleRetiroInmediato}
        />
      </div>

      {/* 3. FORMAS DE PAGO (solo visible si Mercado Pago tiene cuotas sin interés globales) */}
      {mostrarFiltrosCuotas && (
        <div className="bg-white rounded-xl border border-slate-200 p-3.5 space-y-2.5 shadow-xs">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Formas de pago
          </h3>
          <div className="space-y-2">
            {cuotasOpciones.map((cuota) => {
              const count = cuotasCounts[cuota] ?? 0;
              const checked = cuotasSeleccionadas.includes(cuota);
              return (
                <label
                  key={cuota}
                  className="flex items-center justify-between gap-2 text-xs text-slate-700 cursor-pointer select-none hover:text-blue-700"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggleCuota(cuota)}
                      className="w-3.5 h-3.5 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />
                    <span className="truncate">{cuota} cuotas sin interés</span>
                  </span>
                  <span className="text-[11px] text-slate-400 tabular-nums shrink-0">
                    ({count})
                  </span>
                </label>
              );
            })}
          </div>
        </div>
      )}

      {/* 4. PRECIO */}
      <div className="bg-white rounded-xl border border-slate-200 p-3.5 space-y-2.5 shadow-xs">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
          Precio
        </h3>
        <form onSubmit={handleSubmitPrecio} className="flex items-center gap-1.5">
          <input
            type="number"
            min={0}
            inputMode="numeric"
            placeholder="Min"
            aria-label="Precio mínimo"
            value={minDraft}
            onChange={(e) => {
              const v = e.target.value;
              if (v.startsWith('-')) return;
              setMinDraft(v);
            }}
            className="w-full min-w-0 h-8 px-2 text-xs bg-white border border-slate-300 rounded-lg text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <span className="text-slate-400 text-xs shrink-0">-</span>
          <input
            type="number"
            min={0}
            inputMode="numeric"
            placeholder="Max"
            aria-label="Precio máximo"
            value={maxDraft}
            onChange={(e) => {
              const v = e.target.value;
              if (v.startsWith('-')) return;
              setMaxDraft(v);
            }}
            className="w-full min-w-0 h-8 px-2 text-xs bg-white border border-slate-300 rounded-lg text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            type="submit"
            aria-label="Aplicar rango de precio"
            className="w-8 h-8 shrink-0 rounded-lg bg-slate-900 hover:bg-blue-600 text-white text-xs font-bold flex items-center justify-center transition-colors"
          >
            &gt;
          </button>
        </form>
      </div>

      {/* 5. MARCA */}
      {marcasDisponibles.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200 p-3.5 space-y-2.5 shadow-xs">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Marca
          </h3>
          <div className="space-y-2">
            {marcasVisibles.map((item) => {
              const checked = marcasSeleccionadas.includes(item.nombre);
              return (
                <label
                  key={item.nombre}
                  className="flex items-center justify-between gap-2 text-xs text-slate-700 cursor-pointer select-none hover:text-blue-700"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggleMarca(item.nombre)}
                      className="w-3.5 h-3.5 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    />
                    <span className="truncate">{item.nombre}</span>
                  </span>
                  <span className="text-[11px] text-slate-400 tabular-nums shrink-0">
                    ({item.count})
                  </span>
                </label>
              );
            })}
          </div>
          {marcasDisponibles.length > 6 && (
            <button
              type="button"
              onClick={() => setMostrarTodasMarcas((prev) => !prev)}
              className="text-xs font-semibold text-blue-600 hover:text-blue-700 transition-colors pt-0.5"
            >
              {mostrarTodasMarcas
                ? 'Ver menos'
                : `Ver más (${marcasDisponibles.length - 6})`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
