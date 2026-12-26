'use client';

import { useEffect, useState } from 'react';
import { API_URL, MP_CUOTAS_SIN_INTERES } from '@/lib/config';
import { calcularMontoCuota, formatearCuotaSinInteres, formatoARS } from '@/lib/format';

export interface ConfigPagos {
  cuotas_disponibles: number[];
  max_cuotas_sin_interes_cuenta: number;
}

const DEFAULT_CUOTAS_DISPONIBLES = [1, 3, 6, 9, 12];

export const DEFAULT_CONFIG_PAGOS: ConfigPagos = {
  cuotas_disponibles: DEFAULT_CUOTAS_DISPONIBLES,
  max_cuotas_sin_interes_cuenta: MP_CUOTAS_SIN_INTERES,
};

let cachedConfigPagos: ConfigPagos | null = null;
let inflightConfigPagos: Promise<ConfigPagos> | null = null;

function normalizarConfigPagos(raw: unknown): ConfigPagos {
  if (!raw || typeof raw !== 'object') {
    return DEFAULT_CONFIG_PAGOS;
  }
  const obj = raw as {
    cuotas_disponibles?: unknown;
    max_cuotas_sin_interes_cuenta?: unknown;
  };
  const planesRaw = Array.isArray(obj.cuotas_disponibles)
    ? obj.cuotas_disponibles
        .map((v) => Number(v))
        .filter((v) => Number.isInteger(v) && v >= 1)
    : DEFAULT_CUOTAS_DISPONIBLES;
  const planesUnicos = Array.from(new Set([1, ...planesRaw])).sort((a, b) => a - b);
  const cuotas_disponibles =
    planesUnicos.length > 0 ? planesUnicos : [...DEFAULT_CUOTAS_DISPONIBLES];

  const maxSiRaw = Number(obj.max_cuotas_sin_interes_cuenta);
  const max_cuotas_sin_interes_cuenta =
    Number.isInteger(maxSiRaw) && maxSiRaw > 1
      ? maxSiRaw
      : 0;

  return {
    cuotas_disponibles,
    max_cuotas_sin_interes_cuenta,
  };
}

async function fetchConfigPagos(): Promise<ConfigPagos> {
  if (cachedConfigPagos !== null) {
    return cachedConfigPagos;
  }
  if (!inflightConfigPagos) {
    inflightConfigPagos = fetch(`${API_URL}/api/config/pagos`, { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        const normalizada = normalizarConfigPagos(data);
        cachedConfigPagos = normalizada;
        return normalizada;
      })
      .catch(() => DEFAULT_CONFIG_PAGOS)
      .finally(() => {
        inflightConfigPagos = null;
      });
  }
  return inflightConfigPagos;
}

/**
 * Obtiene la configuración real de cuotas disponibles y cuotas sin interés
 * de la cuenta de Mercado Pago vía GET /api/config/pagos (cacheada en cliente).
 */
export function useConfigPagos(): ConfigPagos {
  const [config, setConfig] = useState<ConfigPagos>(
    () => cachedConfigPagos ?? DEFAULT_CONFIG_PAGOS
  );

  useEffect(() => {
    let cancelado = false;
    fetchConfigPagos().then((data) => {
      if (!cancelado) {
        setConfig(data);
      }
    });
    return () => {
      cancelado = true;
    };
  }, []);

  return config;
}

export interface ProductoCuotasInput {
  max_cuotas?: number | null;
  cuotas_sin_interes?: number | null;
}

/**
 * Resuelve el máximo de cuotas efectivas de un producto acotado a los planes
 * realmente aceptados por la cuenta de Mercado Pago (idéntico al backend).
 */
export function resolverCuotasEfectivasProducto(
  producto: ProductoCuotasInput,
  cuotasDisponibles: readonly number[]
): number {
  const disponibles = Array.from(
    new Set(cuotasDisponibles.filter((c) => Number.isInteger(c) && c >= 1))
  ).sort((a, b) => a - b);
  const planes = disponibles.length > 0 ? disponibles : [1];
  const maxDisp = planes[planes.length - 1];

  if (producto.max_cuotas !== undefined && producto.max_cuotas !== null) {
    const objetivo = Math.floor(Number(producto.max_cuotas));
    if (planes.includes(objetivo)) return objetivo;
    const menores = planes.filter((c) => c <= objetivo);
    return menores.length > 0 ? menores[menores.length - 1] : planes[0];
  }

  const cuotasLegacy = Math.floor(Number(producto.cuotas_sin_interes ?? 0));
  if (cuotasLegacy > 0) {
    const menores = planes.filter((c) => c <= cuotasLegacy);
    return menores.length > 0 ? menores[menores.length - 1] : planes[0];
  }

  return maxDisp;
}

export function resolverCuotasSinInteresEfectivas(
  cuotasProducto: number,
  maxCuotasSinInteresCuenta: number
): number {
  if (maxCuotasSinInteresCuenta <= 1 || cuotasProducto <= 1) {
    return 0;
  }
  return Math.min(cuotasProducto, maxCuotasSinInteresCuenta);
}

export type TipoLeyendaCuotas = 'sin_interes' | 'con_interes' | 'un_pago';

export interface ResumenCuotasProducto {
  tipo: TipoLeyendaCuotas;
  cuotasProducto: number;
  cuotasSinInteresEfectivas: number;
  textoCorto: string;
  textoLargo: string;
}

export function obtenerResumenCuotasProducto(
  precio: number,
  producto: ProductoCuotasInput,
  configPagos: ConfigPagos
): ResumenCuotasProducto {
  const cuotasProducto = resolverCuotasEfectivasProducto(
    producto,
    configPagos.cuotas_disponibles
  );
  const cuotasSinInteresEfectivas = resolverCuotasSinInteresEfectivas(
    cuotasProducto,
    configPagos.max_cuotas_sin_interes_cuenta
  );

  if (cuotasSinInteresEfectivas > 1) {
    return {
      tipo: 'sin_interes',
      cuotasProducto,
      cuotasSinInteresEfectivas,
      textoCorto: formatearCuotaSinInteres(precio, cuotasSinInteresEfectivas),
      textoLargo: `Hasta ${cuotasSinInteresEfectivas} cuotas sin interés de ${formatoARS(
        calcularMontoCuota(precio, cuotasSinInteresEfectivas)
      )}`,
    };
  }

  if (cuotasProducto <= 1) {
    return {
      tipo: 'un_pago',
      cuotasProducto: 1,
      cuotasSinInteresEfectivas: 0,
      textoCorto: 'Solo 1 pago',
      textoLargo: 'Solo 1 pago',
    };
  }

  return {
    tipo: 'con_interes',
    cuotasProducto,
    cuotasSinInteresEfectivas: 0,
    textoCorto: `Hasta ${cuotasProducto} cuotas con tarjeta`,
    textoLargo: `Hasta ${cuotasProducto} cuotas con tarjeta`,
  };
}
