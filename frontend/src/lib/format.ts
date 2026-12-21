                                                                                                                                                                                                                               
                         export const formatoARS = (valor: number) =>
  `$${valor.toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const formatearFecha = (fechaISO: string) =>
  new Date(fechaISO).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

const ESTADO_STYLES: Record<string, string> = {
  pagado: 'bg-emerald-100 text-emerald-700',
  approved: 'bg-emerald-100 text-emerald-700',
  pendiente: 'bg-amber-100 text-amber-700',
  pending: 'bg-amber-100 text-amber-700',
  enviado: 'bg-blue-100 text-blue-700',
  entregado: 'bg-slate-100 text-slate-700',
  cancelado: 'bg-red-100 text-red-700',
  rejected: 'bg-red-100 text-red-700',
  reembolsado: 'bg-rose-100 text-rose-700',
};

export const getEstadoBadgeClass = (estado: string) =>
  ESTADO_STYLES[estado?.toLowerCase()] ?? 'bg-slate-100 text-slate-700';

const ESTADO_LABELS: Record<string, string> = {
  pagado: 'Pagado',
  pendiente: 'Pendiente',
  cancelado: 'Cancelado',
  reembolsado: 'Reembolsado',
  enviado: 'Enviado',
  entregado: 'Entregado',
  approved: 'Pagado',
  pending: 'Pendiente',
  rejected: 'Cancelado',
};

export const getEstadoLabel = (estado: string | null | undefined) => {
  if (!estado) return 'Desconocido';
  return (
    ESTADO_LABELS[estado.toLowerCase()] ??
    estado.charAt(0).toUpperCase() + estado.slice(1)
  );
};

export const getStockBadgeClass = (stock: number) => {
  if (stock === 0) return 'bg-red-100 text-red-700';
  if (stock < 5) return 'bg-orange-100 text-orange-700';
  return 'bg-emerald-100 text-emerald-700';
};

export const CUOTAS_SIN_INTERES_OPCIONES = [3, 6, 9, 12, 18] as const;

export const calcularMontoCuota = (precio: number, cuotas: number): number => {
  if (!Number.isFinite(precio) || precio <= 0 || !Number.isFinite(cuotas) || cuotas <= 0) {
    return 0;
  }
  return Math.round((precio / cuotas) * 100) / 100;
};

export const formatearCuotaSinInteres = (precio: number, cuotas: number): string => {
  const monto = calcularMontoCuota(precio, cuotas);
  return `${cuotas} x ${formatoARS(monto)} Sin\u00A0Interés`;
};

export const normalizarMarcaVisible = (marca?: string | null): string => {
  const limpia = (marca ?? '').trim();
  return limpia || 'Genérico';
};

export const ALICUOTAS_IVA_OPCIONES = [
  { value: 21, label: '21% (General)' },
  { value: 10.5, label: '10,5% (Informática / Reducida)' },
  { value: 0, label: '0% (Exento)' },
] as const;

export const calcularPrecioSinImpuestos = (
  precio: number,
  alicuotaIva = 21
): number => {
  if (!Number.isFinite(precio) || precio <= 0) return 0;
  const alicuota = Number.isFinite(alicuotaIva) ? alicuotaIva : 21;
  if (alicuota <= 0) return Math.round(precio * 100) / 100;
  return Math.round((precio / (1 + alicuota / 100)) * 100) / 100;
};

export const formatearAlicuotaIva = (alicuotaIva?: number | null): string => {
  const val = typeof alicuotaIva === 'number' && Number.isFinite(alicuotaIva) ? alicuotaIva : 21;
  if (val === 0) return 'Exento';
  if (val === 10.5) return '10,5%';
  return `${val}%`;
};