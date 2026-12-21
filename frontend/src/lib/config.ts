export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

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
