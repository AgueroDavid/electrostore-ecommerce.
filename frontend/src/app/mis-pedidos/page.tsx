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
    const adminToken =
      (typeof window !== 'undefined' && localStorage.getItem('X_ADMIN_TOKEN')) ||
      process.env.NEXT_PUBLIC_ADMIN_TOKEN ||
      '';
    const url = `${API_URL}/api/ordenes/${ordenId}/factura?x_admin_token=${encodeURIComponent(adminToken)}`;
    window.open(url, '_blank', 'noopener,noreferrer');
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
          <div className="max-w-5xl mx-auto w-full overflow-x-auto shadow-sm rounded-lg border border-gray-100">
            <table className="w-full table-fixed text-sm text-left text-gray-700">
              <thead className="bg-slate-50">
                <tr>
                  <th className="w-[15%] py-4 pl-6 text-left">FECHA</th>
                  <th className="w-[35%] py-4 text-left">PRODUCTOS</th>
                  <th className="w-[12%] py-4 text-right pr-4 font-medium">TOTAL</th>
                  <th className="w-[10%] py-4 text-center">ESTADO</th>
                  <th className="w-[14%] py-4 text-center">ENVÍO</th>
                  <th className="w-[14%] py-4 text-center pr-6">COMPROBANTE</th>
                </tr>
              </thead>
                <tbody className="divide-y divide-slate-100">
                  {ordenes.map((orden) => {
                    const [fecha, hora] = formatearFecha(orden.fecha_creacion)
                      .split(',')
                      .map((parte) => parte.trim());

                    return (
                      <tr key={orden.id} className="hover:bg-slate-50 transition-colors">
                        <td className="w-[15%] py-4 pl-6 text-left align-middle">
                          <div className="text-gray-600">
                            <div>{fecha}</div>
                            <div>{hora}</div>
                          </div>
                        </td>
                        <td className="w-[35%] py-4 text-left align-middle">
                          {orden.items.map((item: ItemOrden & { nombre?: string }, idx: number) => (
                            <div key={idx} className="mb-1 break-words">
                              {item.cantidad}x {item.producto?.nombre || item.nombre || 'Producto sin nombre'}
                            </div>
                          ))}
                          {orden.costo_envio > 0 && (
                            <div className="mt-1 text-xs text-slate-500">Incluye envío</div>
                          )}
                        </td>
                        <td className="w-[12%] py-4 text-right pr-4 font-medium align-middle">{formatoARS(orden.total)}</td>
                        <td className="w-[10%] py-4 text-center align-middle">
                          <span className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold ${getEstadoBadgeClass(orden.estado)}`}>
                            {getEstadoLabel(orden.estado)}
                          </span>
                        </td>
                        <td className="w-[14%] py-4 text-center align-middle">
                          {orden.tipo_envio === 'retiro_local' ? (
                            <div className="flex flex-col items-center gap-1">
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
                            <div className="flex w-full justify-center overflow-hidden">
                              <OrderStepper estadoPago={orden.estado} estadoEnvio={orden.estado_envio} />
                            </div>
                          )}
                        </td>
                        <td className="w-[14%] py-4 text-center pr-6 align-middle">
                          {ESTADOS_PAGADOS.includes(orden.estado) ? (
                            <button
                              onClick={() => descargarFactura(orden.id)}
                              className="bg-[#059669] hover:bg-[#047857] text-white px-2 py-2 rounded font-medium text-xs leading-tight inline-flex w-full items-center justify-center gap-1.5"
                            >
                              ↓ Descargar Comprobante
                            </button>
                          ) : (
                            <span className="inline-flex w-full items-center justify-center gap-1.5 px-2 py-2 bg-slate-100 text-slate-400 text-xs font-medium rounded-lg cursor-not-allowed leading-tight">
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
