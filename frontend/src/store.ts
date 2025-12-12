import { create } from 'zustand';
import { devtools } from 'zustand/middleware';
import { LayoutSpec, ComplianceReport, VariationAction, FORMAT_PRESETS, FormatKey } from './types';

const PLACEHOLDER_IMG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNgYAAAAAMAAWgmWQ0AAAAASUVORK5CYII=';

export interface AssetState {
  packshot?: string;
  logo?: string;
  background?: string;
  palette: string[];
}

export interface UIState {
  activeFormat: FormatKey;
  zoom: number;
  loadingMessage?: string;
}

interface LayoutState {
  layoutSuggestions: LayoutSpec[];
  selectedLayout?: LayoutSpec;
  variations: VariationAction[];
  compliance?: ComplianceReport;
}

interface Actions {
  setAssets: (patch: Partial<AssetState>) => void;
  setPalette: (palette: string[]) => void;
  setLoading: (message?: string) => void;
  setLayouts: (specs: LayoutSpec[]) => void;
  selectLayout: (spec: LayoutSpec) => void;
  setVariations: (vars: VariationAction[]) => void;
  setCompliance: (report: ComplianceReport) => void;
  setZoom: (zoom: number) => void;
  setFormat: (key: FormatKey) => void;
}

const debounce = <T extends (...args: any[]) => void>(fn: T, delay = 32) => {
  let handle: ReturnType<typeof setTimeout> | undefined;
  return (...args: Parameters<T>) => {
    if (handle) clearTimeout(handle);
    handle = setTimeout(() => fn(...args), delay);
  };
};

const defaultLayout: LayoutSpec = {
  version: '1.0',
  canvas: { width: FORMAT_PRESETS.facebookSquare.width, height: FORMAT_PRESETS.facebookSquare.height, background: { type: 'color', value: '#0f111a' } },
  layers: [
    { id: 'background', type: 'image', source: 'background', x: 0, y: 0, w: 1080, h: 1080, fit: 'cover' },
    { id: 'product', type: 'image', source: 'packshot', x: 240, y: 180, w: 600, h: 720 },
    { id: 'logo', type: 'image', source: 'brandLogo', x: 40, y: 40, w: 160, h: 160 },
    { id: 'headline', type: 'text', text: '', font: 'Inter-Bold', size: 72, color: '#FFFFFF', x: 60, y: 860, maxWidth: 960 }
  ],
  brand: { palette: ['#E31C5F', '#111111', '#FFFFFF'] },
  guidance: { safeMargins: 24 }
};

export const useArcStore = create<AssetState & UIState & LayoutState & Actions>()(
  devtools((set: (partial: Partial<AssetState & UIState & LayoutState & Actions> | ((state: AssetState & UIState & LayoutState & Actions) => Partial<AssetState & UIState & LayoutState & Actions>)) => void) => ({
    packshot: PLACEHOLDER_IMG,
    logo: PLACEHOLDER_IMG,
    background: undefined,
    palette: ['#E31C5F', '#111111', '#FFFFFF'],
    activeFormat: 'facebookSquare',
    zoom: 1,
    layoutSuggestions: [defaultLayout],
    selectedLayout: defaultLayout,
    variations: [],
    compliance: undefined,
    loadingMessage: undefined,
    setAssets: debounce((patch: Partial<AssetState>) => set((state) => ({ ...state, ...patch })), 24),
    setPalette: (palette: string[]) => set({ palette }),
    setLoading: (message?: string) => set({ loadingMessage: message }),
    setLayouts: (specs: LayoutSpec[]) => set({ layoutSuggestions: specs, selectedLayout: specs[0] }),
    selectLayout: (spec: LayoutSpec) => set({ selectedLayout: spec }),
    setVariations: (vars: VariationAction[]) => set({ variations: vars }),
    setCompliance: (report: ComplianceReport) => set({ compliance: report }),
    setZoom: debounce((zoom: number) => set({ zoom: Math.max(0.25, Math.min(2, zoom)) }), 16),
    setFormat: (key: FormatKey) => set({ activeFormat: key })
  }))
);
