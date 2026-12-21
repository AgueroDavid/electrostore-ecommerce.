'use client';

import { useState } from 'react';
import type { EspecificacionGrupo } from '@/types';

const PLANTILLAS_ESPECIFICACIONES: Record<string, EspecificacionGrupo[]> = {
  Componentes: [
    {
      grupo: 'Arquitectura',
      items: [
        { clave: 'Modelo', valor: '' },
        { clave: 'Socket / Interfaz', valor: '' },
        { clave: 'Frecuencia', valor: '' },
      ],
    },
    {
      grupo: 'Memoria y Rendimiento',
      items: [
        { clave: 'Capacidad', valor: '' },
        { clave: 'Tecnología', valor: '' },
      ],
    },
    {
      grupo: 'Energía y Formato',
      items: [
        { clave: 'Consumo / TDP', valor: '' },
        { clave: 'Dimensiones', valor: '' },
      ],
    },
  ],
  Periféricos: [
    {
      grupo: 'Diseño y Ergonomía',
      items: [
        { clave: 'Tipo', valor: '' },
        { clave: 'Iluminación', valor: '' },
        { clave: 'Peso', valor: '' },
      ],
    },
    {
      grupo: 'Conectividad',
      items: [
        { clave: 'Interfaz', valor: '' },
        { clave: 'Longitud de cable / Alcance', valor: '' },
      ],
    },
    {
      grupo: 'Compatibilidad',
      items: [
        { clave: 'Sistemas operativos', valor: '' },
        { clave: 'Software', valor: '' },
      ],
    },
  ],
  Audio: [
    {
      grupo: 'Sonido',
      items: [
        { clave: 'Drivers', valor: '' },
        { clave: 'Respuesta de frecuencia', valor: '' },
        { clave: 'Impedancia', valor: '' },
      ],
    },
    {
      grupo: 'Micrófono y Controles',
      items: [
        { clave: 'Micrófono', valor: '' },
        { clave: 'Cancelación de ruido', valor: '' },
      ],
    },
    {
      grupo: 'Conectividad y Batería',
      items: [
        { clave: 'Conexión', valor: '' },
        { clave: 'Autonomía', valor: '' },
      ],
    },
  ],
  Notebook: [
    {
      grupo: 'Procesador',
      items: [
        { clave: 'Modelo', valor: '' },
        { clave: 'Núcleos / Hilos', valor: '' },
      ],
    },
    {
      grupo: 'Memoria y Almacenamiento',
      items: [
        { clave: 'Memoria RAM', valor: '' },
        { clave: 'Almacenamiento SSD', valor: '' },
      ],
    },
    {
      grupo: 'Pantalla y Gráficos',
      items: [
        { clave: 'Pantalla', valor: '' },
        { clave: 'Gráficos', valor: '' },
      ],
    },
    {
      grupo: 'Conectividad',
      items: [
        { clave: 'Puertos', valor: '' },
        { clave: 'Wi-Fi / Bluetooth', valor: '' },
      ],
    },
  ],
};

function clonarGrupos(grupos: EspecificacionGrupo[]): EspecificacionGrupo[] {
  return grupos.map((g) => ({
    grupo: g.grupo,
    items: g.items.map((it) => ({ clave: it.clave, valor: it.valor })),
  }));
}

interface AdminTechSpecsEditorProps {
  value: EspecificacionGrupo[];
  onChange: (next: EspecificacionGrupo[]) => void;
}

export default function AdminTechSpecsEditor({
  value,
  onChange,
}: AdminTechSpecsEditorProps) {
  const [expandido, setExpandido] = useState<boolean>(value.length > 0);
  const [plantillaSeleccionada, setPlantillaSeleccionada] = useState<string>('');

  const hayDatosCargados = value.some(
    (g) =>
      g.grupo.trim().length > 0 ||
      g.items.some((it) => it.clave.trim().length > 0 || it.valor.trim().length > 0)
  );

  const handleAplicarPlantilla = (nombrePlantilla: string) => {
    setPlantillaSeleccionada(nombrePlantilla);
    if (!nombrePlantilla) return;
    const plantilla = PLANTILLAS_ESPECIFICACIONES[nombrePlantilla];
    if (!plantilla) return;

    if (hayDatosCargados) {
      const confirmar = window.confirm(
        `Ya hay características técnicas cargadas. ¿Querés reemplazarlas con la plantilla "${nombrePlantilla}"?`
      );
      if (!confirmar) {
        setPlantillaSeleccionada('');
        return;
      }
    }

    onChange(clonarGrupos(plantilla));
    setExpandido(true);
    setPlantillaSeleccionada('');
  };

  const handleAgregarGrupo = () => {
    onChange([...value, { grupo: '', items: [{ clave: '', valor: '' }] }]);
    setExpandido(true);
  };

  const handleEliminarGrupo = (grupoIdx: number) => {
    onChange(value.filter((_, idx) => idx !== grupoIdx));
  };

  const handleCambiarNombreGrupo = (grupoIdx: number, nombre: string) => {
    onChange(
      value.map((g, idx) => (idx === grupoIdx ? { ...g, grupo: nombre } : g))
    );
  };

  const handleAgregarItem = (grupoIdx: number) => {
    onChange(
      value.map((g, idx) =>
        idx === grupoIdx
          ? { ...g, items: [...g.items, { clave: '', valor: '' }] }
          : g
      )
    );
  };

  const handleEliminarItem = (grupoIdx: number, itemIdx: number) => {
    onChange(
      value.map((g, idx) =>
        idx === grupoIdx
          ? { ...g, items: g.items.filter((_, i) => i !== itemIdx) }
          : g
      )
    );
  };

  const handleCambiarItem = (
    grupoIdx: number,
    itemIdx: number,
    campo: 'clave' | 'valor',
    texto: string
  ) => {
    onChange(
      value.map((g, idx) =>
        idx === grupoIdx
          ? {
              ...g,
              items: g.items.map((it, i) =>
                i === itemIdx ? { ...it, [campo]: texto } : it
              ),
            }
          : g
      )
    );
  };

  const totalItems = value.reduce(
    (acc, g) => acc + g.items.filter((it) => it.clave.trim() && it.valor.trim()).length,
    0
  );

  return (
    <div className="border border-slate-200 rounded-xl bg-slate-50/70 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 bg-white border-b border-slate-200">
        <button
          type="button"
          onClick={() => setExpandido((prev) => !prev)}
          className="inline-flex items-center gap-2 text-left text-sm font-semibold text-slate-900 hover:text-blue-700 transition-colors"
        >
          <span className="text-xs text-slate-400">{expandido ? '▾' : '▸'}</span>
          <span>Características Técnicas</span>
          <span className="px-2 py-0.5 text-[11px] font-medium text-slate-600 bg-slate-100 rounded-full">
            {value.length} {value.length === 1 ? 'grupo' : 'grupos'}
            {totalItems > 0 ? ` · ${totalItems} ítems` : ''}
          </span>
        </button>

        <div className="flex items-center gap-2">
          <select
            value={plantillaSeleccionada}
            onChange={(e) => handleAplicarPlantilla(e.target.value)}
            aria-label="Cargar plantilla de características técnicas"
            className="h-8 px-2.5 text-xs border border-slate-300 rounded-lg bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            <option value="">Plantilla rápida...</option>
            {Object.keys(PLANTILLAS_ESPECIFICACIONES).map((nombre) => (
              <option key={nombre} value={nombre}>
                {nombre}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={handleAgregarGrupo}
            className="h-8 px-3 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors"
          >
            + Agregar grupo
          </button>
        </div>
      </div>

      {expandido && (
        <div className="p-3.5 space-y-3">
          {value.length === 0 ? (
            <p className="text-xs text-slate-500 text-center py-3">
              Sin características cargadas. Elegí una plantilla rápida o hacé clic en{' '}
              <strong>+ Agregar grupo</strong>. Si lo dejás vacío, la ficha mostrará la información
              general automáticamente.
            </p>
          ) : (
            value.map((grupo, gIdx) => (
              <div
                key={gIdx}
                className="bg-white border border-slate-200 rounded-lg p-3 space-y-2.5 shadow-2xs"
              >
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    maxLength={80}
                    value={grupo.grupo}
                    onChange={(e) => handleCambiarNombreGrupo(gIdx, e.target.value)}
                    placeholder="Nombre del grupo (ej: Procesador, Memoria, Conectividad)"
                    className="flex-1 h-8 px-2.5 border border-slate-300 rounded-lg text-xs font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="button"
                    onClick={() => handleEliminarGrupo(gIdx)}
                    title="Eliminar grupo"
                    className="h-8 px-2.5 text-xs font-medium text-red-600 bg-red-50 rounded-lg hover:bg-red-100 transition-colors shrink-0"
                  >
                    Eliminar grupo
                  </button>
                </div>

                <div className="space-y-1.5">
                  {grupo.items.map((item, iIdx) => (
                    <div
                      key={iIdx}
                      className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-1.5 items-center"
                    >
                      <input
                        type="text"
                        maxLength={100}
                        value={item.clave}
                        onChange={(e) =>
                          handleCambiarItem(gIdx, iIdx, 'clave', e.target.value)
                        }
                        placeholder="Clave (ej: Memoria RAM)"
                        className="h-8 px-2.5 border border-slate-200 rounded-lg text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                      <input
                        type="text"
                        maxLength={300}
                        value={item.valor}
                        onChange={(e) =>
                          handleCambiarItem(gIdx, iIdx, 'valor', e.target.value)
                        }
                        placeholder="Valor (ej: 16 GB DDR5)"
                        className="h-8 px-2.5 border border-slate-200 rounded-lg text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                      <button
                        type="button"
                        onClick={() => handleEliminarItem(gIdx, iIdx)}
                        aria-label="Eliminar característica"
                        title="Eliminar fila"
                        className="h-8 w-8 inline-flex items-center justify-center text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors justify-self-end"
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>

                <div>
                  <button
                    type="button"
                    onClick={() => handleAgregarItem(gIdx)}
                    className="text-xs font-semibold text-blue-600 hover:text-blue-700"
                  >
                    + Agregar característica
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
