'use client';

import { useEffect, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCart } from '@/context/CartContext';

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1.nip.io:8000";

function PagoExitosoContent() {
  const searchParams = useSearchParams();
  
  // Mercado Pago envía el ID de nuestra orden en el parámetro "external_reference"
  const ordenId = searchParams.get('external_reference');
  const status = searchParams.get('status');
  
  const { clearCart } = useCart();

  useEffect(() => {
    // Si Mercado Pago nos confirma que fue aprobado, vaciamos el carrito
    if (status === 'approved') {
      clearCart();
    }
  }, [status, clearCart]);

  // Armamos el link directo a la ruta de FastAPI que genera el PDF
  const facturaUrl = ordenId ? `${API_URL}/api/ordenes/${ordenId}/factura` : "#";

  return (
    <div className="max-w-2xl mx-auto mt-16 p-8 bg-white rounded-2xl shadow-sm border border-gray-100 text-center">
      {/* Ícono de Check Verde */}
      <div className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-6">
        <svg className="w-10 h-10 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
        </svg>
      </div>
      
      <h2 className="text-3xl font-extrabold text-gray-800 mb-4">¡Compra completada con éxito!</h2>
      <p className="text-gray-600 mb-8 text-lg">
        Tu pago ha sido procesado correctamente. 
        {ordenId && <span> Tu número de comprobante es el <strong>#{ordenId}</strong>.</span>}
      </p>

      <div className="flex flex-col sm:flex-row gap-4 justify-center">
        {/* Botón de Descarga del PDF */}
        {ordenId ? (
          <a 
            href={facturaUrl}
            className="bg-green-700 text-white px-6 py-3 rounded-lg font-bold hover:bg-green-800 transition-colors flex items-center justify-center gap-2 shadow-md"
          >
            <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
            Descargar Factura PDF
          </a>
        ) : null}
        
        {/* Botón tradicional para volver al catálogo sin fallos */}
        <a 
          href="/"
          className="bg-gray-100 text-gray-800 px-6 py-3 rounded-lg font-bold hover:bg-gray-200 transition-colors border border-gray-200 flex items-center justify-center"
        >
          Volver al Catálogo
        </a>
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