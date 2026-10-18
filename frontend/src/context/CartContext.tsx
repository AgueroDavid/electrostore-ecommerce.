'use client';
import { createContext, useContext, useState, ReactNode } from 'react';
import { toast } from 'sonner';

interface CartItem { id: number; nombre: string; precio: number; cantidad?: number; stock?: number; }
interface CartContextType {
  cart: CartItem[];
  addToCart: (p: CartItem) => void;
  decreaseQuantity: (id: number) => void;
  removeFromCart: (id: number) => void;
  clearCart: () => void;
  isCartOpen: boolean;
  setIsCartOpen: (v: boolean) => void;
}

const CartContext = createContext<CartContextType | undefined>(undefined);

export function CartProvider({ children }: { children: ReactNode }) {
  const [cart, setCart] = useState<CartItem[]>([]);
  const [isCartOpen, setIsCartOpen] = useState(false);

  const addToCart = (producto: CartItem) => {
    const stockDisponible = producto.stock ?? 10;
    const enCarrito = cart.find(p => p.id === producto.id);
    const cantidadActual = enCarrito?.cantidad ?? 0;

    if (stockDisponible === 0 || cantidadActual + 1 > stockDisponible) {
      toast.error('No hay suficiente stock disponible');
      return;
    }

    setCart((prev) => {
      const existe = prev.find(p => p.id === producto.id);
      if (existe) {
        return prev.map(p => p.id === producto.id ? { ...p, cantidad: (p.cantidad || 1) + 1 } : p);
      }
      return [...prev, { ...producto, cantidad: 1 }];
    });

    toast.success('Producto agregado al carrito');
    setIsCartOpen(true);
  };

  const decreaseQuantity = (id: number) => {
    setCart((prev) => {
      const existe = prev.find(p => p.id === id);
      if (existe && (existe.cantidad || 1) > 1) return prev.map(p => p.id === id ? { ...p, cantidad: (p.cantidad || 1) - 1 } : p);
      return prev.filter(p => p.id !== id);
    });
  };

  const removeFromCart = (id: number) => setCart(prev => prev.filter(p => p.id !== id));
  const clearCart = () => setCart([]);

  return (
    <CartContext.Provider value={{ cart, addToCart, decreaseQuantity, removeFromCart, clearCart, isCartOpen, setIsCartOpen }}>
      {children}
    </CartContext.Provider>
  );
}
export const useCart = () => { const context = useContext(CartContext); if (!context) throw new Error('error'); return context; };