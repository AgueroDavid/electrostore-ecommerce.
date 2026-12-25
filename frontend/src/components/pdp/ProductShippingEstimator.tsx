'use client';

import { useState } from 'react';
import { API_URL } from '@/lib/config';
import { formatoARS } from '@/lib/format';

interface ProductShippingEstimatorProps {
  valorDeclarado: number;
  envioGratis?: boolean;
}

interface CotizacionResultado {
  proveedor: string;
  tarifaConIva: number;
  diasEntrega?: number;
  cp: string;
}

export default function ProductShippingEstimator({
  valorDeclarado,
  envioGratis = false,
}: ProductShippingEstimatorProps) {
  const [cp, setCp] = useState('');
  const [calculando, setCalculando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cotizacion, setCotizacion] = useState<CotizacionResultado | null>(null);

  const handleCalcular = async (e: React.FormEvent) => {
    e.preventDefault();
    const cpLimpio = cp.replace(/\D/g, '').trim();
    if (cpLimpio.length !== 4) {
      setError('Ingresá un código postal válido de 4 dígitos.');
      setCotizacion(null);
      return;
    }

    setCalculando(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        cp_destino: cpLimpio,
        peso: '1000',
        valor: String(Math.max(0, Math.round(valorDeclarado))),
      });
      const res = await fetch(`${API_URL}/api/envios/cotizar?${params.toString()}`, {
        cache: 'no-store',
      });
      if (!res.ok) {
        throw new Error('No se pudo cotizar el envío para ese código postal.');
      }
      const data = await res.json();
      const tarifa = Number(data?.cotizacion?.tarifaConIva);
      if (Number.isNaN(tarifa)) {
        throw new Error('La respuesta de cotización no es válida.');
      }
      setCotizacion({
        proveedor: data?.proveedor || 'Andreani',
        tarifaConIva: tarifa,
        diasEntrega:
          typeof data?.cotizacion?.diasEntrega === 'number'
            ? data.cotizacion.diasEntrega
            : undefined,
        cp: cpLimpio,
      });
    } catch (err) {
      setCotizacion(null);
      setError(
        err instanceof Error ? err.message : 'No pudimos calcular el envío en este momento.'
      );
    } finally {
      setCalculando(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
          <svg
            className="w-4 h-4 text-blue-600 shrink-0"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M9 17a2 2 0 11-4 0 2 2 0 014 0zM19 17a2 2 0 11-4 0 2 2 0 014 0z"
            />
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M13 16V6a1 1 0 00-1-1H4a1 1 0 00-1 1v10a1 1 0 001 1h1m8-1a1 1 0 01-1 1H9m4-1V8a1 1 0 011-1h2.586a1 1 0 01.707.293l3.414 3.414a1 1 0 01.293.707V16a1 1 0 01-1 1h-1m-6-1a1 1 0 001 1h1"
            />
          </svg>
          <span>{envioGratis ? 'Envío gratis a todo el país' : 'Calculá tu envío'}</span>
        </div>
        {envioGratis ? (
          <span className="text-xs font-bold text-emerald-700 bg-emerald-100 border border-emerald-200 px-2.5 py-0.5 rounded-full">
            Envío gratis
          </span>
        ) : (
          <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
            Retiro en local: Gratis
          </span>
        )}
      </div>

      {envioGratis && (
        <p className="text-xs text-emerald-700 font-medium">
          Este producto cuenta con beneficio de <strong>envío gratis</strong> por Andreani o retiro gratis en local. Podés consultar el plazo estimado con tu código postal:
        </p>
      )}

      <form onSubmit={handleCalcular} className="flex gap-2">
        <label htmlFor="pdp-cp-input" className="sr-only">
          Código postal
        </label>
        <input
          id="pdp-cp-input"
          type="text"
          inputMode="numeric"
          maxLength={4}
          value={cp}
          onChange={(e) => {
            setCp(e.target.value.replace(/\D/g, '').slice(0, 4));
            if (error) setError(null);
          }}
          placeholder="Código Postal (ej. 1425)"
          className="flex-1 min-w-0 px-3 py-2 text-sm bg-white border border-slate-300 rounded-lg text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
        <button
          type="submit"
          disabled={calculando}
          className="px-4 py-2 text-sm font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 disabled:opacity-60 transition-colors shrink-0"
        >
          {calculando ? 'Calculando...' : 'Calcular'}
        </button>
      </form>

      {error && <p className="text-xs text-red-600 font-medium">{error}</p>}

      {cotizacion && (
        <div className="rounded-lg bg-white border border-slate-200 p-3 space-y-1.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-slate-800">
              Envío a domicilio ({cotizacion.proveedor} · CP {cotizacion.cp})
            </span>
            {envioGratis ? (
              <span className="font-bold text-emerald-700 text-sm">Gratis</span>
            ) : (
              <span className="font-bold text-slate-900 text-sm">
                {formatoARS(cotizacion.tarifaConIva)}
              </span>
            )}
          </div>
          {cotizacion.diasEntrega !== undefined && (
            <p className="text-slate-600">
              Demora estimada:{' '}
              <strong className="text-slate-800">
                {cotizacion.diasEntrega}{' '}
                {cotizacion.diasEntrega === 1 ? 'día hábil' : 'días hábiles'}
              </strong>
            </p>
          )}
          <p className="text-[11px] text-slate-400">
            Estimación orientativa. El costo definitivo se confirma en el checkout según el carrito completo.
          </p>
        </div>
      )}
    </div>
  );
}
