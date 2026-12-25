'use client';

import { LEYENDA_CUOTAS_MP_ESTANDAR } from '@/lib/config';
import {
  calcularMontoCuota,
  formatearAlicuotaIva,
  formatoARS,
  normalizarMarcaVisible,
} from '@/lib/format';
import { useMpCuotasSinInteres } from '@/lib/useMpCuotasSinInteres';
import type { EspecificacionGrupo, Producto } from '@/types';

interface ProductTechSpecsProps {
  producto: Producto;
  ocultarTitulo?: boolean;
}

export default function ProductTechSpecs({
  producto,
  ocultarTitulo = false,
}: ProductTechSpecsProps) {
  const marcaVisible = normalizarMarcaVisible(producto.marca);
  const categoriaNombre = producto.categoria || 'General';
  const cuotas = useMpCuotasSinInteres();

  const disponibilidadTexto =
    producto.stock === 0
      ? 'Sin stock'
      : producto.stock === 1
        ? '¡Última unidad! (1 u.)'
        : producto.stock < 5
          ? `¡Últimas ${producto.stock} unidades!`
          : `Disponible (${producto.stock} u.)`;

  const textoCuotas =
    cuotas > 0
      ? `Hasta ${cuotas} cuotas sin interés de ${formatoARS(calcularMontoCuota(producto.precio, cuotas))}`
      : LEYENDA_CUOTAS_MP_ESTANDAR;

  const textoEntrega = producto.envio_gratis
    ? 'Envío gratis a domicilio (Andreani) / Retiro gratis en local'
    : 'Envío a domicilio (Andreani) / Retiro gratis en local';

  const gruposPersonalizados = (producto.especificaciones_tecnicas ?? []).filter(
    (g) => g.grupo.trim().length > 0 && Array.isArray(g.items) && g.items.length > 0
  );

  const gruposAMostrar: EspecificacionGrupo[] =
    gruposPersonalizados.length > 0
      ? gruposPersonalizados
      : [
          {
            grupo: 'Información general',
            items: [
              { clave: 'Marca', valor: marcaVisible },
              { clave: 'Categoría', valor: categoriaNombre },
              { clave: 'Disponibilidad', valor: disponibilidadTexto },
              { clave: cuotas > 0 ? 'Cuotas sin interés' : 'Financiación', valor: textoCuotas },
              { clave: 'Modalidades de entrega', valor: textoEntrega },
              { clave: 'IVA incluido', valor: formatearAlicuotaIva(producto.alicuota_iva) },
            ],
          },
        ];

  return (
    <div className="space-y-4">
      {/* Título superior izquierdo */}
      {!ocultarTitulo && (
        <h3 className="text-base sm:text-lg font-bold text-slate-900">
          Características Técnicas
        </h3>
      )}

      {/* Bloque centrado superior del artículo */}
      <div className="text-center py-2 space-y-0.5">
        <p className="text-sm font-semibold text-slate-700">{marcaVisible}</p>
        <p className="text-base sm:text-lg font-bold text-slate-900 leading-snug">
          {producto.nombre}
        </p>
        <p className="text-xs text-slate-400 font-medium">
          Artículo: #{producto.id}
        </p>
      </div>

      {/* Tabla agrupada por categoría técnica con zebra striping */}
      <div>
        {gruposAMostrar.map((grupo, idx) => (
          <div
            key={`${grupo.grupo}-${idx}`}
            className="border-t border-slate-200 py-3 grid grid-cols-1 md:grid-cols-[220px_1fr] gap-2 md:gap-6 items-start"
          >
            <h4 className="font-semibold text-slate-900 text-sm pt-1">
              {grupo.grupo}
            </h4>

            <div className="rounded-lg overflow-hidden border border-slate-100">
              {grupo.items.map((item, itemIdx) => (
                <div
                  key={`${item.clave}-${itemIdx}`}
                  className="grid grid-cols-2 gap-3 px-3 py-2 text-xs sm:text-sm odd:bg-slate-50 even:bg-white"
                >
                  <span className="text-slate-500">{item.clave}</span>
                  <span className="text-slate-900 font-medium">{item.valor}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
