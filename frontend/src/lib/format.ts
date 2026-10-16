                                                                                                                                                                                                                               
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
};

export const getEstadoBadgeClass = (estado: string) =>
  ESTADO_STYLES[estado?.toLowerCase()] ?? 'bg-slate-100 text-slate-700';

const ESTADO_LABELS: Record<string, string> = {
  pagado: 'Pagado',
  pendiente: 'Pendiente',
  cancelado: 'Cancelado',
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
  if (stock <= 5) return 'bg-orange-100 text-orange-700';
  return 'bg-emerald-100 text-emerald-700';
};

const ESTADO_ENVIO_STYLES: Record<string, string> = {
  preparando: 'bg-amber-100 text-amber-700',
  'listo para retiro': 'bg-sky-100 text-sky-700',
  enviado: 'bg-blue-100 text-blue-700',
  entregado: 'bg-emerald-100 text-emerald-700',
};

export const getEstadoEnvioBadgeClass = (estadoEnvio: string | null | undefined) => {
  if (!estadoEnvio) return 'bg-slate-100 text-slate-500';
  return ESTADO_ENVIO_STYLES[estadoEnvio.toLowerCase()] ?? 'bg-slate-100 text-slate-500';
};

export const getEstadoEnvioLabel = (estadoEnvio: string | null | undefined) =>
  estadoEnvio || 'Sin asignar';