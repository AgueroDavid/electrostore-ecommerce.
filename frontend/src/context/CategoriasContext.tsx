'use client';

import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from 'react';
import { API_URL } from '@/lib/config';
import type { Categoria } from '@/types';

interface CategoriasContextType {
  categorias: Categoria[];
  refrescarCategorias: () => Promise<void>;
}

const CategoriasContext = createContext<CategoriasContextType | undefined>(undefined);

export function CategoriasProvider({ children }: { children: ReactNode }) {
  const [categorias, setCategorias] = useState<Categoria[]>([]);

  const refrescarCategorias = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/api/categorias`);
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data)) {
        setCategorias(data);
      }
    } catch (error) {
      console.error('Error cargando categorías:', error);
    }
  }, []);

  useEffect(() => {
    void refrescarCategorias();
  }, [refrescarCategorias]);

  return (
    <CategoriasContext.Provider value={{ categorias, refrescarCategorias }}>
      {children}
    </CategoriasContext.Provider>
  );
}

export const useCategorias = () => {
  const context = useContext(CategoriasContext);
  if (!context) throw new Error('useCategorias debe usarse dentro de CategoriasProvider');
  return context;
};
