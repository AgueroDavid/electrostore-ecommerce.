export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

export const MP_CUOTAS_SIN_INTERES_PERMITIDAS = [0, 3, 6, 9, 12] as const;
export type MpCuotasSinInteres = (typeof MP_CUOTAS_SIN_INTERES_PERMITIDAS)[number];

export const LEYENDA_CUOTAS_MP_ESTANDAR = 'Cuotas con tarjeta vía Mercado Pago';

export function parseMpCuotasSinInteres(raw: unknown): MpCuotasSinInteres {
  const num = Number(raw);
  if (
    Number.isInteger(num) &&
    (MP_CUOTAS_SIN_INTERES_PERMITIDAS as readonly number[]).includes(num)
  ) {
    return num as MpCuotasSinInteres;
  }
  return 0;
}

export const MP_CUOTAS_SIN_INTERES: MpCuotasSinInteres = parseMpCuotasSinInteres(
  process.env.NEXT_PUBLIC_MP_CUOTAS_SIN_INTERES
);

/**
 * Resuelve la URL de una imagen:
 * - Si comienza con http://, https://, data: o blob:, la devuelve tal cual (sin anteponer API_URL).
 * - Si es una ruta relativa local (ej. /static/images/...), antepone API_URL.
 */
export function resolveImageUrl(url?: string | null): string {
  const raw = (url ?? '').trim();
  if (!raw) return '';
  if (
    raw.startsWith('http://') ||
    raw.startsWith('https://') ||
    raw.startsWith('data:') ||
    raw.startsWith('blob:')
  ) {
    return raw;
  }
  const base = API_URL.replace(/\/+$/, '');
  const path = raw.startsWith('/') ? raw : `/${raw}`;
  return `${base}${path}`;
}
