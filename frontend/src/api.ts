import axios from 'axios';
import { ComplianceReport, FormatKey, LayoutSpec, VariationAction } from './types';

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000';
const client = axios.create({ baseURL: `${API_BASE}/api`, timeout: 15000 });

client.interceptors.response.use(
  (res) => res,
  async (error) => {
    const config = error.config;
    if (!config || config.__retry) throw error;
    config.__retry = true;
    await new Promise((r) => setTimeout(r, 600));
    return client(config);
  }
);

export async function removeBackground(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const res = await client.post('/bg-remove', form, { responseType: 'blob' });
  const blob: Blob = res.data as Blob;
  return await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(reader.result as string);
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export async function generateLayouts(payload: {
  packshot: string;
  logo: string;
  background?: string;
  palette: string[];
  headline?: string;
  cta?: string;
  format?: string;
}): Promise<LayoutSpec[]> {
  const res = await client.post('/layout/generate', payload);
  if (Array.isArray(res.data?.candidates)) {
    return res.data.candidates.map((c: any) => ({ ...(c.layout || c), thumb: c.thumb, meta: c.meta })) as LayoutSpec[];
  }
  return (res.data.layouts || []) as LayoutSpec[];
}

export async function suggestVariations(layout: LayoutSpec): Promise<VariationAction[]> {
  const res = await client.post('/layout/variations', { layout });
  return res.data.variations as VariationAction[];
}

export async function validateLayout(layout: LayoutSpec, assets: Record<string, string | undefined>): Promise<ComplianceReport> {
  const res = await client.post('/layout/validate', { layout, assets });
  return res.data as ComplianceReport;
}

export async function composeLayout(layout: LayoutSpec, assets: Record<string, string | undefined>, format: FormatKey): Promise<Blob> {
  const res = await client.post('/layout/compose', { layout, assets, format }, { responseType: 'blob' });
  return res.data as Blob;
}

export async function exportBundle(layout: LayoutSpec, assets: Record<string, string | undefined>): Promise<Blob> {
  const res = await client.post('/export/bundle', { layout, assets }, { responseType: 'blob' });
  return res.data as Blob;
}
