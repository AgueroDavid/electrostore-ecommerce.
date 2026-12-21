'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { API_URL } from '@/lib/config';
import { formatoARS, formatearFecha, getEstadoBadgeClass, getEstadoLabel } from '@/lib/format';
import OrderStepper from '@/components/OrderStepper';
import type { ItemOrden, Orden } from '@/types';

const ESTADOS_PAGADOS = ['pagado', 'enviado', 'entregado'];
const ESTADOS_NO_PAGADOS = ['pendiente', 'cancelado'];

export default function MisComprasPage() {
  const [ordenes, setOrdenes] = useState<Orden[]>([]);
  const [cargando, setCargando] = useState(true);
  const [mensaje, setMensaje] = useState<string | null>(null);

  useEffect(() => {
    let ignore = false;
    const adminToken =
      (typeof window !== 'undefined' && localStorage.getItem('X_ADMIN_TOKEN')) ||
      process.env.NEXT_PUBLIC_ADMIN_TOKEN ||
      '';
    const headers: HeadersInit = adminToken
      ? {
          Accept: 'application/json',
          'X-Admin-Token': adminToken,
        }
      : {
          Accept: 'application/json',
        };

    fetch(`${API_URL}/api/ordenes`, { cache: 'no-store', headers })
      .then((respuesta) => {
        if (!respuesta.ok) throw new Error('Error al cargar las compras');
        return respuesta.json();
      })
      .then((data: Orden[]) => {
        if (!ignore) setOrdenes(data.filter((orden) => !ESTADOS_NO_PAGADOS.includes(orden.estado)));
      })
      .catch(() => {
        if (!ignore) setMensaje('No se pudo cargar el historial de compras');
      })
      .finally(() => {
        if (!ignore) setCargando(false);
      });
    return () => {
      ignore = true;
    };
  }, []);

  const descargarComprobante = (ordenId: number) => {
    const adminToken =
      (typeof window !== 'undefined' && localStorage.getItem('X_ADMIN_TOKEN')) ||
      process.env.NEXT_PUBLIC_ADMIN_TOKEN ||
      '';
    const url = `${API_URL}/api/ordenes/${ordenId}/factura?x_admin_token=${encodeURIComponent(adminToken)}`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  return (
    <div className="min-h-screen bg-slate-50 py-6 px-4 lg:px-6">
      <div className="max-w-6xl mx-auto">
        <div className="mb-6">
          <h1 className="text-2xl font-bold text-slate-900">Mis Compras y Comprobantes</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Historial de tus compras, seguimiento de envíos y comprobantes disponibles
          </p>
        </div>

        {mensaje && (
          <div className="mb-5 p-3.5 rounded-lg text-sm font-medium bg-red-50 text-red-700 border border-red-200">
            {mensaje}
          </div>
        )}

        {cargando ? (
          <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-10 text-center">
            <div className="animate-spin rounded-full h-9 w-9 border-3 border-blue-600 border-t-transparent mx-auto mb-3"></div>
            <p className="text-sm text-slate-500">Cargando tus compras...</p>
          </div>
        ) : ordenes.length === 0 ? (
          <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-10 text-center">
            <svg className="mx-auto h-14 w-14 text-slate-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z" />
            </svg>
            <h3 className="mt-4 text-lg font-semibold text-slate-900">No tenés compras aún</h3>
            <p className="mt-1.5 text-sm text-slate-500">
              Cuando realices una compra, aparecerá aquí tu historial y comprobantes.
            </p>
            <Link
              href="/"
              className="mt-5 inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 transition-colors"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
              </svg>
              Ir a comprar
            </Link>
          </div>
        ) : (
          <div className="w-full overflow-x-auto bg-white shadow-sm rounded-xl border border-slate-200">
            <table className="w-full min-w-[780px] text-sm text-left text-gray-700">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-500 uppercase">
                <tr>
                  <th className="py-2.5 px-4 text-left">Fecha</th>
                  <th className="py-2.5 px-4 text-left">Productos</th>
                  <th className="py-2.5 px-4 text-right">Total</th>
                  <th className="py-2.5 px-4 text-center">Estado</th>
                  <th className="py-2.5 px-4 text-center">Envío</th>
                  <th className="py-2.5 px-4 text-center">Comprobante</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {ordenes.map((orden) => {
                  const [fecha, hora] = formatearFecha(orden.fecha_creacion)
                    .split(',')
                    .map((parte) => parte.trim());

                  return (
                    <tr key={orden.id} className="hover:bg-slate-50 transition-colors">
                      <td className="py-3 px-4 text-left align-middle whitespace-nowrap">
                        <div className="text-slate-600 text-xs">
                          <div className="font-medium text-slate-800">{fecha}</div>
                          <div>{hora}</div>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-left align-middle">
                        {orden.items.map((item: ItemOrden & { nombre?: string }, idx: number) => (
                          <div key={idx} className="mb-0.5 break-words">
                            {item.cantidad}x {item.producto?.nombre || item.nombre || 'Producto sin nombre'}
                          </div>
                        ))}
                        {orden.costo_envio > 0 && (
                          <div className="mt-0.5 text-xs text-slate-500">Incluye envío</div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right font-semibold text-slate-900 align-middle whitespace-nowrap tabular-nums">
                        {formatoARS(orden.total)}
                      </td>
                      <td className="py-3 px-4 text-center align-middle">
                        <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold ${getEstadoBadgeClass(orden.estado)}`}>
                          {getEstadoLabel(orden.estado)}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-center align-middle">
                        {orden.tipo_envio === 'retiro_local' ? (
                          <div className="flex flex-col items-center gap-1">
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                              Retira en el local
                            </span>
                            {orden.estado_envio === 'Listo para Retiro' && (
                              <span className="text-[11px] font-semibold text-emerald-600">✓ Listo para retirar</span>
                            )}
                            {orden.estado_envio === 'Entregado' && (
                              <span className="text-[11px] font-semibold text-slate-500">✓ Entregado</span>
                            )}
                          </div>
                        ) : (
                          <div className="flex w-full justify-center overflow-hidden">
                            <OrderStepper estadoPago={orden.estado} estadoEnvio={orden.estado_envio} />
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-center align-middle">
                        {ESTADOS_PAGADOS.includes(orden.estado) ? (
                          <button
                            onClick={() => descargarComprobante(orden.id)}
                            className="bg-[#059669] hover:bg-[#047857] text-white px-3 py-1.5 rounded-lg font-medium text-xs leading-tight inline-flex items-center justify-center gap-1.5 whitespace-nowrap"
                          >
                            ↓ Comprobante PDF
                          </button>
                        ) : (
                          <span className="inline-flex items-center justify-center px-2.5 py-1.5 bg-slate-100 text-slate-400 text-xs font-medium rounded-lg cursor-not-allowed">
                            No disponible
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
