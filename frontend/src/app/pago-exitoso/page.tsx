'use client';

import { useEffect, useState, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import { API_URL } from '@/lib/config';

type EstadoPago = 'verificando' | 'aprobado' | 'pendiente' | 'cancelado' | 'error';

const ESTADOS_PAGADOS = new Set(['pagado', 'enviado', 'entregado']);
const ESTADOS_CANCELADOS = new Set(['cancelado', 'reembolsado']);

function getAdminToken(): string {
  return (
    process.env.NEXT_PUBLIC_ADMIN_TOKEN ||
    (typeof window !== 'undefined' ? localStorage.getItem('X_ADMIN_TOKEN') : '') ||
    ''
  );
}

function PagoExitosoContent() {
  const searchParams = useSearchParams();
  const ordenId = searchParams.get('orden') ?? searchParams.get('external_reference');
  const { clearCart } = useCart();
  const [estadoPago, setEstadoPago] = useState<EstadoPago>(() => (
    ordenId && /^\d+$/.test(ordenId) ? 'verificando' : 'error'
  ));

  useEffect(() => {
    if (!ordenId || !/^\d+$/.test(ordenId)) {
      return;
    }

    let cancelado = false;

    fetch(`${API_URL}/api/ordenes/${ordenId}/estado-pago`, {
      cache: 'no-store',
    })
      .then((respuesta) => {
        if (!respuesta.ok) {
          throw new Error('No se pudo verificar el estado del pago');
        }
        return respuesta.json();
      })
      .then((data: { estado?: string }) => {
        if (cancelado) return;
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
        setEstadoPago('pendiente');
      })
      .catch(() => {
        if (!cancelado) setEstadoPago('error');
      });

    return () => {
      cancelado = true;
    };
  }, [ordenId, clearCart]);

  const abrirComprobante = () => {
    if (!ordenId) return;
    const token = getAdminToken();
    const url = `${API_URL}/api/ordenes/${ordenId}/factura?x_admin_token=${encodeURIComponent(token)}`;
    window.open(url, '_blank', 'noopener,noreferrer');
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
        : 'No pudimos verificar el estado del pago. Revisá tus pedidos o contactanos.';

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
          <Link
            href="/mis-pedidos"
            className="bg-gray-100 text-gray-800 px-6 py-3 rounded-lg font-bold hover:bg-gray-200 transition-colors border border-gray-200 flex items-center justify-center"
          >
            Ver mis pedidos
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
      <p className="text-gray-600 mb-8 text-lg">
        Tu pago fue confirmado.
        {ordenId && <span> Tu número de comprobante es el <strong>#{ordenId}</strong>.</span>}
      </p>

      <div className="flex flex-col sm:flex-row gap-4 justify-center">
        <Link
          href="/"
          className="bg-gray-100 text-gray-800 px-6 py-3 rounded-lg font-bold hover:bg-gray-200 transition-colors border border-gray-200 flex items-center justify-center"
        >
          Volver al Catálogo
        </Link>

        {ordenId && (
          <a
            href="#"
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => {
              e.preventDefault();
              abrirComprobante();
            }}
            className="bg-white text-green-700 border-2 border-green-600 px-6 py-3 rounded-lg font-bold hover:bg-green-50 transition-colors flex items-center justify-center gap-2 shadow-sm"
          >
            Descargar Comprobante
          </a>
        )}
      </div>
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
