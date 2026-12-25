'use client';

import { useEffect, useState, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import { API_URL } from '@/lib/config';

type EstadoPago = 'verificando' | 'aprobado' | 'pendiente' | 'cancelado' | 'error';

const ESTADOS_PAGADOS = new Set(['pagado', 'enviado', 'entregado']);
const ESTADOS_CANCELADOS = new Set(['cancelado', 'reembolsado']);
const MAX_INTENTOS_VERIFICACION = 8;
const INTERVALO_POLLING_MS = 2500;

function PagoExitosoContent() {
  const searchParams = useSearchParams();
  const ordenId = searchParams.get('orden') ?? searchParams.get('external_reference');
  const tokenParam = searchParams.get('token');
  const retornoTokenParam = searchParams.get('rt');
  const { clearCart } = useCart();
  const [estadoPago, setEstadoPago] = useState<EstadoPago>(() => (
    ordenId && /^\d+$/.test(ordenId) ? 'verificando' : 'error'
  ));
  const [comprobanteToken, setComprobanteToken] = useState<string>(tokenParam ?? '');
  const [descargandoPdf, setDescargandoPdf] = useState(false);
  const [errorDescarga, setErrorDescarga] = useState<string | null>(null);
  const [reintentoManual, setReintentoManual] = useState(0);

  useEffect(() => {
    if (!ordenId || !/^\d+$/.test(ordenId)) {
      return;
    }

    let cancelado = false;
    let timeoutId: number | null = null;
    let tokenComprobante = tokenParam ?? '';

    if (tokenParam) {
      try {
        sessionStorage.setItem(`comprobante_token_${ordenId}`, tokenParam);
      } catch {
        // Ignorar errores de sessionStorage
      }
    } else {
      try {
        tokenComprobante = sessionStorage.getItem(`comprobante_token_${ordenId}`) ?? '';
      } catch {
        tokenComprobante = '';
      }
    }

    // Limpiar tokens sensibles (token / rt) de la barra de direcciones e historial
    if (tokenParam || retornoTokenParam) {
      try {
        const urlActual = new URL(window.location.href);
        let cambio = false;
        if (urlActual.searchParams.has('token')) {
          urlActual.searchParams.delete('token');
          cambio = true;
        }
        if (urlActual.searchParams.has('rt')) {
          urlActual.searchParams.delete('rt');
          cambio = true;
        }
        if (cambio) {
          const urlLimpia = `${urlActual.pathname}${urlActual.search}${urlActual.hash}`;
          window.history.replaceState(window.history.state, '', urlLimpia);
        }
      } catch {
        // Ignorar errores de History API
      }
    }

    // Para estado-pago aceptamos comprobanteToken (sessionStorage) o el token efímero de retorno (rt)
    const tokenParaEstado = tokenComprobante || (retornoTokenParam ?? '');
    const headers: HeadersInit = tokenParaEstado
      ? { 'X-Comprobante-Token': tokenParaEstado }
      : {};

    const consultarEstado = (intento: number) => {
      fetch(`${API_URL}/api/ordenes/${ordenId}/estado-pago`, {
        cache: 'no-store',
        credentials: 'include',
        headers,
      })
        .then((respuesta) => {
          if (!respuesta.ok) {
            throw new Error('No se pudo verificar el estado del pago');
          }
          return respuesta.json();
        })
        .then((data: { estado?: string }) => {
          if (cancelado) return;
          if (tokenComprobante) {
            setComprobanteToken(tokenComprobante);
          }
          const estadoOrden = (data.estado ?? '').toLowerCase();

          if (ESTADOS_PAGADOS.has(estadoOrden)) {
            setEstadoPago('aprobado');
            clearCart();
            return;
          }
          if (ESTADOS_CANCELADOS.has(estadoOrden)) {
            setEstadoPago('cancelado');
            return;
          }
          if (intento < MAX_INTENTOS_VERIFICACION) {
            timeoutId = window.setTimeout(() => {
              if (!cancelado) {
                consultarEstado(intento + 1);
              }
            }, INTERVALO_POLLING_MS);
            return;
          }
          setEstadoPago('pendiente');
        })
        .catch(() => {
          if (!cancelado) {
            if (tokenComprobante) {
              setComprobanteToken(tokenComprobante);
            }
            setEstadoPago('error');
          }
        });
    };

    consultarEstado(1);

    return () => {
      cancelado = true;
      if (timeoutId !== null) {
        window.clearTimeout(timeoutId);
      }
    };
  }, [ordenId, tokenParam, retornoTokenParam, clearCart, reintentoManual]);

  const descargarComprobante = async () => {
    if (!ordenId || !comprobanteToken || descargandoPdf) return;
    setDescargandoPdf(true);
    setErrorDescarga(null);
    try {
      const url = `${API_URL}/api/ordenes/${ordenId}/comprobante.pdf`;
      const res = await fetch(url, {
        cache: 'no-store',
        headers: {
          'X-Comprobante-Token': comprobanteToken,
        },
      });
      if (!res.ok) {
        const errorData = await res.json().catch(() => null);
        const detalle = typeof errorData?.detail === 'string'
          ? errorData.detail
          : 'No se pudo descargar el comprobante PDF.';
        throw new Error(detalle);
      }
      const blob = await res.blob();
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = `comprobante_orden_${ordenId}.pdf`;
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

  if (estadoPago === 'verificando') {
    return (
      <div className="max-w-2xl mx-auto mt-16 p-8 bg-white rounded-2xl shadow-sm border border-gray-100 text-center">
        <div className="animate-spin rounded-full h-12 w-12 border-4 border-blue-600 border-t-transparent mx-auto mb-5"></div>
        <h2 className="text-2xl font-extrabold text-gray-800">Verificando tu pago</h2>
        <p className="text-gray-600 mt-2">Estamos confirmando el estado con Mercado Pago.</p>
      </div>
    );
  }

  if (estadoPago !== 'aprobado') {
    const esCancelado = estadoPago === 'cancelado';
    const titulo = esCancelado ? 'El pago no se completó' : 'Pago pendiente de confirmación';
    const detalle = esCancelado
      ? 'Mercado Pago informó que el pago fue rechazado o cancelado. Podés intentarlo nuevamente.'
      : estadoPago === 'pendiente'
        ? 'Mercado Pago todavía está procesando el pago. Te avisaremos cuando se acredite.'
        : 'No pudimos verificar el estado del pago. Revisá tus compras o contactanos.';

    return (
      <div className="max-w-2xl mx-auto mt-16 p-8 bg-white rounded-2xl shadow-sm border border-gray-100 text-center">
        <div className={`w-20 h-20 rounded-full flex items-center justify-center mx-auto mb-6 ${esCancelado ? 'bg-red-100' : 'bg-amber-100'}`}>
          <svg className={`w-10 h-10 ${esCancelado ? 'text-red-600' : 'text-amber-600'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        </div>

        <h2 className="text-3xl font-extrabold text-gray-800 mb-4">{titulo}</h2>
        <p className="text-gray-600 mb-8 text-lg">{detalle}</p>
        {ordenId && <p className="text-sm text-gray-500 mb-6">Orden <strong>#{ordenId}</strong></p>}

        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          {estadoPago === 'pendiente' && ordenId && (
            <button
              type="button"
              onClick={() => {
                setEstadoPago('verificando');
                setReintentoManual((n) => n + 1);
              }}
              className="bg-[#009EE3] text-white px-6 py-3 rounded-lg font-bold hover:bg-[#0088C4] transition-colors flex items-center justify-center"
            >
              Volver a verificar estado
            </button>
          )}
          <Link
            href="/mis-compras"
            className="bg-gray-100 text-gray-800 px-6 py-3 rounded-lg font-bold hover:bg-gray-200 transition-colors border border-gray-200 flex items-center justify-center"
          >
            Ver mis compras
          </Link>
          {esCancelado && (
            <Link
              href="/checkout"
              className="bg-[#009EE3] text-white px-6 py-3 rounded-lg font-bold hover:bg-[#0088C4] transition-colors flex items-center justify-center"
            >
              Intentar nuevamente
            </Link>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto mt-16 p-8 bg-white rounded-2xl shadow-sm border border-gray-100 text-center">
      <div className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-6">
        <svg className="w-10 h-10 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
        </svg>
      </div>

      <h2 className="text-3xl font-extrabold text-gray-800 mb-4">¡Compra completada con éxito!</h2>
      <p className="text-gray-600 mb-3 text-lg">
        Tu pago fue confirmado.
        {ordenId && <span> Tu número de comprobante es el <strong>#{ordenId}</strong>.</span>}
      </p>
      <p className="text-sm text-gray-500 mb-8">
        También enviamos una copia de tu comprobante en formato PDF a tu correo electrónico.
      </p>

      <div className="flex flex-col sm:flex-row gap-4 justify-center">
        <Link
          href="/"
          className="bg-gray-100 text-gray-800 px-6 py-3 rounded-lg font-bold hover:bg-gray-200 transition-colors border border-gray-200 flex items-center justify-center"
        >
          Volver al Catálogo
        </Link>

        {ordenId && comprobanteToken && (
          <button
            type="button"
            disabled={descargandoPdf}
            onClick={descargarComprobante}
            className="bg-white text-green-700 border-2 border-green-600 px-6 py-3 rounded-lg font-bold hover:bg-green-50 disabled:opacity-60 disabled:cursor-not-allowed transition-colors flex items-center justify-center gap-2 shadow-sm"
          >
            {descargandoPdf ? 'Generando PDF...' : 'Descargar comprobante (PDF)'}
          </button>
        )}
      </div>

      {errorDescarga && (
        <p className="mt-4 text-sm text-red-600 font-medium">{errorDescarga}</p>
      )}
    </div>
  );
}

// Envoltorio Suspense obligatorio en Next.js al usar "useSearchParams"
export default function PagoExitosoPage() {
  return (
    <Suspense fallback={<div className="text-center mt-20 text-gray-500 font-medium text-lg">Cargando detalles de tu orden...</div>}>
      <PagoExitosoContent />
    </Suspense>
  );
}
