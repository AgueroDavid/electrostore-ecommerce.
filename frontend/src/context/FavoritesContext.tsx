'use client';

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from 'react';

const STORAGE_KEY = 'electrostore_favorites';
const CHANGE_EVENT = 'electrostore-favorites-change';
const EMPTY_FAVORITES: number[] = [];

let cachedRaw: string | null = null;
let cachedParsed: number[] = EMPTY_FAVORITES;

function parseFavorites(raw: string | null): number[] {
  if (!raw) return EMPTY_FAVORITES;
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return EMPTY_FAVORITES;
    const limpios = Array.from(
      new Set(
        parsed
          .map((item) => Number(item))
          .filter((id) => Number.isInteger(id) && id > 0)
      )
    );
    return limpios.length > 0 ? limpios : EMPTY_FAVORITES;
  } catch {
    return EMPTY_FAVORITES;
  }
}

function getClientSnapshot(): number[] {
  if (typeof window === 'undefined') return EMPTY_FAVORITES;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === cachedRaw) return cachedParsed;
    cachedRaw = raw;
    cachedParsed = parseFavorites(raw);
    return cachedParsed;
  } catch {
    return EMPTY_FAVORITES;
  }
}

function getServerSnapshot(): number[] {
  return EMPTY_FAVORITES;
}

function subscribe(callback: () => void): () => void {
  if (typeof window === 'undefined') return () => {};

  const handleStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY || event.key === null) {
      callback();
    }
  };
  const handleCustom = () => callback();

  window.addEventListener('storage', handleStorage);
  window.addEventListener(CHANGE_EVENT, handleCustom);
  return () => {
    window.removeEventListener('storage', handleStorage);
    window.removeEventListener(CHANGE_EVENT, handleCustom);
  };
}

function writeFavorites(ids: number[]): void {
  if (typeof window === 'undefined') return;
  try {
    const serialized = JSON.stringify(ids);
    window.localStorage.setItem(STORAGE_KEY, serialized);
    cachedRaw = serialized;
    cachedParsed = ids.length > 0 ? ids : EMPTY_FAVORITES;
    window.dispatchEvent(new Event(CHANGE_EVENT));
  } catch {
    // Ignorar errores de cuota o modo privado
  }
}

interface FavoritesContextType {
  favorites: number[];
  count: number;
  isFavorite: (id: number) => boolean;
  toggleFavorite: (id: number) => void;
  clearFavorites: () => void;
  pruneFavorites: (validIds: Set<number>) => void;
}

const FavoritesContext = createContext<FavoritesContextType | undefined>(undefined);

export function FavoritesProvider({ children }: { children: ReactNode }) {
  const favorites = useSyncExternalStore(subscribe, getClientSnapshot, getServerSnapshot);

  const favoritesSet = useMemo(() => new Set(favorites), [favorites]);

  const isFavorite = useCallback(
    (id: number) => favoritesSet.has(id),
    [favoritesSet]
  );

  const toggleFavorite = useCallback((id: number) => {
    if (!Number.isInteger(id) || id <= 0) return;
    const actuales = getClientSnapshot();
    const siguiente = actuales.includes(id)
      ? actuales.filter((item) => item !== id)
      : [...actuales, id];
    writeFavorites(siguiente);
  }, []);

  const clearFavorites = useCallback(() => {
    writeFavorites([]);
  }, []);

  const pruneFavorites = useCallback((validIds: Set<number>) => {
    const actuales = getClientSnapshot();
    const filtrados = actuales.filter((id) => validIds.has(id));
    if (filtrados.length !== actuales.length) {
      writeFavorites(filtrados);
    }
  }, []);

  const value = useMemo(
    () => ({
      favorites,
      count: favorites.length,
      isFavorite,
      toggleFavorite,
      clearFavorites,
      pruneFavorites,
    }),
    [favorites, isFavorite, toggleFavorite, clearFavorites, pruneFavorites]
  );

  return (
    <FavoritesContext.Provider value={value}>
      {children}
    </FavoritesContext.Provider>
  );
}

export const useFavorites = () => {
  const context = useContext(FavoritesContext);
  if (!context) {
    throw new Error('useFavorites debe usarse dentro de FavoritesProvider');
  }
  return context;
};
