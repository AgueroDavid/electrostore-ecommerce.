'use client';

import { useEffect, useState } from 'react';
import {
  API_URL,
  MP_CUOTAS_SIN_INTERES,
  parseMpCuotasSinInteres,
  type MpCuotasSinInteres,
} from '@/lib/config';

let cachedMpCuotas: MpCuotasSinInteres | null = null;
let inflightRequest: Promise<MpCuotasSinInteres> | null = null;

async function fetchMpCuotasPublica(): Promise<MpCuotasSinInteres> {
  if (cachedMpCuotas !== null) {
    return cachedMpCuotas;
  }
  if (!inflightRequest) {
    inflightRequest = fetch(`${API_URL}/api/config/publica`, { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { mp_cuotas_sin_interes?: unknown } | null) => {
        const valor =
          data && typeof data === 'object' && 'mp_cuotas_sin_interes' in data
            ? parseMpCuotasSinInteres(data.mp_cuotas_sin_interes)
            : MP_CUOTAS_SIN_INTERES;
        cachedMpCuotas = valor;
        return valor;
      })
      .catch(() => MP_CUOTAS_SIN_INTERES)
      .finally(() => {
        inflightRequest = null;
      });
  }
  return inflightRequest;
}

/**
 * Devuelve la configuración global de cuotas sin interés de Mercado Pago.
 * Arranca con NEXT_PUBLIC_MP_CUOTAS_SIN_INTERES (default 0) para SSR/hidratación
 * determinística y se sincroniza con GET /api/config/publica del backend.
 */
export function useMpCuotasSinInteres(): MpCuotasSinInteres {
  const [cuotas, setCuotas] = useState<MpCuotasSinInteres>(
    () => cachedMpCuotas ?? MP_CUOTAS_SIN_INTERES
  );

  useEffect(() => {
    let cancelado = false;
    fetchMpCuotasPublica().then((valor) => {
      if (!cancelado) {
        setCuotas(valor);
      }
    });
    return () => {
      cancelado = true;
    };
  }, []);

  return cuotas;
}
