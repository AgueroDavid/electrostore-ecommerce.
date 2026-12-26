'use client';

import { parseMpCuotasSinInteres, type MpCuotasSinInteres } from '@/lib/config';
import { useConfigPagos } from '@/lib/useConfigPagos';

/**
 * Wrapper de compatibilidad que devuelve el máximo de cuotas sin interés
 * activas en la cuenta de Mercado Pago desde GET /api/config/pagos.
 */
export function useMpCuotasSinInteres(): MpCuotasSinInteres {
  const { max_cuotas_sin_interes_cuenta } = useConfigPagos();
  return parseMpCuotasSinInteres(max_cuotas_sin_interes_cuenta);
}
