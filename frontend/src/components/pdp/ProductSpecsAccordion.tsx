'use client';

import { useMemo, useState } from 'react';
import ProductTechSpecs from '@/components/pdp/ProductTechSpecs';
import { formatearAlicuotaIva, normalizarMarcaVisible } from '@/lib/format';
import type { EspecificacionItem, Producto } from '@/types';

interface ProductSpecsAccordionProps {
  producto: Producto;
}

function normalizarClave(texto: string): string {
  return texto
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim();
}

function SpecCardIcon({ clave }: { clave: string }) {
  const k = normalizarClave(clave);

  // Bluetooth
  if (k.includes('bluetooth')) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M7 7l10 10-5 5V2l5 5L7 17" />
      </svg>
    );
  }

  // Pantalla / Resolución / Tamaño
  if (
    k.includes('pantalla') ||
    k.includes('tamano') ||
    k.includes('resolucion') ||
    k.includes('panel') ||
    k.includes('pulgada') ||
    k.includes('refresco') ||
    k.includes('hz')
  ) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <rect x="3" y="4" width="18" height="12" rx="2" strokeWidth={1.8} />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M8 20h8M12 16v4" />
      </svg>
    );
  }

  // Chip / CPU / Núcleos / Socket / Frecuencia
  if (
    k.includes('nucleo') ||
    k.includes('hilo') ||
    k.includes('procesador') ||
    k.includes('cpu') ||
    k.includes('socket') ||
    k.includes('frecuencia') ||
    k.includes('arquitectura') ||
    k.includes('chip') ||
    k.includes('cache')
  ) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <rect x="7" y="7" width="10" height="10" rx="1.5" strokeWidth={1.8} />
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={1.8}
          d="M9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4"
        />
      </svg>
    );
  }

  // Disco / Memoria / RAM / SSD / Capacidad
  if (
    k.includes('capacidad') ||
    k.includes('memoria') ||
    k.includes('ram') ||
    k.includes('ssd') ||
    k.includes('hdd') ||
    k.includes('almacenamiento') ||
    k.includes('disco') ||
    k.includes('vram')
  ) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <ellipse cx="12" cy="6" rx="7" ry="3" strokeWidth={1.8} />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M5 6v6c0 1.66 3.13 3 7 3s7-1.34 7-3V6" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M5 12v6c0 1.66 3.13 3 7 3s7-1.34 7-3v-6" />
      </svg>
    );
  }

  // Energía / Potencia / TDP / Batería / Autonomía
  if (
    k.includes('potencia') ||
    k.includes('tdp') ||
    k.includes('bateria') ||
    k.includes('autonomia') ||
    k.includes('consumo') ||
    k.includes('watt') ||
    k.includes('energia') ||
    k.includes('fuente')
  ) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M13 2L4 14h7l-1 8 9-12h-7l1-8z" />
      </svg>
    );
  }

  // Conectividad / HDMI / USB / Interfaz / Wi-Fi
  if (
    k.includes('hdmi') ||
    k.includes('usb') ||
    k.includes('conexion') ||
    k.includes('conectividad') ||
    k.includes('interfaz') ||
    k.includes('wifi') ||
    k.includes('wi-fi') ||
    k.includes('puerto') ||
    k.includes('ethernet') ||
    k.includes('cable')
  ) {
    return (
      <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M12 22v-5M9 7V2M15 7V2M6 7h12v4a6 6 0 01-12 0V7z" />
      </svg>
    );
  }

  // Por defecto: ícono circular de información "i"
  return (
    <svg className="w-5 h-5 text-slate-500 mb-2 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9" strokeWidth={1.8} />
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M12 11v5M12 8h.01" />
    </svg>
  );
}

function ChevronIcon({ abierto }: { abierto: boolean }) {
  return (
    <svg
      className={`w-5 h-5 text-slate-500 shrink-0 transition-transform duration-200 ${
        abierto ? 'rotate-180' : 'rotate-0'
      }`}
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
    </svg>
  );
}

function renderizarDescripcion(descripcion: string | null) {
  const texto = (descripcion ?? '').trim();
  if (!texto) {
    return (
      <p className="text-sm text-slate-500 italic">
        Este producto aún no cuenta con una descripción detallada.
      </p>
    );
  }

  const lineas = texto
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

  const bloques: Array<{ tipo: 'lista'; items: string[] } | { tipo: 'parrafo'; texto: string }> = [];

  for (const linea of lineas) {
    const esVinieta = /^[-*•]\s+/.test(linea);
    if (esVinieta) {
      const limpia = linea.replace(/^[-*•]\s+/, '').trim();
      const ultimo = bloques[bloques.length - 1];
      if (ultimo && ultimo.tipo === 'lista') {
        ultimo.items.push(limpia);
      } else {
        bloques.push({ tipo: 'lista', items: [limpia] });
      }
    } else {
      bloques.push({ tipo: 'parrafo', texto: linea });
    }
  }

  return (
    <div className="space-y-2.5 text-sm text-slate-600 leading-relaxed whitespace-pre-line">
      {bloques.map((bloque, idx) =>
        bloque.tipo === 'lista' ? (
          <ul key={idx} className="list-disc pl-5 space-y-1.5 text-slate-600">
            {bloque.items.map((item, itemIdx) => (
              <li key={itemIdx}>{item}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>{bloque.texto}</p>
        )
      )}
    </div>
  );
}

export default function ProductSpecsAccordion({ producto }: ProductSpecsAccordionProps) {
  const gruposValidos = useMemo(
    () =>
      (producto.especificaciones_tecnicas ?? []).filter(
        (g) => g.grupo.trim().length > 0 && Array.isArray(g.items) && g.items.length > 0
      ),
    [producto.especificaciones_tecnicas]
  );

  const tieneSpecs = gruposValidos.length > 0;

  // Extraer hasta 6 tarjetas destacadas priorizando specs técnicos concretos sobre Marca/Modelo si hay más de 6
  const tarjetasDestacadas = useMemo<EspecificacionItem[]>(() => {
    if (!tieneSpecs) return [];
    const vistos = new Set<string>();
    const todos: EspecificacionItem[] = [];
    for (const grupo of gruposValidos) {
      for (const item of grupo.items) {
        const claveNorm = normalizarClave(item.clave);
        if (!claveNorm || vistos.has(claveNorm)) continue;
        vistos.add(claveNorm);
        todos.push(item);
      }
    }
    if (todos.length <= 6) return todos;

    const esGenerica = (clave: string) => {
      const k = normalizarClave(clave);
      return k === 'marca' || k === 'modelo' || k === 'linea' || k === 'fabricante';
    };
    const prioritarias = todos.filter((it) => !esGenerica(it.clave));
    const secundarias = todos.filter((it) => esGenerica(it.clave));
    return [...prioritarias, ...secundarias].slice(0, 6);
  }, [gruposValidos, tieneSpecs]);

  const [specsAbierto, setSpecsAbierto] = useState<boolean>(tieneSpecs);
  const [generalesAbierto, setGeneralesAbierto] = useState<boolean>(false);
  const [descripcionAbierta, setDescripcionAbierta] = useState<boolean>(!tieneSpecs);

  const textoDescripcion = (producto.descripcion ?? '').trim();
  const mostrarResumenSimple = textoDescripcion.length < 180;
  const marcaVisible = normalizarMarcaVisible(producto.marca);
  const categoriaNombre = producto.categoria || 'General';

  return (
    <section
      aria-label="Especificaciones y descripción del producto"
      className="divide-y divide-slate-200 border-t border-b border-slate-200"
    >
      {/* 1. Especificaciones técnicas (tarjetas destacadas — abierto por defecto si hay specs) */}
      {tieneSpecs && (
        <div>
          <button
            type="button"
            id="accordion-specs-btn"
            aria-expanded={specsAbierto}
            aria-controls="accordion-specs-panel"
            onClick={() => setSpecsAbierto((prev) => !prev)}
            className="flex w-full items-center justify-between py-4 text-left text-base font-bold text-slate-900 hover:text-blue-700 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 rounded-lg"
          >
            <span>Especificaciones técnicas</span>
            <ChevronIcon abierto={specsAbierto} />
          </button>

          {specsAbierto && (
            <div
              id="accordion-specs-panel"
              role="region"
              aria-labelledby="accordion-specs-btn"
              className="grid grid-cols-2 sm:grid-cols-3 gap-3 pb-5"
            >
              {tarjetasDestacadas.map((item, idx) => (
                <div
                  key={`${item.clave}-${idx}`}
                  className="flex flex-col items-center justify-center rounded-xl border border-slate-200 bg-white px-3 py-4 text-center shadow-2xs"
                >
                  <SpecCardIcon clave={item.clave} />
                  <span className="text-xs text-slate-500 leading-snug">{item.clave}</span>
                  <span className="mt-1 text-sm font-bold text-blue-600 leading-snug">
                    {item.valor}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 2. Características generales (tabla agrupada completa — cerrado por defecto si hay specs) */}
      {tieneSpecs && (
        <div>
          <button
            type="button"
            id="accordion-generales-btn"
            aria-expanded={generalesAbierto}
            aria-controls="accordion-generales-panel"
            onClick={() => setGeneralesAbierto((prev) => !prev)}
            className="flex w-full items-center justify-between py-4 text-left text-base font-bold text-slate-900 hover:text-blue-700 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 rounded-lg"
          >
            <span>Características generales</span>
            <ChevronIcon abierto={generalesAbierto} />
          </button>

          {generalesAbierto && (
            <div
              id="accordion-generales-panel"
              role="region"
              aria-labelledby="accordion-generales-btn"
              className="pb-5"
            >
              <div className="bg-white rounded-xl border border-slate-200 p-4">
                <ProductTechSpecs producto={producto} ocultarTitulo />
              </div>
            </div>
          )}
        </div>
      )}

      {/* 3. Descripción (cerrado si hay specs, abierto si el producto NO tiene specs) */}
      <div>
        <button
          type="button"
          id="accordion-descripcion-btn"
          aria-expanded={descripcionAbierta}
          aria-controls="accordion-descripcion-panel"
          onClick={() => setDescripcionAbierta((prev) => !prev)}
          className="flex w-full items-center justify-between py-4 text-left text-base font-bold text-slate-900 hover:text-blue-700 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/40 rounded-lg"
        >
          <span>Descripción</span>
          <ChevronIcon abierto={descripcionAbierta} />
        </button>

        {descripcionAbierta && (
          <div
            id="accordion-descripcion-panel"
            role="region"
            aria-labelledby="accordion-descripcion-btn"
            className="pb-5 space-y-4"
          >
            {renderizarDescripcion(producto.descripcion)}

            {mostrarResumenSimple && (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 pt-1">
                <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5">
                  <span className="block text-[11px] text-slate-400">Marca</span>
                  <span className="text-xs font-semibold text-slate-800">{marcaVisible}</span>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5">
                  <span className="block text-[11px] text-slate-400">Categoría</span>
                  <span className="text-xs font-semibold text-slate-800">{categoriaNombre}</span>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 col-span-2 sm:col-span-1">
                  <span className="block text-[11px] text-slate-400">Garantía e IVA</span>
                  <span className="text-xs font-semibold text-slate-800">
                    Compra protegida · IVA {formatearAlicuotaIva(producto.alicuota_iva)}
                  </span>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
