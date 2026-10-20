'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { API_URL } from '@/lib/config';
import { formatoARS, formatearFecha, getEstadoBadgeClass, getEstadoLabel } from '@/lib/format';
import OrderStepper from '@/components/OrderStepper';
import type { Orden } from '@/types';

const ESTADOS_PAGADOS = ['pagado', 'enviado', 'entregado'];
const ESTADOS_NO_PAGADOS = ['pendiente', 'cancelado'];

export default function MisPedidosPage() {
  const [ordenes, setOrdenes] = useState<Orden[]>([]);
  const [cargando, setCargando] = useState(true);
  const [mensaje, setMensaje] = useState<string | null>(null);

  useEffect(() => {
    let ignore = false;
    fetch(`${API_URL}/api/ordenes`, { cache: 'no-store' })
      .then((respuesta) => {
        if (!respuesta.ok) throw new Error('Error al cargar las órdenes');
        return respuesta.json();
      })
      .then((data: Orden[]) => {
        if (!ignore) setOrdenes(data.filter((orden) => !ESTADOS_NO_PAGADOS.includes(orden.estado)));
      })
      .catch(() => {
        if (!ignore) setMensaje('No se pudo cargar el historial de pedidos');
      })
      .finally(() => {
        if (!ignore) setCargando(false);
      });
    return () => {
      ignore = true;
    };
  }, []);

  const descargarFactura = (ordenId: number) => {
    const url = `${API_URL}/api/ordenes/${ordenId}/factura`;
    window.open(url, '_blank');
  };

  return (
    <div className="min-h-screen bg-slate-50 py-8 px-4">
      <div className="max-w-[1200px] mx-auto">
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-slate-900">Mis Pedidos y Comprobantes</h1>
          <p className="text-slate-500 mt-1">Historial de tus compras y facturas disponibles</p>
        </div>

        {mensaje && (
          <div className="mb-6 p-4 rounded-lg text-sm font-medium bg-red-50 text-red-700 border border-red-200">
            {mensaje}
          </div>
        )}

        {cargando ? (
          <div className="bg-white rounded-2xl shadow-lg border border-slate-100 p-12 text-center">
            <div className="animate-spin rounded-full h-10 w-10 border-3 border-blue-600 border-t-transparent mx-auto mb-4"></div>
            <p className="text-slate-500">Cargando tus pedidos...</p>
          </div>
        ) : ordenes.length === 0 ? (
          <div className="bg-white rounded-2xl shadow-lg border border-slate-100 p-12 text-center">
            <svg className="mx-auto h-16 w-16 text-slate-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z" />
            </svg>
            <h3 className="mt-4 text-lg font-medium text-slate-900">No tienes pedidos aún</h3>
            <p className="mt-2 text-slate-500">Cuando realices una compra, aparecerá aquí tu historial.</p>
            <Link
              href="/"
              className="mt-6 inline-flex items-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-lg font-semibold hover:bg-blue-700 transition-colors"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
              </svg>
              Ir a comprar
            </Link>
          </div>
        ) : (
          <div className="bg-white rounded-2xl shadow-lg border border-slate-100 overflow-hidden">
            <div className="w-full overflow-x-auto">
              <table className="w-full min-w-[820px]">
                <thead className="bg-slate-50">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-semibold text-slate-600 uppercase tracking-wider">Orden</th>
                    <th className="px-6 py-3 text-left text-xs font-semibold text-slate-600 uppercase tracking-wider">Fecha</th>
                    <th className="px-6 py-3 text-left text-xs font-semibold text-slate-600 uppercase tracking-wider">Productos</th>
                    <th className="px-6 py-3 text-right text-xs font-semibold text-slate-600 uppercase tracking-wider">Total</th>
                    <th className="px-6 py-3 text-left text-xs font-semibold text-slate-600 uppercase tracking-wider">Estado</th>
                    <th className="px-6 py-3 text-center text-xs font-semibold text-slate-600 uppercase tracking-wider min-w-[300px]">Envío</th>
                    <th className="px-6 py-3 text-center text-xs font-semibold text-slate-600 uppercase tracking-wider">Comprobante</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ordenes.map((orden) => (
                    <tr key={orden.id} className="hover:bg-slate-50 transition-colors">
                      <td className="px-6 py-4 text-sm font-mono text-slate-900">#{orden.id}</td>
                      <td className="px-6 py-4 text-sm text-slate-700">{formatearFecha(orden.fecha_creacion)}</td>
                      <td className="px-6 py-4">
                        <div className="space-y-1 max-w-xs">
                          {orden.items.map((item, idx) => (
                            <div key={idx} className="text-sm text-slate-700 flex justify-between">
                              <span className="truncate pr-2">{item.cantidad}x Producto #{item.producto_id}</span>
                              <span className="font-medium text-slate-900 whitespace-nowrap">{formatoARS(item.precio_unitario * item.cantidad)}</span>
                            </div>
                          ))}
                          {orden.costo_envio > 0 && (
                            <div className="text-sm text-slate-500 flex justify-between border-t border-slate-100 pt-1">
                              <span>Envío</span>
                              <span className="font-medium text-slate-900">{formatoARS(orden.costo_envio)}</span>
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4 text-right text-lg font-bold text-slate-900">{formatoARS(orden.total)}</td>
                      <td className="px-6 py-4">
                        <span className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold ${getEstadoBadgeClass(orden.estado)}`}>
                          {getEstadoLabel(orden.estado)}
                        </span>
                      </td>
                      <td className="px-6 py-4 align-middle text-center">
                        {orden.tipo_envio === 'retiro_local' ? (
                          <div className="flex flex-col items-center gap-1">
                            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-amber-50 text-amber-700 border border-amber-200">
                              🛒 Retira en el local
                            </span>
                            {orden.estado_envio === 'Listo para Retiro' && (
                              <span className="text-[11px] font-semibold text-emerald-600">
                                ✓ Listo para retirar
                              </span>
                            )}
                            {orden.estado_envio === 'Entregado' && (
                              <span className="text-[11px] font-semibold text-slate-500">
                                ✓ Entregado
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="flex justify-center w-full">
                            <OrderStepper estadoPago={orden.estado} estadoEnvio={orden.estado_envio} />
                          </div>
                        )}
                      </td>
                      <td className="px-6 py-4 text-center">
                        {ESTADOS_PAGADOS.includes(orden.estado) && (
                          <button
                            onClick={() => descargarFactura(orden.id)}
                            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-emerald-600 text-white text-sm font-medium rounded-lg hover:bg-emerald-700 transition-colors shadow-sm"
                          >
                            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                            </svg>
                            Descargar PDF
                          </button>
                        )}
                        {!ESTADOS_PAGADOS.includes(orden.estado) && (
                          <span className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-slate-100 text-slate-400 text-sm font-medium rounded-lg cursor-not-allowed">
                            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
                            </svg>
                            No disponible
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}