export interface Categoria {
  id: number;
  nombre: string;
  orden?: number;
}

export interface ImagenProducto {
  id: number;
  url: string;
  orden: number;
}

export interface Producto {
  id: number;
  nombre: string;
  precio: number;
  stock: number;
  activo: boolean;
  categoria: string;
  categoria_id: number | null;
  descripcion: string | null;
  imagenes?: ImagenProducto[];
}

export interface ItemOrden {
  producto_id: number;
  cantidad: number;
  precio_unitario: number;
  producto?: {
    nombre: string;
  };
}

export interface Orden {
  id: number;
  total: number;
  fecha_creacion: string;
  items: ItemOrden[];
  tipo_envio: string;
  costo_envio: number;
  direccion_envio: string | null;
  estado: string;
  estado_envio: string;
  cliente?: {
    nombre?: string;
    email?: string;
    telefono?: string;
  };
}