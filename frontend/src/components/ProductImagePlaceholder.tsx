interface ProductImagePlaceholderProps {
  label?: string;
  compact?: boolean;
}

export default function ProductImagePlaceholder({
  label = 'Sin imagen',
  compact = false,
}: ProductImagePlaceholderProps) {
  return (
    <div
      className={`w-full h-full bg-gradient-to-br from-slate-50 to-slate-100 rounded-xl flex flex-col items-center justify-center text-slate-400 select-none ${
        compact ? 'gap-1.5 p-3' : 'gap-2.5 p-5'
      }`}
    >
      <svg
        className={compact ? 'w-9 h-9 text-slate-300' : 'w-14 h-14 text-slate-300'}
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={1.5}
          d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"
        />
      </svg>
      <span
        className={`font-medium tracking-wider uppercase text-center ${
          compact ? 'text-[10px]' : 'text-xs'
        }`}
      >
        {label}
      </span>
    </div>
  );
}
