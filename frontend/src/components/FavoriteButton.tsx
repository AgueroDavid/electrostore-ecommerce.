'use client';

import { useFavorites } from '@/context/FavoritesContext';

interface FavoriteButtonProps {
  productId: number;
  productName?: string;
  size?: 'sm' | 'md';
  className?: string;
}

export default function FavoriteButton({
  productId,
  productName,
  size = 'sm',
  className = '',
}: FavoriteButtonProps) {
  const { isFavorite, toggleFavorite } = useFavorites();
  const activo = isFavorite(productId);

  const sizeClasses = size === 'md' ? 'w-9 h-9' : 'w-8 h-8';
  const iconClasses = size === 'md' ? 'w-5 h-5' : 'w-4 h-4';
  const label = activo
    ? `Quitar ${productName || 'producto'} de favoritos`
    : `Agregar ${productName || 'producto'} a favoritos`;

  return (
    <button
      type="button"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        toggleFavorite(productId);
      }}
      aria-pressed={activo}
      aria-label={label}
      title={activo ? 'Quitar de favoritos' : 'Guardar en favoritos'}
      className={`${sizeClasses} rounded-full bg-white/95 border border-slate-200/90 shadow-xs flex items-center justify-center transition-all hover:scale-105 active:scale-95 focus:outline-none focus-visible:ring-2 focus-visible:ring-rose-500/40 ${
        activo
          ? 'text-rose-500 border-rose-200 hover:bg-rose-50'
          : 'text-slate-400 hover:text-rose-500 hover:border-rose-200'
      } ${className}`}
    >
      <svg
        className={`${iconClasses} transition-transform ${activo ? 'fill-rose-500 stroke-rose-500' : 'fill-none stroke-current'}`}
        viewBox="0 0 24 24"
        strokeWidth={2}
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12z"
        />
      </svg>
    </button>
  );
}
