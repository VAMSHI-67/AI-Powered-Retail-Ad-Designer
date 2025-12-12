import { VariationAction } from '../types';

export function VariationsPanel({ variations, onApply }: { variations: VariationAction[]; onApply: (v: VariationAction) => void }) {
  if (!variations.length) {
    return <p className="text-textSecondary text-sm">No suggestions yet. Generate layouts first.</p>;
  }

  return (
    <div className="space-y-2">
      {variations.map((v) => (
        <button
          key={v.id}
          className="w-full text-left bg-white/5 border border-white/10 rounded-lg px-3 py-2 hover:border-accent transition"
          onClick={() => onApply(v)}
        >
          <p className="text-white font-semibold text-sm">{v.label}</p>
          <p className="text-textSecondary text-xs">Applies template transform</p>
        </button>
      ))}
    </div>
  );
}
