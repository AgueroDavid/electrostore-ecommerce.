import { Fragment } from 'react';

type OrderStepperProps = {
  estadoPago: string | null | undefined;
  estadoEnvio: string | null | undefined;
};

const PASOS = ['Confirmado', 'Preparando', 'En Camino', 'Entregado'];

const ESTADOS_PAGADOS = ['pagado', 'enviado', 'entregado'];

function getPasoActivo(estadoPago: string | null | undefined, estadoEnvio: string | null | undefined): number {
  if (!estadoPago || !ESTADOS_PAGADOS.includes(estadoPago.toLowerCase())) return -1;

  const envio = (estadoEnvio ?? '').toLowerCase();
  if (envio.includes('entregado')) return 3;
  if (envio.includes('enviado')) return 2;
  if (envio.includes('preparando') || envio.includes('listo')) return 1;

  const pago = estadoPago.toLowerCase();
  if (pago.includes('entregado')) return 3;
  if (pago.includes('enviado')) return 2;

  return 0;
}

export default function OrderStepper({ estadoPago, estadoEnvio }: OrderStepperProps) {
  const pasoActivo = getPasoActivo(estadoPago, estadoEnvio);

  return (
    <div className="flex items-center min-w-[260px] py-1">
      {PASOS.map((paso, index) => {
        const completado = index < pasoActivo;
        const actual = index === pasoActivo;
        const futuro = index > pasoActivo;

        const circulo = completado
          ? 'bg-emerald-500 text-white border-2 border-emerald-500'
          : actual
            ? 'bg-white text-emerald-600 border-2 border-emerald-500'
            : 'bg-gray-100 text-gray-400 border-2 border-gray-200';

        const etiqueta = futuro ? 'text-gray-300' : 'text-emerald-700 font-semibold';

        return (
          <Fragment key={paso}>
            <div className="flex flex-col items-center gap-1 w-16 shrink-0">
              <div
                className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold ${circulo}`}
              >
                {completado ? (
                  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
                  </svg>
                ) : (
                  index + 1
                )}
              </div>
              <span className={`text-[10px] leading-none whitespace-nowrap ${etiqueta}`}>{paso}</span>
            </div>
            {index < PASOS.length - 1 && (
              <div
                className={`flex-1 h-0.5 rounded-full mx-1 ${index < pasoActivo ? 'bg-emerald-500' : 'bg-gray-200'}`}
              />
            )}
          </Fragment>
        );
      })}
    </div>
  );
}
