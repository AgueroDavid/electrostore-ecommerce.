import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

import { CartProvider } from "@/context/CartContext";
import CartButton from "@/components/CartButton";
import Link from "next/link"; 

const inter = Inter({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "ElectroStore",
  description: "Venta de smartphones, línea blanca y tecnología.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="es">
      <body className={`${inter.className} bg-gray-50 flex flex-col min-h-screen`}>
        <CartProvider>
          
          <header className="bg-slate-900 text-white shadow-md sticky top-0 z-40">
            <div className="max-w-[1600px] mx-auto px-4 lg:px-8 h-16 flex items-center justify-between">
              
              <Link href="/" className="text-2xl font-extrabold tracking-tight hover:text-blue-400 transition-colors">
                ElectroStore
              </Link>

              <nav className="hidden md:flex gap-8 font-medium">
                <Link href="/" className="hover:text-blue-400 transition-colors">
                  Catálogo
                </Link>
                <Link href="#" className="hover:text-blue-400 transition-colors">
                  Categorías
                </Link>
                <Link href="#" className="hover:text-blue-400 transition-colors">
                  Soporte
                </Link>
                <Link href="/mis-pedidos" className="hover:text-blue-400 transition-colors">
                  Mis Pedidos
                </Link>
              </nav>

              <div className="flex items-center">
                <CartButton />
              </div>

            </div>
          </header>

          <main className="flex-1">
            {children}
          </main>

          <footer className="bg-slate-950 text-gray-400 py-8 text-center text-sm mt-auto border-t border-slate-800">
            <p>© {new Date().getFullYear()} ElectroStore - Todos los derechos reservados.</p>
            <p className="mt-1">Lo último en tecnología y electrodomésticos para tu hogar.</p>
          </footer>

        </CartProvider>
      </body>
    </html>
  );
}