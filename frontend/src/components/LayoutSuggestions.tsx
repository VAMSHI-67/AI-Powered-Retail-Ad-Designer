import { motion } from 'framer-motion';
import { LayoutSpec } from '../types';
import { CanvasStage } from './CanvasStage';
import { useArcStore } from '../store';

export function LayoutSuggestions({ onShuffle }: { onShuffle: () => void }) {
  const layouts = useArcStore((s) => s.layoutSuggestions);
  const selectLayout = useArcStore((s) => s.selectLayout);
  const selected = useArcStore((s) => s.selectedLayout);
  const loading = useArcStore((s: any) => s.loadingMessage);

  const scoreBadge = (score?: number) => {
    if (score === undefined) return 'bg-gray-700';
    if (score >= 0.8) return 'bg-emerald-600';
    if (score >= 0.5) return 'bg-amber-500';
    return 'bg-rose-600';
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-sm text-textSecondary">AI Layout Suggestions</p>
        <button className="text-xs text-accent underline" onClick={onShuffle}>
          Shuffle Variations
        </button>
      </div>
      <div className="grid grid-cols-1 gap-3">
        {loading && !layouts.length
          ? Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="rounded-xl p-2 border border-white/10 bg-white/5 animate-pulse h-28" />
            ))
          : layouts.map((layout, idx) => (
              <motion.button
                key={layout.brand.palette.join('-') + idx}
                className={`rounded-xl p-2 border relative ${selected === layout ? 'border-accent' : 'border-white/10'}`}
                whileHover={{ scale: 1.01 }}
                whileTap={{ scale: 0.99 }}
                onClick={() => selectLayout(layout)}
              >
                <div className="pointer-events-none">
                  {layout.thumb ? <img src={layout.thumb} alt="thumb" className="w-full rounded-lg" /> : <CanvasStage layout={layout} />}
                </div>
                <span className={`absolute top-2 right-2 text-white text-[10px] px-2 py-1 rounded-full border border-white/10 ${scoreBadge(layout.meta?.score)}`}>
                  Score: {layout.meta?.score ? Math.round(layout.meta.score * 100) : '—'}
                </span>
              </motion.button>
            ))}
      </div>
    </div>
  );
}
