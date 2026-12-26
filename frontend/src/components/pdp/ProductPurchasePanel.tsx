'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import { useCart } from '@/context/CartContext';
import FavoriteButton from '@/components/FavoriteButton';
import ProductShippingEstimator from '@/components/pdp/ProductShippingEstimator';
import { calcularPrecioSinImpuestos, formatoARS } from '@/lib/format';
import { obtenerResumenCuotasProducto, useConfigPagos } from '@/lib/useConfigPagos';
import type { Producto } from '@/types';

interface ProductPurchasePanelProps {
  producto: Producto;
}

export default function ProductPurchasePanel({ producto }: ProductPurchasePanelProps) {
  const router = useRouter();
  const { cart, addToCart } = useCart();
  const configPagos = useConfigPagos();
  const resumenCuotas = obtenerResumenCuotasProducto(
    producto.precio,
    producto,
    configPagos
  );

  const itemEnCarrito = cart.find((item) => item.id === producto.id);
  const cantidadEnCarrito = itemEnCarrito?.cantidad ?? 0;
  const stockTotal = Math.max(0, producto.stock ?? 0);
  const stockRestante = Math.max(0, stockTotal - cantidadEnCarrito);

  const [cantidad, setCantidad] = useState<number>(1);
  const [recienAgregado, setRecienAgregado] = useState(false);

  // Mantener cantidad siempre acotada a [1, stockRestante] cuando cambia el carrito
  const cantidadEfectiva = stockRestante > 0 ? Math.min(Math.max(1, cantidad), stockRestante) : 1;

  useEffect(() => {
    if (!recienAgregado) return;
    const timer = window.setTimeout(() => setRecienAgregado(false), 1500);
    return () => window.clearTimeout(timer);
  }, [recienAgregado]);

  const sinStock = stockTotal === 0;
  const esStockBajo = stockTotal > 0 && stockTotal < 5;
  const topeEnCarrito = !sinStock && stockRestante === 0;
  const alicuotaIva = producto.alicuota_iva ?? 21;
  const precioSinImpuestos =
    producto.precio_sin_impuestos ??
    calcularPrecioSinImpuestos(producto.precio, alicuotaIva);

  const handleDisminuir = () => {
    setCantidad((prev) => Math.max(1, Math.min(prev, stockRestante) - 1));
  };

  const handleAumentar = () => {
    if (cantidadEfectiva >= stockRestante) {
      toast.warning(`Solo quedan ${stockRestante} unidades disponibles para agregar.`);
      return;
    }
    setCantidad(cantidadEfectiva + 1);
  };

  const handleAgregarCarrito = () => {
    if (sinStock) return;
    if (stockRestante === 0) {
      toast.warning(`Ya tenés el máximo disponible (${stockTotal} u.) en tu carrito.`);
      return;
    }
    addToCart(
      {
        id: producto.id,
        nombre: producto.nombre,
        precio: producto.precio,
        stock: stockTotal,
        alicuota_iva: alicuotaIva,
        envio_gratis: Boolean(producto.envio_gratis),
        max_cuotas: producto.max_cuotas ?? null,
        cuotas_sin_interes: producto.cuotas_sin_interes ?? 0,
      },
      cantidadEfectiva,
      { openCart: true }
    );
    setRecienAgregado(true);
    setCantidad(1);
    toast.success(`Agregaste ${cantidadEfectiva}x ${producto.nombre} al carrito`);
  };

  const handleComprarAhora = () => {
    if (sinStock) return;
    if (stockRestante > 0) {
      addToCart(
        {
          id: producto.id,
          nombre: producto.nombre,
          precio: producto.precio,
          stock: stockTotal,
          alicuota_iva: alicuotaIva,
          envio_gratis: Boolean(producto.envio_gratis),
          max_cuotas: producto.max_cuotas ?? null,
          cuotas_sin_interes: producto.cuotas_sin_interes ?? 0,
        },
        cantidadEfectiva,
        { openCart: false }
      );
    }
    router.push('/checkout');
  };

  const stockBadge = sinStock
    ? {
        clases: 'bg-red-50 text-red-700 border-red-200',
        punto: 'bg-red-500',
        titulo: 'Sin stock',
        detalle: 'Producto temporalmente agotado',
      }
    : esStockBajo
      ? {
          clases: 'bg-amber-50 text-amber-800 border-amber-200',
          punto: 'bg-amber-500',
          titulo:
            stockTotal === 1
              ? '¡Última unidad!'
              : `¡Últimas ${stockTotal} unidades!`,
          detalle: 'Stock limitado',
        }
      : {
          clases: 'bg-emerald-50 text-emerald-800 border-emerald-200',
          punto: 'bg-emerald-500',
          titulo: 'Disponible',
          detalle: `${stockTotal} unidades disponibles`,
        };

  return (
    <>
      <aside className="lg:sticky lg:top-20 self-start bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-3.5">
        {/* 1. Categoría, botón favorito y título */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-block px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase tracking-wider text-blue-700 bg-blue-50 border border-blue-100">
              {producto.categoria || 'General'}
            </span>
            <FavoriteButton
              productId={producto.id}
              productName={producto.nombre}
              size="md"
            />
          </div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 leading-snug">
            {producto.nombre}
          </h1>
        </div>

        {/* 2. Bloque de precio y cuotas sin interés */}
        <div className="space-y-1">
          <p className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight tabular-nums">
            {formatoARS(producto.precio)}
          </p>
          <p className="text-[11px] text-slate-400 tabular-nums">
            {alicuotaIva === 0
              ? 'Exento de impuestos nacionales'
              : `Precio sin Impuestos Nacionales: ${formatoARS(precioSinImpuestos)}`}
          </p>
          <p
            className={
              resumenCuotas.tipo === 'sin_interes'
                ? 'text-sm font-semibold text-blue-700 tabular-nums'
                : 'text-xs font-medium text-slate-600'
            }
          >
            {resumenCuotas.textoLargo}
          </p>
          {!sinStock && !topeEnCarrito && cantidadEfectiva > 1 && (
            <p className="text-sm text-slate-500 font-medium tabular-nums">
              Subtotal por {cantidadEfectiva} unidades:{' '}
              <strong className="text-slate-800">
                {formatoARS(producto.precio * cantidadEfectiva)}
              </strong>
            </p>
          )}
        </div>

        {/* 3. Bloque de medios de pago (Mercado Pago) */}
        <div className="flex items-start gap-3 rounded-xl border border-sky-100 bg-sky-50/70 px-3.5 py-3">
          <svg
            className="w-5 h-5 text-[#009EE3] shrink-0 mt-0.5"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
            />
          </svg>
          <div className="text-xs leading-relaxed">
            <p className="font-semibold text-slate-900">
              Pagá de forma segura con <span className="text-[#007eb5]">Mercado Pago</span>
            </p>
            <p className="text-slate-600">
              Tarjetas de crédito, débito y dinero en cuenta con protección al comprador.
            </p>
          </div>
        </div>

        {/* 4. Badge dinámico de stock (RN-01 / RN-02) */}
        <div className="space-y-1.5">
          <div
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-semibold ${stockBadge.clases}`}
          >
            <span className={`w-2 h-2 rounded-full ${stockBadge.punto}`} aria-hidden="true" />
            <span>{stockBadge.titulo}</span>
            <span className="font-normal opacity-90">· {stockBadge.detalle}</span>
          </div>
          {cantidadEnCarrito > 0 && (
            <p className="text-xs text-slate-500">
              Ya tenés <strong className="text-slate-700">{cantidadEnCarrito}</strong>{' '}
              {cantidadEnCarrito === 1 ? 'unidad' : 'unidades'} de este producto en tu carrito.
            </p>
          )}
        </div>

        {/* 5. Selector de cantidad + CTAs principales */}
        <div className="space-y-3 pt-1">
          <div className="flex items-center justify-between gap-3">
            <span className="text-sm font-semibold text-slate-700">Cantidad</span>
            <div className="inline-flex items-center rounded-xl border border-slate-300 bg-white overflow-hidden">
              <button
                type="button"
                onClick={handleDisminuir}
                disabled={sinStock || topeEnCarrito || cantidadEfectiva <= 1}
                aria-label="Disminuir cantidad"
                className="w-10 h-10 flex items-center justify-center text-slate-700 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors font-bold text-lg"
              >
                −
              </button>
              <span
                aria-live="polite"
                className="w-12 text-center text-sm font-bold text-slate-900 tabular-nums select-none"
              >
                {sinStock || topeEnCarrito ? 0 : cantidadEfectiva}
              </span>
              <button
                type="button"
                onClick={handleAumentar}
                disabled={sinStock || topeEnCarrito || cantidadEfectiva >= stockRestante}
                aria-label="Aumentar cantidad"
                className="w-10 h-10 flex items-center justify-center text-slate-700 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors font-bold text-lg"
              >
                +
              </button>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            {/* CTA Primario: Agregar al carrito (Azul primario ElectroStore) */}
            <button
              type="button"
              disabled={sinStock || topeEnCarrito}
              onClick={handleAgregarCarrito}
              className={`w-full py-2.5 px-4 rounded-xl font-bold text-sm transition-all flex items-center justify-center gap-2 ${
                sinStock || topeEnCarrito
                  ? 'bg-slate-200 text-slate-500 cursor-not-allowed'
                  : recienAgregado
                    ? 'bg-emerald-600 text-white shadow-sm'
                    : 'bg-blue-600 text-white hover:bg-blue-700 shadow-sm hover:shadow-md active:scale-[0.99]'
              }`}
            >
              {sinStock ? (
                'Sin stock'
              ) : topeEnCarrito ? (
                'Máximo disponible en carrito'
              ) : recienAgregado ? (
                <>
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
                  </svg>
                  ¡Agregado al carrito!
                </>
              ) : (
                <>
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M3 3h2l.4 2M7 13h10l4-8H5.4M7 13L5.4 5M7 13l-2.293 2.293c-.63.63-.184 1.707.707 1.707H17m0 0a2 2 0 100 4 2 2 0 000-4zm-8 2a2 2 0 11-4 0 2 2 0 014 0z"
                    />
                  </svg>
                  Agregar al carrito
                </>
              )}
            </button>

            {/* CTA Secundario: Comprar ahora (Navy oscuro ElectroStore) */}
            <button
              type="button"
              disabled={sinStock}
              onClick={handleComprarAhora}
              className={`w-full py-2.5 px-4 rounded-xl font-bold text-sm border-2 transition-all ${
                sinStock
                  ? 'bg-slate-50 text-slate-400 border-slate-200 cursor-not-allowed'
                  : 'bg-white text-slate-900 border-slate-900 hover:bg-slate-900 hover:text-white active:scale-[0.99]'
              }`}
            >
              {sinStock
                ? 'No disponible'
                : topeEnCarrito
                  ? 'Finalizar compra en checkout'
                  : 'Comprar ahora'}
            </button>
          </div>
        </div>

        {/* 6. Mini-estimador de envío */}
        <ProductShippingEstimator
          valorDeclarado={producto.precio * cantidadEfectiva}
          envioGratis={Boolean(producto.envio_gratis)}
        />

        {/* 7. Trust badges */}
        <ul className="pt-2 border-t border-slate-100 space-y-2 text-xs text-slate-600">
          <li className="flex items-center gap-2.5">
            <svg className="w-4 h-4 text-emerald-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
            </svg>
            <span>Compra protegida y procesada con Mercado Pago</span>
          </li>
          <li className="flex items-center gap-2.5">
            <svg className="w-4 h-4 text-blue-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4" />
            </svg>
            <span>Envíos a todo el país con Andreani o retiro gratis en local</span>
          </li>
          <li className="flex items-center gap-2.5">
            <svg className="w-4 h-4 text-slate-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
            <span>Comprobante de compra descargable en PDF al confirmar pago</span>
          </li>
        </ul>
      </aside>

      {/* Barra fija inferior de compra en mobile / tablet (< 1024px) */}
      <div className="fixed bottom-0 inset-x-0 z-30 lg:hidden bg-white/95 backdrop-blur border-t border-slate-200 px-4 py-3 shadow-[0_-4px_20px_rgba(15,23,42,0.08)]">
        <div className="max-w-3xl mx-auto flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-lg font-extrabold text-slate-900 leading-none tabular-nums">
              {formatoARS(producto.precio * (sinStock || topeEnCarrito ? 1 : cantidadEfectiva))}
            </p>
            <p className="text-[11px] font-medium text-slate-500 mt-1 truncate">
              {sinStock
                ? 'Sin stock'
                : topeEnCarrito
                  ? 'Máximo en carrito'
                  : cantidadEfectiva > 1
                    ? `${cantidadEfectiva} unidades · ${stockBadge.titulo}`
                    : stockBadge.titulo}
            </p>
          </div>

          <button
            type="button"
            disabled={sinStock}
            onClick={topeEnCarrito ? handleComprarAhora : handleAgregarCarrito}
            className={`px-5 py-3 rounded-xl font-bold text-sm transition-colors shrink-0 ${
              sinStock
                ? 'bg-slate-200 text-slate-500 cursor-not-allowed'
                : recienAgregado
                  ? 'bg-emerald-600 text-white'
                  : 'bg-blue-600 text-white hover:bg-blue-700'
            }`}
          >
            {sinStock
              ? 'Sin stock'
              : topeEnCarrito
                ? 'Ir al checkout'
                : recienAgregado
                  ? '✓ ¡Agregado!'
                  : 'Agregar al carrito'}
          </button>
        </div>
      </div>
    </>
  );
}
