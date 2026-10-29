'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { API_URL } from '@/lib/config';
import { formatoARS, formatearFecha, getEstadoBadgeClass, getEstadoLabel } from '@/lib/format';
import OrderStepper from '@/components/OrderStepper';
import type { ItemOrden, Orden } from '@/types';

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
          <div className="w-full bg-white rounded-xl shadow-sm mb-6">
            <div className="block w-full overflow-x-auto pb-4 px-1">
              <table className="w-full text-sm">
                <thead className="bg-slate-50">
                  <tr>
                    <th className="px-2 py-3 text-center whitespace-nowrap">FECHA</th>
                    <th className="px-2 py-3 text-left min-w-[220px] whitespace-normal">PRODUCTOS</th>
                    <th className="px-2 py-3 text-center whitespace-nowrap font-medium">TOTAL</th>
                    <th className="px-2 py-3 text-center whitespace-nowrap">ESTADO</th>
                    <th className="px-2 py-3 text-center">ENVÍO</th>
                    <th className="px-2 py-3 text-center whitespace-nowrap">COMPROBANTE</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ordenes.map((orden) => {
                    const [fecha, hora] = formatearFecha(orden.fecha_creacion)
                      .split(',')
                      .map((parte) => parte.trim());

                    return (
                      <tr key={orden.id} className="hover:bg-slate-50 transition-colors">
                        <td className="px-2 py-3 text-center whitespace-nowrap">
                          <div className="text-gray-600">
                            <div>{fecha}</div>
                            <div>{hora}</div>
                          </div>
                        </td>
                        <td className="px-2 py-3 text-left min-w-[220px] whitespace-normal">
                          {orden.items.map((item: ItemOrden & { nombre?: string }, idx: number) => (
                            <div key={idx} className="flex justify-between items-start gap-4 mb-1">
                              <div className="flex-1 whitespace-normal break-words max-w-[220px]">
                                {item.cantidad}x {item.producto?.nombre || item.nombre || 'Producto sin nombre'}
                              </div>
                              <div className="font-medium whitespace-nowrap">{formatoARS(item.precio_unitario * item.cantidad)}</div>
                            </div>
                          ))}
                          {orden.costo_envio > 0 && (
                            <div className="flex justify-between items-start gap-4 mb-1">
                              <div className="flex-1 whitespace-normal break-words max-w-[220px]">Envío</div>
                              <div className="font-medium whitespace-nowrap">{formatoARS(orden.costo_envio)}</div>
                            </div>
                          )}
                        </td>
                        <td className="px-2 py-3 text-center whitespace-nowrap font-medium">{formatoARS(orden.total)}</td>
                        <td className="px-2 py-3 text-center whitespace-nowrap">
                          <span className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold ${getEstadoBadgeClass(orden.estado)}`}>
                            {getEstadoLabel(orden.estado)}
                          </span>
                        </td>
                        <td className="px-2 py-3 text-center">
                          {orden.tipo_envio === 'retiro_local' ? (
                            <div className="flex flex-col items-center gap-1 min-w-[260px]">
                              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-amber-50 text-amber-700 border border-amber-200">
                                🛒 Retira en el local
                              </span>
                              {orden.estado_envio === 'Listo para Retiro' && (
                                <span className="text-[11px] font-semibold text-emerald-600">✓ Listo para retirar</span>
                              )}
                              {orden.estado_envio === 'Entregado' && (
                                <span className="text-[11px] font-semibold text-slate-500">✓ Entregado</span>
                              )}
                            </div>
                          ) : (
                            <div className="flex justify-center w-full min-w-[260px]">
                              <OrderStepper estadoPago={orden.estado} estadoEnvio={orden.estado_envio} />
                            </div>
                          )}
                        </td>
                        <td className="px-2 py-3 text-center whitespace-nowrap">
                          {ESTADOS_PAGADOS.includes(orden.estado) ? (
                            <button
                              onClick={() => descargarFactura(orden.id)}
                              className="bg-[#059669] hover:bg-[#047857] text-white px-4 py-2 rounded font-medium whitespace-nowrap shrink-0 flex items-center gap-2"
                            >
                              ↓ Descargar PDF
                            </button>
                          ) : (
                            <span className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-slate-100 text-slate-400 text-sm font-medium rounded-lg cursor-not-allowed whitespace-nowrap">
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
          </div>
        )}
      </div>
    </div>
  );
}
