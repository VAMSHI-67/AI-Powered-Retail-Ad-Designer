import { FORMAT_PRESETS, FormatKey } from '../types';
import { useArcStore } from '../store';

interface Props {
  onExport: (format: FormatKey) => Promise<void>;
  onBundle: () => Promise<void>;
}

export function ExportPanel({ onExport, onBundle }: Props) {
  const active = useArcStore((s) => s.activeFormat);
  const setFormat = useArcStore((s) => s.setFormat);
  const loading = useArcStore((s) => s.loadingMessage);

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        {Object.entries(FORMAT_PRESETS).map(([key, preset]) => (
          <button
            key={key}
            className={`rounded-lg px-3 py-2 border text-xs ${active === key ? 'border-accent text-white' : 'border-white/10 text-textSecondary'}`}
            onClick={() => setFormat(key as FormatKey)}
          >
            {preset.label}
          </button>
        ))}
      </div>
      <div className="flex gap-2">
        <button className="button-cta flex-1" onClick={() => onExport(active)} disabled={!!loading}>
          {loading ? 'Exporting...' : 'Export PNG/JPEG'}
        </button>
        <button className="glass-panel px-3 py-2 rounded-xl border border-white/10 text-sm" onClick={() => onBundle()} disabled={!!loading}>
          Bundle ZIP
        </button>
      </div>
      <p className="text-textSecondary text-xs">All exports auto-compress below 500KB.</p>
    </div>
  );
}
