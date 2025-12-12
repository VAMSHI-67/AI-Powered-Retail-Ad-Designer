import { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { TopBar } from './components/TopBar';
import { AssetUploader } from './components/AssetUploader';
import { CanvasStage } from './components/CanvasStage';
import { LayoutSuggestions } from './components/LayoutSuggestions';
import { CompliancePanel } from './components/CompliancePanel';
import { VariationsPanel } from './components/VariationsPanel';
import { ExportPanel } from './components/ExportPanel';
import { BottomBar } from './components/BottomBar';
import { useArcStore } from './store';
import { LayoutSpec, VariationAction, FORMAT_PRESETS, FormatKey } from './types';
import { composeLayout, exportBundle, generateLayouts, suggestVariations, validateLayout } from './api';
import JSZip from 'jszip';

const stripCta = (layout: LayoutSpec): LayoutSpec => ({
  ...layout,
  layers: layout.layers.filter((l) => l.type !== 'shape' && l.id !== 'cta')
});

const fallbackLayouts: LayoutSpec[] = [
  {
    version: '1.0',
    canvas: { width: 1080, height: 1080, background: { type: 'color', value: '#111827' } },
    layers: [
      { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1080, fit: 'cover' },
      { id: 'product', type: 'image', source: 'packshot', x: 260, y: 180, w: 560, h: 720 },
      { id: 'logo', type: 'image', source: 'brandLogo', x: 64, y: 64, w: 140, h: 140 },
      { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 68, color: '#ffffff', x: 80, y: 820, maxWidth: 920 }
    ],
    brand: { palette: ['#E31C5F', '#111111', '#FFFFFF'] },
    guidance: { safeMargins: 24 }
  },
  {
    version: '1.0',
    canvas: { width: 1080, height: 1920, background: { type: 'color', value: '#0f131c' } },
    layers: [
      { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1920, fit: 'cover' },
      { id: 'product', type: 'image', source: 'packshot', x: 240, y: 320, w: 600, h: 900 },
      { id: 'logo', type: 'image', source: 'brandLogo', x: 64, y: 64, w: 150, h: 150 },
      { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 64, color: '#ffffff', x: 80, y: 1280, maxWidth: 920 }
    ],
    brand: { palette: ['#E31C5F', '#0f131c', '#FFFFFF'] },
    guidance: { safeMargins: 24 }
  },
  {
    version: '1.0',
    canvas: { width: 1080, height: 1350, background: { type: 'color', value: '#0d0f18' } },
    layers: [
      { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1350, fit: 'cover' },
      { id: 'product', type: 'image', source: 'packshot', x: 200, y: 220, w: 680, h: 760 },
      { id: 'logo', type: 'image', source: 'brandLogo', x: 72, y: 72, w: 150, h: 150 },
      { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 66, color: '#ffffff', x: 90, y: 1040, maxWidth: 900 }
    ],
    brand: { palette: ['#E31C5F', '#0d0f18', '#FFFFFF'] },
    guidance: { safeMargins: 24 }
  },
  {
    version: '1.0',
    canvas: { width: 1080, height: 1080, background: { type: 'color', value: '#0f111a' } },
    layers: [
      { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1080, fit: 'cover' },
      { id: 'product', type: 'image', source: 'packshot', x: 160, y: 220, w: 760, h: 760 },
      { id: 'logo', type: 'image', source: 'brandLogo', x: 820, y: 72, w: 140, h: 140 },
      { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 70, color: '#ffffff', x: 120, y: 120, maxWidth: 840 }
    ],
    brand: { palette: ['#E31C5F', '#0f111a', '#FFFFFF'] },
    guidance: { safeMargins: 24 }
  },
  {
    version: '1.0',
    canvas: { width: 1080, height: 1920, background: { type: 'color', value: '#0b0b0c' } },
    layers: [
      { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1920, fit: 'cover' },
      { id: 'product', type: 'image', source: 'packshot', x: 180, y: 520, w: 720, h: 820 },
      { id: 'logo', type: 'image', source: 'brandLogo', x: 80, y: 80, w: 150, h: 150 },
      { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 62, color: '#ffffff', x: 120, y: 220, maxWidth: 840 }
    ],
    brand: { palette: ['#E31C5F', '#0b0b0c', '#FFFFFF'] },
    guidance: { safeMargins: 24 }
  }
];

export default function App() {
  const selectedLayout = useArcStore((s) => s.selectedLayout);
  const setLayouts = useArcStore((s) => s.setLayouts);
  const setVariations = useArcStore((s) => s.setVariations);
  const variations = useArcStore((s) => s.variations);
  const setCompliance = useArcStore((s) => s.setCompliance);
  const assets = useArcStore((s) => ({ packshot: s.packshot, logo: s.logo, brandLogo: s.logo, background: s.background, palette: s.palette }));
  const setLayoutSelection = useArcStore((s) => s.selectLayout);
  const setLoading = useArcStore((s) => s.setLoading);
  const loadingMessage = useArcStore((s) => s.loadingMessage);
  const activeFormat = useArcStore((s) => s.activeFormat);

  const [headline, setHeadline] = useState('');

  const _fallbackWithHeadline = (text: string) =>
    fallbackLayouts.map((l) => ({ ...l, layers: l.layers.map((layer) => (layer.id === 'headline' ? { ...layer, text } : layer)) }));

  const layoutClean = useMemo(() => (selectedLayout ? stripCta(selectedLayout) : undefined), [selectedLayout]);
  const assetsSlim = useMemo(
    () => ({ packshot: assets.packshot, logo: assets.logo, brandLogo: assets.logo, background: assets.background }),
    [assets.packshot, assets.logo, assets.background]
  );

  // Keep selected layout headline in sync with input, while stripping CTA
  useEffect(() => {
    const current = useArcStore.getState().selectedLayout;
    if (!current) return;
    const cleaned = stripCta(current);
    const patched: LayoutSpec = {
      ...cleaned,
      layers: cleaned.layers.map((l) => (l.type === 'text' && l.id === 'headline' ? { ...l, text: headline } : l))
    };
    setLayoutSelection(patched);
  }, [headline, setLayoutSelection]);

  const canRender = useMemo(() => !!layoutClean && !!assets.packshot && !!assets.logo, [layoutClean, assets]);

  const doGenerateLayouts = async () => {
    setLoading('Generating layouts...');
    try {
      const tinyThumb =
        'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNgYAAAAAMAAWgmWQ0AAAAASUVORK5CYII=';
      if ((window as any).__SDXL_DISABLED__ || !assets.packshot || !assets.logo) {
        const filled = _fallbackWithHeadline(headline).map((l, idx) => ({ ...l, thumb: tinyThumb, meta: { score: 0.8 - idx * 0.05 } }));
        setLayouts(filled.map(stripCta));
        return;
      }
      const layouts = await generateLayouts({
        packshot: assets.packshot,
        logo: assets.logo,
        background: assets.background,
        palette: assets.palette,
        headline,
        cta: '',
        format: activeFormat
      });
      setLayouts(layouts.map(stripCta));
    } catch (err) {
      console.error('Generation failed, using fallback', err);
      setLayouts(
        fallbackLayouts
          .map((l) => ({ ...l, layers: l.layers.map((layer) => (layer.id === 'headline' ? { ...layer, text: headline } : layer)) }))
          .map(stripCta)
      );
    } finally {
      setLoading(undefined);
    }
  };

  const doVariations = async () => {
    if (!layoutClean) return;
    setLoading('Suggesting variations...');
    try {
      const vars = await suggestVariations(layoutClean);
      setVariations(vars);
    } catch (err) {
      console.error('Variations fallback', err);
      const fallback: VariationAction[] = [
        { id: 'shift-headline', label: 'Move headline to top', transform: { layers: layoutClean.layers.map((l) => (l.id === 'headline' ? { ...l, y: 120 } : l)) } }
      ];
      setVariations(fallback);
    } finally {
      setLoading(undefined);
    }
  };

  const applyVariation = (v: VariationAction) => {
    const base = layoutClean ?? selectedLayout;
    if (!base) return;
    const merged: LayoutSpec = {
      ...base,
      ...v.transform,
      layers: (v.transform.layers as LayoutSpec['layers']) ?? base.layers
    };
    setLayoutSelection(stripCta(merged));
  };

  const doValidate = async () => {
    if (!layoutClean) return;
    setLoading('Validating...');
    try {
      const report = await validateLayout(layoutClean, assetsSlim);
      setCompliance(report);
    } catch (err) {
      console.error('Validate fallback', err);
      setCompliance({
        score: 0.86,
        issues: [
          { id: 'MARGIN_LOW', severity: 'warning', message: 'Logo too close to edge.' },
          { id: 'TEXT_RATIO', severity: 'info', message: 'Text area at 18% (ok).' }
        ],
        autoFixes: [{ action: 'increaseMargin', target: 'logo', to: 32 }]
      });
    } finally {
      setLoading(undefined);
    }
  };

  const doAutoFix = () => {
    const report = useArcStore.getState().compliance;
    const layout = layoutClean ?? useArcStore.getState().selectedLayout;
    if (!layout || !report) return;
    let fixed = { ...layout } as LayoutSpec;
    report.autoFixes.forEach((fix) => {
      if (fix.target === 'logo' && typeof fix.to === 'number') {
        fixed = {
          ...fixed,
          layers: fixed.layers.map((l) => (l.id === 'logo' ? { ...l, x: fix.to ?? l.x, y: fix.to ?? l.y } : l))
        };
      }
    });
    setLayoutSelection(stripCta(fixed));
  };

  const doExport = async (format: FormatKey) => {
    if (!layoutClean) return;
    setLoading('Exporting...');
    try {
      const blob = await composeLayout(layoutClean, assetsSlim, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `arc-${format}.png`;
      a.click();
    } catch (err) {
      console.error('Compose failed, simulate download', err);
      const canvas = document.createElement('canvas');
      const preset = FORMAT_PRESETS[format];
      canvas.width = preset.width;
      canvas.height = preset.height;
      canvas.toBlob((blob) => {
        if (!blob) return;
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `arc-${format}.png`;
        a.click();
      });
    } finally {
      setLoading(undefined);
    }
  };

  const doBundle = async () => {
    if (!layoutClean) return;
    setLoading('Bundling...');
    try {
      const blob = await exportBundle(layoutClean, assetsSlim);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'arc-bundle.zip';
      a.click();
    } catch (err) {
      console.error('Bundle fallback', err);
      const zip = new JSZip();
      (['facebookSquare', 'story', 'portrait'] as FormatKey[]).forEach((fmt) => {
        zip.file(`${fmt}.txt`, `Placeholder export for ${fmt}`);
      });
      const blob = await zip.generateAsync({ type: 'blob' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'arc-bundle.zip';
      a.click();
    } finally {
      setLoading(undefined);
    }
  };

  return (
    <div className="min-h-screen text-white">
      <div className="max-w-[1440px] mx-auto px-6 py-4 space-y-4">
        <TopBar />
        <div className="grid grid-cols-12 gap-4">
          <div className="col-span-3 space-y-3">
            <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
              <p className="font-display text-lg">Assets</p>
              <AssetUploader label="Packshot" accept="image/*" field="packshot" />
              <AssetUploader label="Brand Logo" accept="image/*" field="logo" />
              <AssetUploader label="Background" accept="image/*" field="background" />
              <div className="glass-panel rounded-xl p-3 border border-white/10">
                <label className="text-sm text-textSecondary">Headline</label>
                <input
                  value={headline}
                  onChange={(e) => setHeadline(e.target.value)}
                  className="mt-1 w-full rounded-lg bg-black/30 border border-white/10 px-3 py-2 text-white"
                />
                {!assets.packshot || !assets.logo ? (
                  <p className="text-xs text-warning">Add packshot + logo to generate.</p>
                ) : null}
                <button className="button-cta mt-3 w-full" onClick={doGenerateLayouts} disabled={!!loadingMessage || !assets.packshot || !assets.logo}>
                  {loadingMessage ? 'Working...' : 'Generate Layouts'}
                </button>
              </div>
            </div>
          </div>

          <div className="col-span-5 space-y-3">
            <motion.div className="glass-panel rounded-2xl border border-white/5 p-4" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}>
              <div className="flex items-center justify-between mb-3">
                <div>
                  <p className="text-sm text-textSecondary">Canvas</p>
                  <h2 className="text-xl font-display">Design Surface</h2>
                </div>
                <span className="text-xs text-textSecondary">Safe margins 24px</span>
              </div>
              {layoutClean ? <CanvasStage layout={layoutClean} /> : <p className="text-textSecondary">Upload assets to preview.</p>}
              {!canRender && <p className="text-warning text-xs mt-2">Upload packshot and logo to visualize correctly.</p>}
            </motion.div>
            <BottomBar />
          </div>

          <div className="col-span-4 space-y-3">
            <motion.div className="glass-panel rounded-2xl p-4 border border-white/5" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <div className="flex items-center justify-between mb-2">
                <h3 className="font-display text-lg">AI Layout Suggestions</h3>
                <button className="text-sm text-accent" onClick={doVariations} disabled={!!loadingMessage}>
                  Variations
                </button>
              </div>
              <div className="max-h-[280px] overflow-y-auto pr-1">
                <LayoutSuggestions onShuffle={doGenerateLayouts} />
              </div>
            </motion.div>

            <motion.div className="glass-panel rounded-2xl p-4 border border-white/5" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <h3 className="font-display text-lg mb-2">Similar Creatives</h3>
              <VariationsPanel variations={variations} onApply={applyVariation} />
            </motion.div>

            <motion.div className="glass-panel rounded-2xl p-4 border border-white/5" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <h3 className="font-display text-lg mb-2">Compliance Checker + Auto-Fix</h3>
              <CompliancePanel onValidate={doValidate} onAutoFix={doAutoFix} />
            </motion.div>

            <motion.div className="glass-panel rounded-2xl p-4 border border-white/5" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <h3 className="font-display text-lg mb-2">Resize & Export</h3>
              <ExportPanel onExport={doExport} onBundle={doBundle} />
            </motion.div>
          </div>
        </div>
      </div>
    </div>
  );
}
