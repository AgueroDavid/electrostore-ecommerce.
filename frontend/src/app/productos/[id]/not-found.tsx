import Link from 'next/link';

export default function ProductoNotFound() {
  return (
    <div className="max-w-2xl mx-auto px-4 py-16">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-8 sm:p-10 text-center space-y-5">
        <div className="w-16 h-16 mx-auto rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-500">
          <svg className="w-8 h-8" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.8}
              d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"
            />
          </svg>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-bold uppercase tracking-widest text-blue-600">Error 404</p>
          <h1 className="text-2xl sm:text-3xl font-bold text-slate-900">
            Producto no encontrado
          </h1>
          <p className="text-sm text-slate-600 max-w-md mx-auto">
            Este producto no está disponible o fue retirado del catálogo. Podés explorar el resto de nuestras opciones en la tienda.
          </p>
        </div>

        <div className="pt-2">
          <Link
            href="/"
            className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl bg-blue-600 text-white font-semibold text-sm hover:bg-blue-700 transition-colors"
          >
            Explorar el catálogo
          </Link>
        </div>
      </div>
    </div>
  );
}
