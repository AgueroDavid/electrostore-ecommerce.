import { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { API_URL } from '@/lib/config';
import type { Producto } from '@/types';
import ProductoDetalle from '@/components/ProductoDetalle';

async function getProducto(id: string): Promise<Producto | null> {
  try {
    const res = await fetch(`${API_URL}/api/productos/${id}`, {
      next: { revalidate: 60 },
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

interface PageProps {
  params: Promise<{ id: string }>;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { id } = await params;
  const producto = await getProducto(id);
  if (!producto) return { title: 'Producto no encontrado' };
  return {
    title: `${producto.nombre} | ElectroStore`,
    description: producto.descripcion ? producto.descripcion.slice(0, 160) : `Compra ${producto.nombre} al mejor precio`,
  };
}

export default async function ProductoPage({ params }: PageProps) {
  const { id } = await params;
  const producto = await getProducto(id);

  if (!producto) notFound();

  return <ProductoDetalle producto={producto} />;
}