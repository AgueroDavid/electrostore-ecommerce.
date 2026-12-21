import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { Toaster } from "sonner";
import "./globals.css";

import { CartProvider } from "@/context/CartContext";
import { CategoriasProvider } from "@/context/CategoriasContext";
import { FavoritesProvider } from "@/context/FavoritesContext";
import Navbar from "@/components/Navbar";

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
          <FavoritesProvider>
            <CategoriasProvider>

              <Navbar />

              <main className="flex-1">
                {children}
              </main>

              <footer className="bg-slate-950 text-gray-400 py-8 text-center text-sm mt-auto border-t border-slate-800">
                <p>© {new Date().getFullYear()} ElectroStore - Todos los derechos reservados.</p>
                <p className="mt-1">Lo último en tecnología y electrodomésticos para tu hogar.</p>
              </footer>

              <Toaster duration={1500} position="bottom-right" richColors />

            </CategoriasProvider>
          </FavoritesProvider>
        </CartProvider>
      </body>
    </html>
  );
}