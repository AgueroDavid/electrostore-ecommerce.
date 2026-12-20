import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { API_URL } from '@/lib/config';
import type { Producto } from '@/types';
import ProductoDetalle from '@/components/ProductoDetalle';
import ProductErrorState from '@/components/pdp/ProductErrorState';

type FetchProductoResult =
  | { status: 'ok'; producto: Producto }
  | { status: 'not_found' }
  | { status: 'error' };

async function getProducto(id: string): Promise<FetchProductoResult> {
  if (!/^\d+$/.test(id)) {
    return { status: 'not_found' };
  }

  try {
    const res = await fetch(`${API_URL}/api/productos/${id}`, {
      cache: 'no-store',
    });
    if (res.status === 404) {
      return { status: 'not_found' };
    }
    if (!res.ok) {
      return { status: 'error' };
    }
    const producto: Producto = await res.json();
    return { status: 'ok', producto };
  } catch {
    return { status: 'error' };
  }
}

interface PageProps {
  params: Promise<{ id: string }>;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { id } = await params;
  const resultado = await getProducto(id);
  if (resultado.status === 'not_found') {
    return { title: 'Producto no encontrado | ElectroStore' };
  }
  if (resultado.status === 'error') {
    return { title: 'Error al cargar producto | ElectroStore' };
  }
  const { producto } = resultado;
  return {
    title: `${producto.nombre} | ElectroStore`,
    description: producto.descripcion
      ? producto.descripcion.slice(0, 160)
      : `Comprá ${producto.nombre} al mejor precio en ElectroStore.`,
  };
}

export default async function ProductoPage({ params }: PageProps) {
  const { id } = await params;
  const resultado = await getProducto(id);

  if (resultado.status === 'not_found') {
    notFound();
  }

  if (resultado.status === 'error') {
    return <ProductErrorState />;
  }

  return <ProductoDetalle producto={resultado.producto} />;
}
