export default function ProductDetailSkeleton() {
  return (
    <div
      className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-5 lg:py-7 pb-24 lg:pb-10 animate-pulse"
      aria-busy="true"
      aria-label="Cargando detalle del producto"
    >
      {/* Breadcrumbs */}
      <div className="flex items-center gap-2 mb-6">
        <div className="h-4 w-14 bg-slate-200 rounded" />
        <div className="h-4 w-3 bg-slate-200 rounded" />
        <div className="h-4 w-24 bg-slate-200 rounded" />
        <div className="h-4 w-3 bg-slate-200 rounded" />
        <div className="h-4 w-44 bg-slate-200 rounded" />
      </div>

      {/* Hero 12 columnas */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Galería izquierda (7 cols) */}
        <div className="lg:col-span-7 flex flex-col-reverse lg:flex-row gap-4">
          <div className="flex lg:flex-col gap-2 lg:w-16 shrink-0">
            {[0, 1, 2, 3].map((i) => (
              <div
                key={i}
                className="w-14 h-14 lg:w-16 lg:h-16 rounded-xl bg-slate-200 shrink-0"
              />
            ))}
          </div>
          <div className="flex-1 aspect-square max-h-[400px] bg-white rounded-2xl border border-slate-200 p-5">
            <div className="w-full h-full bg-slate-100 rounded-xl" />
          </div>
        </div>

        {/* Panel de compra derecha (5 cols) */}
        <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200 p-5 space-y-3.5">
          <div className="space-y-3">
            <div className="h-5 w-24 bg-slate-200 rounded-full" />
            <div className="h-8 w-5/6 bg-slate-200 rounded-lg" />
            <div className="h-8 w-2/3 bg-slate-200 rounded-lg" />
          </div>
          <div className="h-10 w-44 bg-slate-200 rounded-lg" />
          <div className="h-16 w-full bg-slate-100 rounded-xl" />
          <div className="h-8 w-52 bg-slate-200 rounded-lg" />
          <div className="flex items-center justify-between">
            <div className="h-5 w-20 bg-slate-200 rounded" />
            <div className="h-10 w-32 bg-slate-200 rounded-xl" />
          </div>
          <div className="space-y-2.5">
            <div className="h-12 w-full bg-slate-200 rounded-xl" />
            <div className="h-12 w-full bg-slate-100 rounded-xl" />
          </div>
          <div className="h-24 w-full bg-slate-100 rounded-xl" />
        </div>
      </div>

      {/* Descripción */}
      <div className="mt-10 bg-white rounded-2xl border border-slate-200 p-6 lg:p-8 space-y-4">
        <div className="h-6 w-48 bg-slate-200 rounded" />
        <div className="space-y-2">
          <div className="h-4 w-full bg-slate-100 rounded" />
          <div className="h-4 w-11/12 bg-slate-100 rounded" />
          <div className="h-4 w-4/5 bg-slate-100 rounded" />
        </div>
      </div>

      {/* Relacionados */}
      <div className="mt-12 space-y-5">
        <div className="h-7 w-56 bg-slate-200 rounded-lg" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3">
              <div className="aspect-square w-full bg-slate-100 rounded-xl" />
              <div className="h-3 w-20 bg-slate-200 rounded" />
              <div className="h-4 w-full bg-slate-200 rounded" />
              <div className="h-6 w-28 bg-slate-200 rounded" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
