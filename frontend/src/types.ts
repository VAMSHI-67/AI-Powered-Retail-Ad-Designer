export type LayerType = 'image' | 'text' | 'shape';

export interface LayoutLayerBase {
  id: string;
  type: LayerType;
  x: number;
  y: number;
  w?: number;
  h?: number;
}

export interface ImageLayer extends LayoutLayerBase {
  type: 'image';
  source: 'background' | 'packshot' | 'brandLogo';
  fit?: 'cover' | 'contain';
}

export interface TextLayer extends LayoutLayerBase {
  type: 'text';
  text: string;
  font: string;
  size: number;
  color: string;
  maxWidth?: number;
}

export interface ShapeLayer extends LayoutLayerBase {
  type: 'shape';
  shape: 'rounded-rect';
  fill: string;
  text?: string;
  textColor?: string;
}

export type LayoutLayer = ImageLayer | TextLayer | ShapeLayer;

export interface LayoutSpec {
  version: '1.0';
  canvas: {
    width: number;
    height: number;
    background: { type: 'color' | 'gradient' | 'pattern'; value: string; gradient?: { from: string; to: string; type: 'radial' | 'linear' }; pattern?: string };
  };
  layers: LayoutLayer[];
  brand: { palette: string[] };
  guidance: { safeMargins: number };
  thumb?: string;
  meta?: { score?: number };
}

export interface ComplianceIssue {
  id: string;
  severity: 'info' | 'warning' | 'error';
  message: string;
}

export interface AutoFixAction {
  action: string;
  target: string;
  to?: number;
  details?: Record<string, unknown>;
}

export interface ComplianceReport {
  score: number;
  issues: ComplianceIssue[];
  autoFixes: AutoFixAction[];
}

export interface VariationAction {
  id: string;
  label: string;
  transform: Partial<LayoutSpec>;
}

export type FormatKey = 'facebookSquare' | 'story' | 'portrait';

export const FORMAT_PRESETS: Record<FormatKey, { label: string; width: number; height: number }> = {
  facebookSquare: { label: 'Facebook 1080x1080', width: 1080, height: 1080 },
  story: { label: 'IG Story 1080x1920', width: 1080, height: 1920 },
  portrait: { label: 'IG Portrait 1080x1350', width: 1080, height: 1350 }
};
