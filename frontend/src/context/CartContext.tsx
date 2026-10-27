'use client';
import { createContext, useCallback, useContext, useMemo, useState, ReactNode } from 'react';

export interface Producto { id: number; nombre: string; precio: number; cantidad?: number; stock?: number; }
interface CartContextType {
  cart: Producto[];
  addToCart: (p: Producto) => void;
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

  const addToCart = useCallback((producto: Producto) => {
    setCart((prev) => {
      const existe = prev.find(p => p.id === producto.id);
      const stock = producto.stock ?? 10;
      if (existe) {
        const nuevaCantidad = (existe.cantidad || 1) + 1;
        if (nuevaCantidad > stock) return prev;
        return prev.map(p => p.id === producto.id ? { ...p, cantidad: nuevaCantidad } : p);
      }
      if (stock === 0) return prev;
      return [...prev, { ...producto, cantidad: 1 }];
    });
    setIsCartOpen(true);
  }, []);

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