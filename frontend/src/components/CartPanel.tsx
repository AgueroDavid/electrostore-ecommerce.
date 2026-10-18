'use client';
import { useCart } from '@/context/CartContext';
import { useRouter, usePathname } from 'next/navigation';
import { formatoARS } from '@/lib/format';

export default function CartPanel() {
  const { cart, removeFromCart, decreaseQuantity, addToCart, isCartOpen, setIsCartOpen } = useCart();
  const router = useRouter();
  const pathname = usePathname();
  const isCheckout = pathname === '/checkout';

  if (!isCartOpen) return null;

  const total = cart.reduce((total, item) => total + (item.precio * (item.cantidad || 1)), 0);

  const confirmarCompra = () => {
    setIsCartOpen(false);
    router.push('/checkout');
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">

      <div className="absolute inset-0 bg-slate-900/20 backdrop-blur-[2px]" onClick={() => setIsCartOpen(false)}></div>

      <div className="w-full sm:w-[400px] bg-white h-full shadow-[-10px_0_30px_rgba(0,0,0,0.1)] flex flex-col relative z-10 animate-slide-in-right">

        <div className="flex justify-between items-center p-5 border-b border-gray-100 bg-white">
          <h2 className="text-xl font-bold text-slate-800">Tu Carrito</h2>
          <button onClick={() => setIsCartOpen(false)} className="text-gray-400 hover:text-gray-800 text-xl transition-colors">✕</button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-3 bg-gray-50">
          {cart.length === 0 ? (
            <p className="text-center text-sm text-gray-500 mt-10">Tu carrito está vacío</p>
          ) : (
            cart.map(item => (
              <div key={item.id} className="bg-white border border-gray-100 rounded-lg p-3.5 shadow-sm flex flex-col gap-2.5">
                <div>
                  <p className="font-bold text-slate-800 text-base leading-tight">{item.nombre}</p>
                  <p className="text-blue-600 font-extrabold mt-0.5 text-sm">{formatoARS(item.precio * (item.cantidad || 1))}</p>
                </div>
                <div className="flex justify-between items-center mt-1">
                  {isCheckout ? (
                    <span className="text-sm text-gray-600">
                      Cantidad: <span className="font-bold text-slate-800">{item.cantidad || 1}</span>
                    </span>
                  ) : (
                    <div className="flex items-center border border-gray-200 rounded-md bg-white shadow-sm text-sm">
                      <button onClick={() => decreaseQuantity(item.id)} className="px-3 py-1 hover:bg-gray-100 rounded-l-md font-bold text-gray-600 transition-colors">-</button>
                      <span className="px-3 font-bold text-slate-800">{item.cantidad || 1}</span>
                      <button
                        onClick={() => addToCart(item)}
                        disabled={(item.cantidad || 1) >= (item.stock ?? 10)}
                        className={`px-3 py-1 rounded-r-md font-bold text-gray-600 transition-colors ${
                          (item.cantidad || 1) >= (item.stock ?? 10)
                            ? 'opacity-50 cursor-not-allowed'
                            : 'hover:bg-gray-100'
                        }`}
                      >
                        +
                      </button>
                    </div>
                  )}
                  {!isCheckout && (
                    <button onClick={() => removeFromCart(item.id)} className="text-red-500 hover:text-red-700 p-1.5 transition-colors">
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" /></svg>
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="p-5 border-t border-gray-100 bg-white">
          <div className="flex justify-between items-center mb-4">
            <span className="font-bold text-gray-500 text-base">Total a pagar:</span>
            <span className="font-extrabold text-2xl text-slate-900">{formatoARS(total)}</span>
          </div>
          {!isCheckout && (
            <button
              onClick={confirmarCompra}
              disabled={cart.length === 0}
              className="w-full bg-blue-600 text-white py-3 rounded-lg font-bold text-base hover:bg-blue-700 transition-all disabled:bg-gray-300 shadow-sm hover:shadow"
            >
              Confirmar compra
            </button>
          )}
          {isCheckout && (
            <p className="text-center text-xs text-gray-400">
              Modificá tu carrito desde el catálogo
            </p>
          )}
        </div>
      </div>
    </div>
  );
}