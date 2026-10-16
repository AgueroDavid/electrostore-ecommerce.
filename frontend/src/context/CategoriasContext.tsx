'use client';

import { createContext, useContext, useEffect, useState, ReactNode } from 'react';
import { API_URL } from '@/lib/config';
import type { Categoria } from '@/types';

interface CategoriasContextType {
  categorias: Categoria[];
}

const CategoriasContext = createContext<CategoriasContextType | undefined>(undefined);

export function CategoriasProvider({ children }: { children: ReactNode }) {
  const [categorias, setCategorias] = useState<Categoria[]>([]);

  useEffect(() => {
    let ignore = false;
    fetch(`${API_URL}/api/categorias`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        if (!ignore && Array.isArray(data)) setCategorias(data);
      })
      .catch((error) => console.error('Error cargando categorías:', error));
    return () => {
      ignore = true;
    };
  }, []);

  return (
    <CategoriasContext.Provider value={{ categorias }}>
      {children}
    </CategoriasContext.Provider>
  );
}

export const useCategorias = () => {
  const context = useContext(CategoriasContext);
  if (!context) throw new Error('useCategorias debe usarse dentro de CategoriasProvider');
  return context;
};
