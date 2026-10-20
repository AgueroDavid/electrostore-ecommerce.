'use client';

import { useEffect, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { useCart } from '@/context/CartContext';
import { API_URL } from '@/lib/config';

function PagoExitosoContent() {
  const searchParams = useSearchParams();
  
  // Mercado Pago envía external_reference; la nueva URL también recibe ?orden=ID
  const ordenId = searchParams.get('orden') ?? searchParams.get('external_reference');
  const status = searchParams.get('status');
  
  const { clearCart } = useCart();

  useEffect(() => {
    if (status === 'approved') {
      clearCart();
    }
  }, [status, clearCart]);

  const facturaUrl = ordenId ? `${API_URL}/api/ordenes/${ordenId}/factura` : "#";

  return (
    <div className="max-w-2xl mx-auto mt-16 p-8 bg-white rounded-2xl shadow-sm border border-gray-100 text-center">
      <div className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-6">
        <svg className="w-10 h-10 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
        </svg>
      </div>
      
      <h2 className="text-3xl font-extrabold text-gray-800 mb-4">¡Compra completada con éxito!</h2>
      <p className="text-gray-600 mb-8 text-lg">
        Tu pago ha sido procesado correctamente. 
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
            href={facturaUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="bg-white text-green-700 border-2 border-green-600 px-6 py-3 rounded-lg font-bold hover:bg-green-50 transition-colors flex items-center justify-center gap-2 shadow-sm"
          >
            📄 Descargar Comprobante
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