'use client';

import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from 'react';
import { API_URL } from '@/lib/config';
import type { Categoria } from '@/types';

interface CategoriasContextType {
  categorias: Categoria[];
  hayProductosGeneral: boolean;
  refrescarCategorias: () => Promise<void>;
}

const CategoriasContext = createContext<CategoriasContextType | undefined>(undefined);

async function fetchCategoriasYGeneral(): Promise<{
  categorias: Categoria[] | null;
  hayProductosGeneral: boolean | null;
}> {
  const [resCats, resGeneral] = await Promise.all([
    fetch(`${API_URL}/api/categorias`),
    fetch(`${API_URL}/api/productos?categoria=general`).catch(() => null),
  ]);

  let categorias: Categoria[] | null = null;
  if (resCats.ok) {
    const data = await resCats.json();
    if (Array.isArray(data)) {
      categorias = data;
    }
  }

  let hayProductosGeneral: boolean | null = null;
  if (resGeneral && resGeneral.ok) {
    const dataGeneral = await resGeneral.json();
    hayProductosGeneral = Array.isArray(dataGeneral) && dataGeneral.length > 0;
  }

  return { categorias, hayProductosGeneral };
}

export function CategoriasProvider({ children }: { children: ReactNode }) {
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [hayProductosGeneral, setHayProductosGeneral] = useState(false);

  const refrescarCategorias = useCallback(async () => {
    try {
      const resultado = await fetchCategoriasYGeneral();
      if (resultado.categorias !== null) {
        setCategorias(resultado.categorias);
      }
      if (resultado.hayProductosGeneral !== null) {
        setHayProductosGeneral(resultado.hayProductosGeneral);
      }
    } catch (error) {
      console.error('Error cargando categorías:', error);
    }
  }, []);

  useEffect(() => {
    let cancelado = false;
    fetchCategoriasYGeneral()
      .then((resultado) => {
        if (cancelado) return;
        if (resultado.categorias !== null) {
          setCategorias(resultado.categorias);
        }
        if (resultado.hayProductosGeneral !== null) {
          setHayProductosGeneral(resultado.hayProductosGeneral);
        }
      })
      .catch((error) => {
        console.error('Error cargando categorías:', error);
      });
    return () => {
      cancelado = true;
    };
  }, []);

  return (
    <CategoriasContext.Provider value={{ categorias, hayProductosGeneral, refrescarCategorias }}>
      {children}
    </CategoriasContext.Provider>
  );
}

export const useCategorias = () => {
  const context = useContext(CategoriasContext);
  if (!context) throw new Error('useCategorias debe usarse dentro de CategoriasProvider');
  return context;
};
