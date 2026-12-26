'use client';
import { createContext, useCallback, useContext, useMemo, useState, ReactNode } from 'react';

export interface Producto {
  id: number;
  nombre: string;
  precio: number;
  cantidad?: number;
  stock?: number;
  alicuota_iva?: number;
  envio_gratis?: boolean;
  max_cuotas?: number | null;
  cuotas_sin_interes?: number;
}
export interface AddToCartOptions {
  openCart?: boolean;
}
interface CartContextType {
  cart: Producto[];
  addToCart: (p: Producto, cantidad?: number, options?: AddToCartOptions) => void;
  decreaseQuantity: (id: number) => void;
  removeFromCart: (id: number) => void;
  clearCart: () => void;
  isCartOpen: boolean;
  setIsCartOpen: (v: boolean) => void;
}

const CartContext = createContext<CartContextType | undefined>(undefined);

export function CartProvider({ children }: { children: ReactNode }) {
  const [cart, setCart] = useState<Producto[]>([]);
  const [isCartOpen, setIsCartOpen] = useState(false);

  const addToCart = useCallback(
    (producto: Producto, cantidad = 1, options?: AddToCartOptions) => {
      const unidades = Math.max(1, Math.floor(cantidad));
      const abrirCarrito = options?.openCart ?? true;

      setCart((prev) => {
        const existe = prev.find((p) => p.id === producto.id);
        const stock = producto.stock ?? 10;
        if (stock <= 0) return prev;
        if (existe) {
          const actual = existe.cantidad || 1;
          const nuevaCantidad = Math.min(stock, actual + unidades);
          if (nuevaCantidad === actual) return prev;
          return prev.map((p) =>
            p.id === producto.id
              ? {
                  ...p,
                  stock,
                  alicuota_iva: producto.alicuota_iva ?? p.alicuota_iva,
                  envio_gratis: producto.envio_gratis ?? p.envio_gratis,
                  max_cuotas: producto.max_cuotas !== undefined ? producto.max_cuotas : p.max_cuotas,
                  cuotas_sin_interes: producto.cuotas_sin_interes ?? p.cuotas_sin_interes,
                  cantidad: nuevaCantidad,
                }
              : p
          );
        }
        return [...prev, { ...producto, stock, cantidad: Math.min(stock, unidades) }];
      });

      if (abrirCarrito) {
        setIsCartOpen(true);
      }
    },
    []
  );

  const decreaseQuantity = useCallback((id: number) => {
    setCart((prev) => {
      const existe = prev.find(p => p.id === id);
      if (existe && (existe.cantidad || 1) > 1) return prev.map(p => p.id === id ? { ...p, cantidad: (p.cantidad || 1) - 1 } : p);
      return prev.filter(p => p.id !== id);
    });
  }, []);

  const removeFromCart = useCallback((id: number) => {
    setCart(prev => prev.filter(p => p.id !== id));
  }, []);

  const clearCart = useCallback(() => setCart([]), []);
  const handleSetCartOpen = useCallback((value: boolean) => setIsCartOpen(value), []);

  const contextValue = useMemo(() => ({
    cart,
    addToCart,
    decreaseQuantity,
    removeFromCart,
    clearCart,
    isCartOpen,
    setIsCartOpen: handleSetCartOpen,
  }), [cart, addToCart, decreaseQuantity, removeFromCart, clearCart, isCartOpen, handleSetCartOpen]);

  return (
    <CartContext.Provider value={contextValue}>
      {children}
    </CartContext.Provider>
  );
}
export const useCart = () => { const context = useContext(CartContext); if (!context) throw new Error('error'); return context; };