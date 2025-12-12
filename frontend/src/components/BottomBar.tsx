import { FORMAT_PRESETS } from '../types';
import { useArcStore } from '../store';

export function BottomBar() {
  const zoom = useArcStore((s) => s.zoom);
  const setZoom = useArcStore((s) => s.setZoom);
  const active = useArcStore((s) => s.activeFormat);

  const preset = FORMAT_PRESETS[active];

  return (
    <div className="glass-panel rounded-2xl p-3 flex items-center justify-between border border-white/5">
      <div className="flex items-center gap-3 text-textSecondary text-sm">
        <span>Format:</span>
        <span className="text-white font-semibold">{preset.label}</span>
        <span className="text-xs">{preset.width}×{preset.height}</span>
      </div>
      <div className="flex items-center gap-2">
        <button className="glass-panel px-3 py-2 rounded-lg border border-white/10" onClick={() => setZoom(Math.max(0.5, zoom - 0.1))}>-
        </button>
        <span className="text-white font-semibold w-12 text-center">{Math.round(zoom * 100)}%</span>
        <button className="glass-panel px-3 py-2 rounded-lg border border-white/10" onClick={() => setZoom(Math.min(2, zoom + 0.1))}>+
        </button>
      </div>
    </div>
  );
}
