'use client';

import { useState } from 'react';
import Link from 'next/link';
import { API_URL } from '@/lib/config';
import { formatoARS, formatearFecha, getEstadoBadgeClass, getEstadoLabel } from '@/lib/format';
import OrderStepper from '@/components/OrderStepper';
import type { ItemOrden } from '@/types';

interface OrdenConsultada {
  id: number;
  total: number;
  fecha_creacion: string;
  items: ItemOrden[];
  tipo_envio: string;
  costo_envio: number;
  estado: string;
  estado_envio?: string | null;
  comprobante_disponible: boolean;
  comprobante_token?: string | null;
  comprobante_url?: string | null;
}

export default function MisComprasPage() {
  const [ordenIdInput, setOrdenIdInput] = useState('');
  const [emailInput, setEmailInput] = useState('');
  const [orden, setOrden] = useState<OrdenConsultada | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [descargandoPdf, setDescargandoPdf] = useState(false);
  const [errorDescarga, setErrorDescarga] = useState<string | null>(null);

  const handleConsultar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setErrorDescarga(null);

    const ordenIdLimpio = ordenIdInput.trim().replace(/^#/, '');
    const emailLimpio = emailInput.trim();

    if (!/^\d+$/.test(ordenIdLimpio) || Number(ordenIdLimpio) <= 0) {
      setError('Ingresá un número de orden válido (solo números).');
      return;
    }
    if (!emailLimpio || !emailLimpio.includes('@')) {
      setError('Ingresá el correo electrónico con el que realizaste la compra.');
      return;
    }

    setBuscando(true);
    try {
      const respuesta = await fetch(`${API_URL}/api/ordenes/consultar`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        cache: 'no-store',
        body: JSON.stringify({
          orden_id: Number(ordenIdLimpio),
          email: emailLimpio,
        }),
      });

      const data = await respuesta.json().catch(() => null);
      if (!respuesta.ok) {
        const detalle =
          typeof data?.detail === 'string'
            ? data.detail
            : respuesta.status === 429
              ? 'Realizaste demasiadas consultas seguidas. Esperá un minuto e intentá nuevamente.'
              : 'No pudimos consultar tu compra con esos datos.';
        setOrden(null);
        setError(detalle);
        return;
      }

      setOrden(data as OrdenConsultada);
    } catch {
      setOrden(null);
      setError('No pudimos conectarnos con el servidor. Intentá nuevamente en unos segundos.');
    } finally {
      setBuscando(false);
    }
  };

  const descargarComprobante = async () => {
    if (
      !orden ||
      !orden.comprobante_disponible ||
      (!orden.comprobante_token && !orden.comprobante_url) ||
      descargandoPdf
    ) {
      return;
    }

    setDescargandoPdf(true);
    setErrorDescarga(null);
    try {
      const res = orden.comprobante_token
        ? await fetch(`${API_URL}/api/ordenes/${orden.id}/comprobante.pdf`, {
            cache: 'no-store',
            headers: {
              'X-Comprobante-Token': orden.comprobante_token,
            },
          })
        : await fetch(`${API_URL}${orden.comprobante_url}`, {
            cache: 'no-store',
          });
      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        const detalle =
          typeof errorData?.detail === 'string'
            ? errorData.detail
            : 'No se pudo descargar el comprobante PDF.';
        throw new Error(detalle);
      }

      const blob = await res.blob();
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = `comprobante_orden_${orden.id}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(objectUrl);
    } catch (err) {
      setErrorDescarga(
        err instanceof Error ? err.message : 'No se pudo descargar el comprobante PDF.'
      );
    } finally {
      setDescargandoPdf(false);
    }
  };

  const [fecha, hora] = orden
    ? formatearFecha(orden.fecha_creacion)
        .split(',')
        .map((parte) => parte.trim())
    : ['', ''];

  return (
    <div className="min-h-screen bg-slate-50 py-8 px-4 lg:px-6">
      <div className="max-w-3xl mx-auto">
        <div className="mb-6">
          <h1 className="text-2xl font-bold text-slate-900">Consultar Mi Compra</h1>
          <p className="text-sm text-slate-500 mt-1">
            Ingresá tu número de orden y el correo electrónico usado en el checkout para ver el estado de tu envío y descargar tu comprobante PDF.
          </p>
        </div>

        <form
          onSubmit={handleConsultar}
          className="bg-white rounded-xl shadow-sm border border-slate-200 p-5 mb-6"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="orden-id"
                className="block text-xs font-semibold text-slate-700 uppercase tracking-wide mb-1.5"
              >
                Número de orden
              </label>
              <input
                id="orden-id"
                type="text"
                inputMode="numeric"
                value={ordenIdInput}
                onChange={(e) => setOrdenIdInput(e.target.value)}
                placeholder="Ej: 1024"
                required
                className="w-full h-10 px-3 text-sm bg-slate-50 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600 focus:bg-white transition-colors"
              />
            </div>

            <div>
              <label
                htmlFor="email-compra"
                className="block text-xs font-semibold text-slate-700 uppercase tracking-wide mb-1.5"
              >
                Email de compra
              </label>
              <input
                id="email-compra"
                type="email"
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                placeholder="tu@email.com"
                required
                className="w-full h-10 px-3 text-sm bg-slate-50 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600 focus:bg-white transition-colors"
              />
            </div>
          </div>

          <div className="mt-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <p className="text-xs text-slate-500">
              Por seguridad, solo mostramos los datos de la orden asociada al correo ingresado.
            </p>
            <button
              type="submit"
              disabled={buscando}
              className="h-10 px-5 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors whitespace-nowrap"
            >
              {buscando ? 'Consultando...' : 'Consultar compra'}
            </button>
          </div>
        </form>

        {error && (
          <div className="mb-6 p-3.5 rounded-lg text-sm font-medium bg-red-50 text-red-700 border border-red-200">
            {error}
          </div>
        )}

        {orden ? (
          <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
            <div className="p-5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 bg-slate-50/70">
              <div>
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Orden #{orden.id}
                </div>
                <div className="text-sm text-slate-600 mt-0.5">
                  {fecha} {hora ? `· ${hora}` : ''}
                </div>
              </div>
              <span
                className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold ${getEstadoBadgeClass(orden.estado)}`}
              >
                {getEstadoLabel(orden.estado)}
              </span>
            </div>

            <div className="p-5 space-y-5">
              {/* Seguimiento de envío */}
              <div>
                <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2.5">
                  Entrega
                </h2>
                {orden.tipo_envio === 'retiro_local' ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                      Retiro en local
                    </span>
                    {orden.estado_envio === 'Listo para Retiro' && (
                      <span className="text-xs font-semibold text-emerald-600">
                        ✓ Listo para retirar
                      </span>
                    )}
                    {orden.estado_envio === 'Entregado' && (
                      <span className="text-xs font-semibold text-slate-600">
                        ✓ Entregado
                      </span>
                    )}
                  </div>
                ) : (
                  <div className="py-1">
                    <OrderStepper estadoPago={orden.estado} estadoEnvio={orden.estado_envio} />
                  </div>
                )}
              </div>

              {/* Productos */}
              <div>
                <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2.5">
                  Detalle de productos
                </h2>
                <div className="divide-y divide-slate-100 border border-slate-100 rounded-lg">
                  {orden.items.map((item, idx) => (
                    <div
                      key={`${item.producto_id}-${idx}`}
                      className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm"
                    >
                      <div className="text-slate-800">
                        <span className="font-semibold">{item.cantidad}x</span>{' '}
                        {item.producto?.nombre || `Producto #${item.producto_id}`}
                      </div>
                      <div className="font-medium text-slate-700 tabular-nums whitespace-nowrap">
                        {formatoARS(item.precio_unitario * item.cantidad)}
                      </div>
                    </div>
                  ))}
                  {orden.costo_envio > 0 && (
                    <div className="flex items-center justify-between gap-3 px-3.5 py-2 text-xs text-slate-500 bg-slate-50/50">
                      <span>Costo de envío</span>
                      <span className="tabular-nums">{formatoARS(orden.costo_envio)}</span>
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-3 px-3.5 py-3 text-sm font-bold text-slate-900 bg-slate-50">
                    <span>Total</span>
                    <span className="tabular-nums">{formatoARS(orden.total)}</span>
                  </div>
                </div>
              </div>

              {/* Comprobante */}
              <div className="pt-2 border-t border-slate-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <p className="text-xs text-slate-500">
                  {orden.comprobante_disponible
                    ? 'Tu comprobante interno de compra está disponible para descargar en formato PDF.'
                    : 'El comprobante PDF se habilita una vez acreditado el pago.'}
                </p>

                {orden.comprobante_disponible && (orden.comprobante_token || orden.comprobante_url) ? (
                  <button
                    type="button"
                    disabled={descargandoPdf}
                    onClick={() => void descargarComprobante()}
                    className="bg-[#059669] hover:bg-[#047857] disabled:opacity-60 text-white px-4 py-2 rounded-lg font-semibold text-xs inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors"
                  >
                    {descargandoPdf ? 'Generando PDF...' : '↓ Descargar Comprobante PDF'}
                  </button>
                ) : (
                  <span className="inline-flex items-center justify-center px-3 py-2 bg-slate-100 text-slate-400 text-xs font-medium rounded-lg cursor-not-allowed">
                    Comprobante no disponible
                  </span>
                )}
              </div>

              {errorDescarga && (
                <p className="text-xs font-medium text-red-600">{errorDescarga}</p>
              )}
            </div>
          </div>
        ) : (
          <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-8 text-center">
            <svg
              className="mx-auto h-12 w-12 text-slate-300"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.5}
                d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z"
              />
            </svg>
            <h2 className="mt-3 text-base font-semibold text-slate-900">
              Seguí tu pedido en segundos
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Encontrá el número de orden en el correo de confirmación o en la pantalla de pago exitoso.
            </p>
            <Link
              href="/"
              className="mt-4 inline-flex items-center gap-2 px-4 py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 rounded-lg text-xs font-semibold transition-colors"
            >
              ← Volver al catálogo
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
