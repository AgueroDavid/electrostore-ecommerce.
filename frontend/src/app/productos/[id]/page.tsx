import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { API_URL, resolveImageUrl } from '@/lib/config';
import { formatoARS } from '@/lib/format';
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
    return { title: 'ElectroStore | Tienda de Tecnología' };
  }

  const { producto } = resultado;
  const precioARS = formatoARS(producto.precio);
  const title = `${producto.nombre} | ElectroStore`;
  const ogTitle = `${producto.nombre} — ${precioARS} | ElectroStore`;
  const resumenDesc = producto.descripcion?.trim()
    ? `${precioARS} · ${producto.descripcion.trim().slice(0, 140)}`
    : `Comprá ${producto.nombre} por ${precioARS} en ElectroStore.`;

  const primeraImagen =
    producto.imagenes && producto.imagenes.length > 0
      ? [...producto.imagenes].sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0))[0]?.url
      : producto.imagen_url;
  const imagenAbsoluta = primeraImagen ? resolveImageUrl(primeraImagen) : '';

  return {
    title,
    description: resumenDesc,
    openGraph: {
      title: ogTitle,
      description: resumenDesc,
      type: 'website',
      ...(imagenAbsoluta
        ? {
            images: [
              {
                url: imagenAbsoluta,
                alt: producto.nombre,
              },
            ],
          }
        : {}),
    },
    twitter: {
      card: 'summary_large_image',
      title: ogTitle,
      description: resumenDesc,
      ...(imagenAbsoluta ? { images: [imagenAbsoluta] } : {}),
    },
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
