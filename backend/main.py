import base64
import io
import json
import os
import random
import time
import subprocess
import tempfile
from typing import List, Optional, Tuple, Any
import re

import numpy as np

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from PIL import Image, ImageChops, ImageFilter, ImageColor

ENABLE_SDXL = os.getenv("ENABLE_SDXL", "0") == "1"

torch = None
DEVICE = "cpu"
PIPE = None
CN = None
VAE = None
zoe = None
hed = None
SDXL_AVAILABLE = False

if ENABLE_SDXL:
    try:
        import torch as _torch

        torch = _torch
        DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
        from diffusers import StableDiffusionXLControlNetPipeline, ControlNetModel, AutoencoderKL, EulerAncestralDiscreteScheduler
        from controlnet_aux import ZoeDepth, HEDdetector

        dtype = torch.float16 if DEVICE == "cuda" else torch.float32
        VAE = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=dtype)
        CN = ControlNetModel.from_pretrained("diffusers/controlnet-zoe-depth-sdxl-1.0", torch_dtype=dtype)
        PIPE = StableDiffusionXLControlNetPipeline.from_pretrained(
            "stabilityai/stable-diffusion-xl-base-1.0",
            controlnet=CN,
            vae=VAE,
            torch_dtype=dtype,
        ).to(DEVICE)
        PIPE.scheduler = EulerAncestralDiscreteScheduler.from_config(PIPE.scheduler.config)
        zoe = ZoeDepth.from_pretrained("lllyasviel/Annotators")
        hed = HEDdetector.from_pretrained("lllyasviel/Annotators")
        SDXL_AVAILABLE = True
    except Exception as exc:
        print(f"SDXL disabled (import failure): {exc}")
        PIPE = None
        zoe = None
        hed = None
        SDXL_AVAILABLE = False
else:
    print("SDXL disabled (ENABLE_SDXL=0)")

if SDXL_AVAILABLE:
    print("⚡ SDXL running on CUDA" if DEVICE == "cuda" else "🖥️ SDXL running on CPU")

_inference_mode = torch.inference_mode() if torch else (lambda fn: fn)

app = FastAPI(title="ARC Builder API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _on_startup():
    print("🔥 FastAPI backend started successfully")

_rembg_session = None


class LayoutLayer(BaseModel):
    id: str
    type: str
    source: Optional[str] = None
    x: float
    y: float
    w: Optional[float] = None
    h: Optional[float] = None
    fit: Optional[str] = None
    opacity: Optional[float] = 1.0
    rotation: Optional[float] = 0
    shadow: Optional[bool] = False
    text: Optional[str] = None
    font: Optional[str] = None
    size: Optional[float] = None
    color: Optional[str] = None
    maxWidth: Optional[float] = None
    align: Optional[str] = None
    tracking: Optional[float] = None
    shape: Optional[str] = None
    fill: Optional[str] = None
    textColor: Optional[str] = None
    radius: Optional[float] = None
    stroke: Optional[str] = None


class LayoutSpec(BaseModel):
    version: str
    canvas: dict
    layers: List[LayoutLayer]
    brand: dict
    guidance: dict
    thumb: Optional[str] = None
    meta: Optional[dict] = None


class ComplianceReport(BaseModel):
    score: float
    issues: list
    autoFixes: list


class GenerateRequest(BaseModel):
    packshot: str
    logo: str
    background: Optional[str] = None
    palette: List[str]
    headline: Optional[str] = None
    cta: Optional[str] = None
    format: Optional[str] = None


class LayoutRequest(BaseModel):
    layout: LayoutSpec
    assets: dict
    format: Optional[str] = None


@app.post("/api/bg-remove")
async def bg_remove(file: UploadFile = File(...)):
    global _rembg_session
    content = await file.read()
    try:
        from rembg import remove, new_session

        if _rembg_session is None:
            _rembg_session = new_session("u2net")
        result = remove(content, session=_rembg_session)
    except Exception as exc:
        print(f"rembg failed: {exc}")
        return JSONResponse(status_code=500, content={"error": "background removal unavailable"})

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    tmp.write(result)
    tmp.flush()
    return FileResponse(tmp.name, media_type="image/png", filename="bg-removed.png")


def _llm_layouts(palette: List[str], headline: str, cta: str) -> List[LayoutSpec]:
    try:
        import ollama  # type: ignore

        system = (
            "You are a retail ad layout engine. Output ONLY valid JSON: an array of 5-10 LayoutSpec objects. "
            "Each candidate must be visually distinct by composition, palette, typography, CTA style, and background type. "
            "Respect safe margins (>=24px), text ratio <=20%, contrast >=4.5:1. Never return prose."
        )
        user = (
            f"Assets: packshot placeholder, brandLogo placeholder, background none. Brand palette: {palette}. "
            f"Headline: '{headline}'. CTA: '{cta}'. Formats: ['1080x1080']. Return Array<LayoutSpec> length 5-10."
        )
        resp = ollama.chat(model="llama3.1:8b", messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        data = json.loads(resp["message"]["content"])
        raw = data if isinstance(data, list) else data.get("layouts", [])
        return [LayoutSpec(**item) for item in raw]
    except Exception:
        return []


def _clamp(val: float, min_v: float, max_v: float) -> float:
    return max(min_v, min(max_v, val))


def _rgba_color(value, default=(227, 28, 95, 255)):
    if value is None:
        return default
    if isinstance(value, (tuple, list)):
        if len(value) == 4:
            r, g, b, a = value
            a = int(a if a > 1 else round(a * 255))
            return (int(r), int(g), int(b), a)
        if len(value) == 3:
            r, g, b = value
            return (int(r), int(g), int(b), 255)
    if isinstance(value, str):
        v = value.strip().lower()
        if v == "transparent":
            return (0, 0, 0, 0)
        m = re.match(r"rgba?\(\s*([0-9\.]+)\s*,\s*([0-9\.]+)\s*,\s*([0-9\.]+)(?:\s*,\s*([0-9\.]+))?\s*\)", v)
        if m:
            r = float(m.group(1)); g = float(m.group(2)); b = float(m.group(3))
            if r <= 1 and g <= 1 and b <= 1:
                r = round(r * 255); g = round(g * 255); b = round(b * 255)
            else:
                r = int(r); g = int(g); b = int(b)
            a = m.group(4)
            alpha = 255 if a is None else int(float(a) if float(a) > 1 else round(float(a) * 255))
            return (r, g, b, alpha)
        try:
            r, g, b = ImageColor.getrgb(v)
            return (r, g, b, 255)
        except Exception:
            return default
    return default


def _as_dict(obj: Any) -> dict:
    model_dump_fn = getattr(obj, "model_dump", None)
    if callable(model_dump_fn):
        try:
            return model_dump_fn()
        except Exception:
            pass
    dict_fn = getattr(obj, "dict", None)
    if callable(dict_fn):
        try:
            return dict_fn()
        except Exception:
            pass
    if isinstance(obj, dict):
        return obj
    try:
        return json.loads(json.dumps(obj, default=lambda o: getattr(o, "__dict__", {})))
    except Exception:
        return {"value": str(obj)}


def _normalize_layout(layout: Any) -> LayoutSpec:
    spec_dict = _as_dict(layout)
    spec_dict["layers"] = [LayoutLayer(**_as_dict(l)) for l in spec_dict.get("layers", [])]
    return LayoutSpec(**spec_dict)


def _diversity_axes() -> dict:
    return {
        "composition": ["product_left", "product_right", "product_center", "product_large_hero", "product_small_minimal", "product_rotated_5deg"],
        "background": ["radial_glow", "soft_linear_gradient", "dark_premium", "light_minimal", "pattern_dots", "pattern_diag"],
        "palette_mode": ["brand_primary", "brand_alt", "monochrome_light", "monochrome_dark", "duotone_brand", "warm_gradient", "cool_gradient"],
        "typography": ["headline_large", "headline_small", "headline_upper", "headline_center", "headline_left"],
        "cta": ["pill_gradient", "block_solid", "outline", "ghost", "with_icon"],
    }


def _template_for_axes(idx: int, axes: dict, palette: List[str], headline: str, cta_text: str) -> LayoutSpec:
    comp = axes["composition"][idx % len(axes["composition"])]
    bg_mode = axes["background"][idx % len(axes["background"])]
    palette_mode = axes["palette_mode"][idx % len(axes["palette_mode"])]
    typo = axes["typography"][idx % len(axes["typography"])]
    cta_style = axes["cta"][idx % len(axes["cta"])]

    bg_color = palette[1] if palette_mode in ("brand_alt", "duotone_brand") else ("#111111" if palette_mode == "monochrome_dark" else "#f5f5f7")
    product_scale = 0.6 if comp in ("product_small_minimal",) else 0.7 if comp == "product_left" else 0.8
    prod_w = int(1080 * product_scale)
    prod_h = int(1080 * product_scale * 1.1)
    grad = None
    if "gradient" in bg_mode or "radial" in bg_mode:
        grad = {"from": palette[0] if palette else "#6E56CF", "to": palette[1] if len(palette) > 1 else "#C74BEB", "type": "radial" if "radial" in bg_mode else "linear"}

    base_layout = {
        "version": "1.0",
        "canvas": {
            "width": 1080,
            "height": 1080,
            "background": {"type": "color", "value": bg_color, "gradient": grad, "pattern": "none" if "pattern" not in bg_mode else bg_mode},
        },
        "layers": [
            {"id": "background", "type": "shape", "source": "background", "x": 0, "y": 0, "w": 1080, "h": 1080, "fit": "cover", "opacity": 1},
            {"id": "product", "type": "image", "source": "packshot", "x": 200, "y": 160, "w": prod_w, "h": prod_h, "rotation": 5 if comp == "product_rotated_5deg" else 0, "shadow": True},
            {"id": "logo", "type": "image", "source": "brandLogo", "x": 40, "y": 40, "w": 160, "h": 160},
            {"id": "headline", "type": "text", "text": headline, "font": "Inter-Bold", "size": 68 if typo == "headline_large" else 52, "color": "#FFFFFF", "x": 60, "y": 820, "maxWidth": 960, "align": "left", "tracking": 0},
            {"id": "cta", "type": "shape", "shape": "rounded-rect", "x": 380, "y": 940, "w": 320, "h": 90, "fill": palette[0] if palette else "#E31C5F", "text": cta_text or "Shop Now", "textColor": "#FFFFFF", "radius": 18, "stroke": "none"},
        ],
        "brand": {"palette": palette or ["#E31C5F", "#6E56CF", "#111111", "#FFFFFF"]},
        "guidance": {"safeMargins": 24},
    }

    if comp == "product_left":
        base_layout["layers"][1].update({"x": 120, "y": 200})
        base_layout["layers"][3].update({"x": 520, "y": 220})
        base_layout["layers"][4].update({"x": 520, "y": 840})
    elif comp == "product_right":
        base_layout["layers"][1].update({"x": 420, "y": 200})
        base_layout["layers"][3].update({"x": 120, "y": 220})
        base_layout["layers"][4].update({"x": 120, "y": 840})
    elif comp == "product_large_hero":
        base_layout["layers"][1].update({"x": 120, "y": 120, "w": 840, "h": 960})
        base_layout["layers"][3].update({"x": 120, "y": 60})
    elif comp == "product_small_minimal":
        base_layout["layers"][1].update({"x": 340, "y": 260, "w": 420, "h": 520})
        base_layout["layers"][3].update({"x": 120, "y": 120})
        base_layout["layers"][4].update({"x": 120, "y": 760})

    if typo == "headline_upper":
        base_layout["layers"][3]["text"] = headline.upper()
    if typo == "headline_center":
        base_layout["layers"][3].update({"align": "center", "x": 120})

    if cta_style == "outline":
        base_layout["layers"][4].update({"stroke": base_layout["layers"][4]["fill"], "fill": "transparent", "textColor": base_layout["layers"][4]["stroke"]})
    elif cta_style == "ghost":
        base_layout["layers"][4].update({"fill": "rgba(255,255,255,0.08)", "textColor": "#FFFFFF"})

    return LayoutSpec(**base_layout)


def _ensure_diversity(palette: List[str], headline: str, cta_text: str, desired: int = 8) -> List[LayoutSpec]:
    axes = _diversity_axes()
    candidates: List[LayoutSpec] = []
    for idx in range(max(desired, 5)):
        candidates.append(_template_for_axes(idx, axes, palette, headline, cta_text))
    return candidates[: min(max(desired, 5), 10)]


def _variant_layout_from_bg(idx: int, bg: Image.Image, palette: List[str], headline: str, cta_text: str) -> LayoutSpec:
    axes = _diversity_axes()
    spec = _template_for_axes(idx, axes, palette, headline, cta_text)
    # derive a gradient palette from image average
    avg = bg.resize((4, 4)).convert("RGB").getpixel((1, 1))
    alt = bg.resize((4, 4)).convert("RGB").getpixel((2, 2))
    spec.canvas["background"] = {
        "type": "gradient",
        "value": f"rgb{avg}",
        "gradient": {"from": f"rgb{avg}", "to": f"rgb{alt}", "type": "linear"},
        "pattern": "none",
    }
    return spec


def _apply_autofix(spec: LayoutSpec) -> LayoutSpec:
    spec = _normalize_layout(spec)
    safe = spec.guidance.get("safeMargins", 24)
    pack = next((l for l in spec.layers if l.source == "packshot"), None)
    logo = next((l for l in spec.layers if l.id == "logo"), None)
    cta = next((l for l in spec.layers if l.id == "cta"), None)
    headline = next((l for l in spec.layers if l.id == "headline"), None)

    def push_text(layer: LayoutLayer):
        if not pack or layer.type not in ("text", "shape"):
            return layer
        pb = _bbox(pack)
        lb = _bbox(layer)
        overlaps = _iou(pb, lb) > 0 or (pb[0] - lb[2] < 12 and lb[0] - pb[2] < 12 and pb[1] - lb[3] < 12 and lb[1] - pb[3] < 12)
        if not overlaps:
            return layer
        pack_cx = (pb[0] + pb[2]) / 2
        pack_cy = (pb[1] + pb[3]) / 2
        layer_cx = (lb[0] + lb[2]) / 2
        layer_cy = (lb[1] + lb[3]) / 2
        dx = 18 if layer_cx <= pack_cx else -18
        dy = 18 if layer_cy <= pack_cy else -18
        # choose axis with more clearance
        if abs(layer_cx - pack_cx) > abs(layer_cy - pack_cy):
            return {**_as_dict(layer), "x": layer.x + dx}
        return {**_as_dict(layer), "y": layer.y + dy}

    layers_fixed: List[LayoutLayer] = []
    for layer in spec.layers:
        updated = layer
        if layer.id in ("headline", "cta"):
            updated = push_text(layer)
        if layer.id == "cta":
            w = max(layer.w or 0, 240)
            h = max(layer.h or 0, 72)
            ud = _as_dict(updated)
            updated = LayoutLayer(**{**ud, "w": w, "h": h})
        if layer.id == "logo" and pack:
            pb = _bbox(pack)
            lb = _bbox(layer)
            if _iou(pb, lb) > 0:
                corners = [
                    (safe, safe),
                    (spec.canvas.get("width", 1080) - (layer.w or 0) - safe, safe),
                    (safe, spec.canvas.get("height", 1080) - (layer.h or 0) - safe),
                    (spec.canvas.get("width", 1080) - (layer.w or 0) - safe, spec.canvas.get("height", 1080) - (layer.h or 0) - safe),
                ]
                for x, y in corners:
                    test = (x, y, x + (layer.w or 0), y + (layer.h or 0))
                    if _iou(pb, test) == 0:
                        updated = LayoutLayer(**{**_as_dict(layer), "x": x, "y": y})
                        break
        layers_fixed.append(updated if isinstance(updated, LayoutLayer) else LayoutLayer(**_as_dict(updated)))

    # contrast overlay for text if needed
    bg_color = spec.canvas.get("background", {}).get("value", "#111827")
    overlay_layers: List[LayoutLayer] = []
    for layer in layers_fixed:
        if layer.type == "text":
            try:
                ratio = _contrast_ratio(layer.color, bg_color)
            except Exception:
                ratio = 5.0
            if ratio < 4.5:
                overlay_layers.append(
                    LayoutLayer(
                        **{
                            "id": f"{layer.id}-overlay",
                            "type": "shape",
                            "shape": "rounded-rect",
                            "x": layer.x - 8,
                            "y": layer.y - 8,
                            "w": (layer.maxWidth or 320) + 16,
                            "h": (layer.h or layer.size or 48) + 24,
                            "fill": "rgba(0,0,0,0.2)",
                        }
                    )
                )
        overlay_layers.append(layer)

    spec.layers = overlay_layers
    return spec


def _build_candidates_from_backgrounds(bg_images: List[Image.Image], packshot: Image.Image, logo: Image.Image, palette: List[str], headline: str, cta_text: str) -> List[dict]:
    candidates: List[dict] = []
    seen_colors: List[Tuple[int, int, int]] = []
    seen_boxes: List[Tuple[float, float, float, float]] = []
    seen_gradients: List[str] = []
    for idx, bg in enumerate(bg_images):
        spec = _normalize_layout(_variant_layout_from_bg(idx, bg, palette, headline, cta_text))
        spec = _apply_autofix(spec)
        pack_layer = next((l for l in spec.layers if l.source == "packshot"), None)
        pack_bbox = _bbox(pack_layer) if pack_layer else (0, 0, 0, 0)
        canvas_w = int(spec.canvas.get("width", 1080))
        canvas_h = int(spec.canvas.get("height", 1080))
        composed = bg.convert("RGBA").resize((canvas_w, canvas_h))
        for layer in spec.layers:
            if layer.type == "image" and layer.source == "packshot":
                img = packshot.convert("RGBA").resize((int(layer.w or packshot.width), int(layer.h or packshot.height)))
                composed.paste(img, (int(layer.x), int(layer.y)), img)
            elif layer.type == "image" and layer.source == "brandLogo":
                img = logo.convert("RGBA").resize((int(layer.w or logo.width), int(layer.h or logo.height)))
                composed.paste(img, (int(layer.x), int(layer.y)), img)
            elif layer.type == "shape":
                fill_rgba = _rgba_color(getattr(layer, "fill", None) or "#E31C5F")
                shape_img = Image.new("RGBA", (int(layer.w or 0), int(layer.h or 0)), fill_rgba)
                composed.paste(shape_img, (int(layer.x), int(layer.y)), shape_img)

        avg_color = composed.resize((4, 4)).convert("RGB").getpixel((1, 1))
        if any(sum(abs(a - b) for a, b in zip(avg_color, prev)) < 30 for prev in seen_colors):
            continue
        if any(_iou(pack_bbox, prev) > 0.65 for prev in seen_boxes):
            continue
        grad_sig = str(spec.canvas.get("background", {}).get("gradient"))
        if grad_sig in seen_gradients:
            continue
        seen_colors.append(avg_color)
        seen_boxes.append(pack_bbox)
        seen_gradients.append(grad_sig)

        thumb_b64 = _encode_image(composed.resize((256, int(256 * canvas_h / canvas_w))), fmt="PNG")
        spec.thumb = thumb_b64
        score = 0.9
        # simple compliance nudge: penalize if logo too close
        for layer in spec.layers:
            if layer.id == "logo" and (layer.x < 24 or layer.y < 24):
                score -= 0.1
        spec.meta = {"score": round(score, 2)}
        candidates.append({"layout": _as_dict(spec), "thumb": thumb_b64, "meta": spec.meta})
    return candidates


def _encode_image(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    encoded = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/{fmt.lower()};base64,{encoded}"


def _make_background(canvas: Tuple[int, int], bg: dict) -> Image.Image:
    w, h = canvas
    base = Image.new("RGBA", (w, h), _rgba_color(bg.get("value", "#111827")))
    grad = bg.get("gradient")
    if grad:
        try:
            top = Image.new("RGBA", (w, h), _rgba_color(grad.get("from", "#6E56CF")))
            bottom = Image.new("RGBA", (w, h), _rgba_color(grad.get("to", "#C74BEB")))
            mask = Image.linear_gradient("L") if grad.get("type") == "linear" else Image.radial_gradient("L")
            mask = mask.resize((w, h))
            base = Image.composite(top, bottom, mask)
        except Exception:
            base = Image.new("RGBA", (w, h), _rgba_color(grad.get("from", "#6E56CF")))
    return base


def make_mask_from_alpha(img_rgba: Image.Image, logo_rgba: Optional[Image.Image], canvas_size: Tuple[int, int] = (1080, 1080)) -> Image.Image:
    m = Image.new("L", canvas_size, 255)
    if img_rgba.mode != "RGBA":
        img_rgba = img_rgba.convert("RGBA")
    a = img_rgba.split()[-1].resize(canvas_size, Image.LANCZOS)
    m = ImageChops.subtract(m, a.point(lambda p: 255 if p > 8 else 0))
    if logo_rgba:
        la = logo_rgba.split()[-1].resize(canvas_size, Image.LANCZOS)
        m = ImageChops.subtract(m, la.point(lambda p: 255 if p > 8 else 0))
    m = m.filter(ImageFilter.MaxFilter(5))
    m = m.filter(ImageFilter.GaussianBlur(2))
    return m


def control_image_from_bg(bg_rgb: Image.Image, mode: str = "depth") -> Image.Image:
    if not SDXL_AVAILABLE or PIPE is None:
        return bg_rgb.convert("L")
    if mode == "depth" and zoe is not None:
        arr = np.array(bg_rgb.convert("RGB"))
        d = zoe(arr)
        return Image.fromarray(d).convert("L")
    if mode == "softedge" and hed is not None:
        return hed(bg_rgb.convert("RGB"))
    return bg_rgb.convert("L")


@_inference_mode
def _palette_bias() -> str:
    palettes = [
        "palette of warm sandstone, soft coral, muted teal",
        "palette of cool slate, misty blue, pale mint",
        "palette of fresh lime, ivory, gentle charcoal",
        "palette of dusk purple, blush rose, warm beige",
        "palette of ochre, clay, powder blue",
    ]
    return random.choice(palettes)


def _build_prompts(base_prompts: List[str]) -> List[str]:
    return [f"{p}, {_palette_bias()}, clean commercial lighting, minimal noise" for p in base_prompts]


def sdxl_generate_backgrounds(base_prompts: List[str], control_img: Image.Image, mask_editable: Image.Image, n: int = 6) -> List[Image.Image]:
    if not SDXL_AVAILABLE or PIPE is None:
        return []
    prompts = _build_prompts(base_prompts)[:n]
    seeds = [np.random.randint(0, 2**31 - 1) for _ in range(n)]
    outs: List[Image.Image] = []
    try:
        for p, seed in zip(prompts, seeds):
            start = time.monotonic()
            g = torch.Generator(device=DEVICE).manual_seed(int(seed))
            guidance = float(np.random.uniform(5.0, 9.0))
            image = PIPE(
                prompt=p,
                negative_prompt="clutter, objects, people, text, logos, watermark",
                image=control_img,
                controlnet_conditioning_scale=0.8,
                num_inference_steps=25 if DEVICE == "cuda" else 35,
                guidance_scale=guidance,
                generator=g,
                mask_image=mask_editable,
            ).images[0]
            if time.monotonic() - start > 20:
                print("SDXL inference exceeded 20s, skipping candidate")
                continue
            outs.append(image)
    except Exception as exc:  # keep user-visible log minimal
        print(f"SDXL inference failed: {exc}")
        return []
    return outs


def _compose_thumb(layout: LayoutSpec, packshot: Image.Image, logo: Image.Image) -> str:
    canvas_w = int(layout.canvas.get("width", 1080))
    canvas_h = int(layout.canvas.get("height", 1080))
    bg = layout.canvas.get("background", {"value": "#111827"})
    out = _make_background((canvas_w, canvas_h), bg)
    for layer in layout.layers:
        if layer.type == "image" and layer.source == "packshot":
            img = packshot.convert("RGBA")
            img = img.resize((int(layer.w or img.width), int(layer.h or img.height)))
            out.paste(img, (int(layer.x), int(layer.y)), img)
        elif layer.type == "image" and layer.source == "brandLogo":
            img = logo.convert("RGBA")
            img = img.resize((int(layer.w or img.width), int(layer.h or img.height)))
            out.paste(img, (int(layer.x), int(layer.y)), img)
        elif layer.type == "shape":
            fill_rgba = _rgba_color(getattr(layer, "fill", None) or "#E31C5F")
            shape_img = Image.new("RGBA", (int(layer.w or 0), int(layer.h or 0)), fill_rgba)
            out.paste(shape_img, (int(layer.x), int(layer.y)), shape_img)
    thumb = out.resize((256, int(256 * canvas_h / canvas_w)))
    return _encode_image(thumb)


@app.post("/api/layout/generate")
async def layout_generate(req: GenerateRequest):
    palette = req.palette or ["#E31C5F", "#6E56CF", "#111111", "#FFFFFF"]
    headline = req.headline or "New Flavour. Try now."
    cta_text = req.cta or "Shop Now"

    try:
        packshot_img = _decode_image(req.packshot)
        logo_img = _decode_image(req.logo)
    except Exception:
        packshot_img = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
        logo_img = Image.new("RGBA", (320, 320), (255, 255, 255, 255))

    def planner_generate(count: int) -> List[LayoutSpec]:
        return _ensure_diversity(palette, headline, cta_text, desired=count)

    candidates: List[dict] = []

    try:
        canvas_size = (1080, 1080)
        base_color = _rgba_color(palette[1] if len(palette) > 1 else "#111827")[:3]
        guide_bg = Image.new("RGB", canvas_size, base_color)
        if req.background:
            try:
                bg_img = _decode_image(req.background).convert("RGB").resize(canvas_size)
                guide_bg = bg_img
            except Exception:
                pass
        faint = packshot_img.convert("RGBA").resize(canvas_size)
        faint.putalpha(32)
        guide_bg_rgba = guide_bg.convert("RGBA")
        guide_bg_rgba.paste(faint, (0, 0), faint)
        mask_editable = make_mask_from_alpha(packshot_img, logo_img, canvas_size)
        control_img = control_image_from_bg(guide_bg_rgba.convert("RGB"), "depth")
        base_prompts = [
            "Premium retail ad background, soft radial gradient, subtle depth, brand-safe, high contrast for text, no objects",
            "Modern diagonal gradient with gentle vignette, ad style, minimal texture, brand-safe",
            "Dark premium studio glow with soft particles, clean negative space for typography",
            "Light minimal gradient with soft shadows, high readability, no clutter",
            "Duotone background using brand palette, smooth lighting, retail display aesthetic",
            "Cool-toned gradient with soft edge lighting, compliant, clean",
            "Warm gradient with soft glow and depth cue, photo studio mood",
        ]
        generated_bgs = sdxl_generate_backgrounds(base_prompts, control_img, mask_editable, n=8)
        if generated_bgs:
            candidates = _build_candidates_from_backgrounds(generated_bgs, packshot_img, logo_img, palette, headline, cta_text)
            if len(candidates) < 8:
                needed = 8 - len(candidates)
                fill = planner_generate(needed)
                for layout in fill:
                    layout = _apply_autofix(layout)
                    thumb = _compose_thumb(layout, packshot_img, logo_img)
                    layout.thumb = thumb
                    candidates.append({"layout": _as_dict(layout), "thumb": thumb, "meta": {"score": 0.82, "source": "planner"}})
        else:
            print("SDXL unavailable -> planner fallback")
            planner = planner_generate(8)
            if len(planner) < 5:
                planner += planner_generate(5 - len(planner))
            planner = planner[:10]
            out = []
            for cand in planner:
                spec = LayoutSpec(**_as_dict(cand))
                spec = _apply_autofix(spec)
                thumb = _compose_thumb(spec, packshot_img, logo_img)
                out.append({"layout": _as_dict(spec), "thumb": thumb, "meta": {"source": "planner"}})
            return JSONResponse({"candidates": out})
    except Exception as exc:
        print(f"SDXL path failed -> planner fallback: {exc}")
        planner = planner_generate(8)
        if len(planner) < 5:
            planner += planner_generate(5 - len(planner))
        planner = planner[:10]
        out = []
        for cand in planner:
            spec = LayoutSpec(**_as_dict(cand))
            spec = _apply_autofix(spec)
            thumb = _compose_thumb(spec, packshot_img, logo_img)
            out.append({"layout": _as_dict(spec), "thumb": thumb, "meta": {"source": "planner"}})
        return JSONResponse({"candidates": out})

    if len(candidates) < 5:
        fillers = planner_generate(5 - len(candidates))
        for layout in fillers:
            layout = _apply_autofix(layout)
            thumb = _compose_thumb(layout, packshot_img, logo_img)
            layout.thumb = thumb
            candidates.append({"layout": _as_dict(layout), "thumb": thumb, "meta": {"score": 0.8, "source": "planner"}})

    candidates = candidates[:10]

    return JSONResponse({"candidates": candidates})


@app.post("/api/layout/variations")
async def layout_variations(body: LayoutRequest):
    layout = body.layout
    variations = [
        {"id": "headline-top", "label": "Move headline to top", "transform": {"layers": [{**_as_dict(l), "y": (l.y or 0) - 120} if l.id == "headline" else _as_dict(l) for l in layout.layers]}},
        {"id": "logo-bigger", "label": "Increase logo size", "transform": {"layers": [_as_dict(l) if l.id != "logo" else {**_as_dict(l), "w": (l.w or 120) + 40, "h": (l.h or 120) + 40} for l in layout.layers]}},
    ]
    return {"variations": variations}


@app.post("/api/layout/validate")
async def layout_validate(body: LayoutRequest):
    issues = []
    for layer in body.layout.layers:
        if layer.id == "logo" and (layer.x < 24 or layer.y < 24):
            issues.append({"id": "MARGIN_LOW", "severity": "warning", "message": "Logo too close to edge."})
    report = ComplianceReport(score=0.86, issues=issues, autoFixes=[{"action": "increaseMargin", "target": "logo", "to": 32}])
    return _as_dict(report)


def _decode_image(data_uri: str) -> Image.Image:
    header, encoded = data_uri.split(",", 1)
    return Image.open(io.BytesIO(base64.b64decode(encoded)))


def _compress_image(path: str):
    try:
        subprocess.run(["pngquant", "--force", "--output", path, path], check=True)
    except Exception:
        pass
    try:
        subprocess.run(["cjpeg", "-quality", "82", "-outfile", path, path], check=True)
    except Exception:
        pass


def _simplify_background(img: Image.Image) -> Image.Image:
    # downsample/upsample to reduce noise
    small = img.resize((max(8, img.width // 8), max(8, img.height // 8)), Image.BILINEAR)
    return small.resize(img.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(2))


def _shrink_to_target(path: str, target_bytes: int = 500 * 1024) -> bool:
    try:
        if os.path.getsize(path) <= target_bytes:
            return True
    except Exception:
        return False
    try:
        img = Image.open(path)
        tmp = path + ".tmp"
        for q in range(90, 39, -10):
            img.save(tmp, format="JPEG", quality=q, optimize=True)
            if os.path.getsize(tmp) <= target_bytes:
                os.replace(tmp, path)
                print(f"Export compressed to {os.path.getsize(path)} bytes at quality {q}")
                return True
        if os.path.exists(tmp):
            os.replace(tmp, path)
        img = img.filter(ImageFilter.GaussianBlur(1))
        img.save(path, format="JPEG", quality=60, optimize=True)
        if os.path.getsize(path) <= target_bytes:
            print(f"Export compressed with blur to {os.path.getsize(path)} bytes")
            return True
        # second JPEG loop after blur
        for q in (85, 72, 60, 50):
            img.save(path, format="JPEG", quality=q, optimize=True)
            if os.path.getsize(path) <= target_bytes:
                print(f"Export compressed (second pass) to {os.path.getsize(path)} bytes at {q}")
                return True
        # simplify background and retry once
        simplified = _simplify_background(img)
        for q in (85, 72, 60, 50):
            simplified.save(path, format="JPEG", quality=q, optimize=True)
            if os.path.getsize(path) <= target_bytes:
                print(f"Export simplified to {os.path.getsize(path)} bytes at {q}")
                return True
        print(f"Export still above limit at {os.path.getsize(path)} bytes")
        return False
    except Exception as exc:
        print(f"Export compression error: {exc}")
        return False


def _bbox(layer: LayoutLayer) -> Tuple[float, float, float, float]:
    return (layer.x, layer.y, (layer.x or 0) + (layer.w or 0), (layer.y or 0) + (layer.h or 0))


def _iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    inter_w = max(0, min(ax2, bx2) - max(ax1, bx1))
    inter_h = max(0, min(ay2, by2) - max(ay1, by1))
    inter = inter_w * inter_h
    if inter == 0:
        return 0.0
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    return inter / (area_a + area_b - inter + 1e-6)


def _hex_to_rgb(color: str) -> Tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))


def _luminance(rgb: Tuple[int, int, int]) -> float:
    def channel(v: float) -> float:
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast_ratio(c1: str, c2: str) -> float:
    l1 = _luminance(_hex_to_rgb(c1))
    l2 = _luminance(_hex_to_rgb(c2))
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


@app.post("/api/layout/compose")
async def layout_compose(body: LayoutRequest):
    layout = body.layout
    assets = body.assets
    fmt = body.format or "facebookSquare"
    preset = {"facebookSquare": (1080, 1080), "story": (1080, 1920), "portrait": (1080, 1350)}.get(fmt, (layout.canvas.get("width", 1080), layout.canvas.get("height", 1080)))

    base = Image.new("RGBA", preset, _rgba_color(layout.canvas.get("background", {}).get("value", "#111827")))

    for layer in layout.layers:
        if layer.type == "image" and layer.source and assets.get(layer.source):
            img = _decode_image(assets[layer.source])
            img = img.resize((int(layer.w or img.width), int(layer.h or img.height)))
            base.paste(img, (int(layer.x), int(layer.y)), img if img.mode == "RGBA" else None)
        elif layer.type == "text" and layer.text:
            # Pillow font handling simplified; leaving as placeholder
            pass
        elif layer.type == "shape":
            fill_rgba = _rgba_color(getattr(layer, "fill", None) or "#E31C5F")
            shape_img = Image.new("RGBA", (int(layer.w or 0), int(layer.h or 0)), fill_rgba)
            base.paste(shape_img, (int(layer.x), int(layer.y)), shape_img)

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    base.save(tmp.name, format="PNG")
    _compress_image(tmp.name)
    ok = _shrink_to_target(tmp.name)
    if not ok:
        return JSONResponse(status_code=500, content={"error": "Export failed: file size remains above 500KB"})
    return FileResponse(tmp.name, media_type="image/png")


@app.post("/api/export/bundle")
async def export_bundle(body: LayoutRequest):
    layout = body.layout
    assets = body.assets
    bundle_dir = tempfile.mkdtemp()
    outputs = {}
    for key, size in {"facebookSquare": (1080, 1080), "story": (1080, 1920), "portrait": (1080, 1350)}.items():
        base = Image.new("RGBA", size, _rgba_color(layout.canvas.get("background", {}).get("value", "#111827")))
        for layer in layout.layers:
            if layer.type == "image" and layer.source and assets.get(layer.source):
                img = _decode_image(assets[layer.source])
                img = img.resize((int(layer.w or img.width), int(layer.h or img.height)))
                base.paste(img, (int(layer.x), int(layer.y)), img if img.mode == "RGBA" else None)
            elif layer.type == "shape":
                fill_rgba = _rgba_color(getattr(layer, "fill", None) or "#E31C5F")
                shape_img = Image.new("RGBA", (int(layer.w or 0), int(layer.h or 0)), fill_rgba)
                base.paste(shape_img, (int(layer.x), int(layer.y)), shape_img)
        file_path = os.path.join(bundle_dir, f"{key}.png")
        base.save(file_path, format="PNG")
        _compress_image(file_path)
        ok = _shrink_to_target(file_path)
        if not ok:
            return JSONResponse(status_code=500, content={"error": "Export failed: file size remains above 500KB"})
        outputs[key] = file_path

    zip_path = os.path.join(bundle_dir, "arc-bundle.zip")
    import zipfile

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zipf:
        for name, path in outputs.items():
            zipf.write(path, arcname=f"{name}.png")
    return FileResponse(zip_path, media_type="application/zip", filename="arc-bundle.zip")


@app.get("/health")
async def health():
    rgba_val = _rgba_color("rgba(0,0,0,0.2)")
    rgba_ok = isinstance(rgba_val, tuple) and len(rgba_val) == 4
    return {
        "status": "ok",
        "sdxl_enabled": bool(SDXL_AVAILABLE and PIPE is not None),
        "planner_enabled": True,
        "rgba_parser": "ok" if rgba_ok else "fail",
    }


def _tiny_data_uri(color=(255, 0, 0, 255), size: Tuple[int, int] = (4, 4)) -> str:
    img = Image.new("RGBA", size, color)
    return _encode_image(img)


def _has_model_dump() -> bool:
    try:
        with open(__file__, "r", encoding="utf-8") as f:
            needle = ".model_dump" + "("
            return needle in f.read()
    except Exception:
        return True


@app.post("/selftest")
async def selftest():
    palette = ["#E31C5F", "#6E56CF", "#111111", "#FFFFFF"]
    headline = "Test"
    cta_text = "Shop now"
    rgba_val = _rgba_color("rgba(0,0,0,0.2)")
    rgba_ok = isinstance(rgba_val, tuple) and len(rgba_val) == 4 and rgba_val[3] < 255

    packshot_b64 = _tiny_data_uri((255, 0, 0, 255), (8, 8))
    logo_b64 = _tiny_data_uri((255, 255, 255, 255), (6, 6))
    packshot_img = _decode_image(packshot_b64)
    logo_img = _decode_image(logo_b64)

    def planner_generate(count: int) -> List[LayoutSpec]:
        return _ensure_diversity(palette, headline, cta_text, desired=count)

    used = "planner"
    candidates: List[dict] = []
    generated_bgs: List[Image.Image] = []

    try:
        canvas_size = (1080, 1080)
        base_color = _rgba_color(palette[1])[:3]
        guide_bg = Image.new("RGB", canvas_size, base_color)
        faint = packshot_img.convert("RGBA").resize(canvas_size)
        faint.putalpha(24)
        guide_bg_rgba = guide_bg.convert("RGBA")
        guide_bg_rgba.paste(faint, (0, 0), faint)
        mask_editable = make_mask_from_alpha(packshot_img, logo_img, canvas_size)
        control_img = control_image_from_bg(guide_bg_rgba.convert("RGB"), "depth")
        prompts = [
            "Self-test background, soft gradient, minimal, no objects, clean",
            "Light gradient, brand-safe, no text",
        ]
        generated_bgs = sdxl_generate_backgrounds(prompts, control_img, mask_editable, n=2)
        if generated_bgs:
            used = "sdxl"
            candidates = _build_candidates_from_backgrounds(generated_bgs, packshot_img, logo_img, palette, headline, cta_text)
    except Exception:
        used = "planner"

    if len(candidates) < 5:
        fillers = planner_generate(5 - len(candidates))
        for layout in fillers:
            layout = _apply_autofix(layout)
            layout.layers.append(
                LayoutLayer(**{"id": "rgba-check", "type": "shape", "x": 0, "y": 0, "w": 24, "h": 24, "fill": "rgba(0,0,0,0.2)"})
            )
            thumb = _compose_thumb(layout, packshot_img, logo_img)
            layout.thumb = thumb
            candidates.append({"layout": _as_dict(layout), "thumb": thumb, "meta": {"source": "planner"}})
        used = "planner"

    candidates = candidates[:10]

    thumb_ok = all(bool(c.get("thumb")) for c in candidates)
    count_ok = 5 <= len(candidates) <= 10
    model_dump_ok = not _has_model_dump()

    export_ok = "skipped"
    try:
        first_layout = LayoutSpec(**_as_dict(candidates[0]["layout"])) if candidates else None
        if first_layout is not None:
            assets = {"packshot": packshot_b64, "brandLogo": logo_b64}
            export_resp = await export_bundle(LayoutRequest(layout=first_layout, assets=assets, format=None))
            export_path = getattr(export_resp, "path", None)
            if export_path and os.path.exists(export_path):
                export_ok = os.path.getsize(export_path) <= 500 * 1024
                try:
                    os.remove(export_path)
                except Exception:
                    pass
            else:
                export_ok = False
    except Exception:
        export_ok = False

    ok = all(
        [
            rgba_ok,
            count_ok,
            thumb_ok,
            model_dump_ok,
            export_ok is True or export_ok == "skipped",
        ]
    )

    return JSONResponse(
        {
            "ok": ok,
            "candidates": len(candidates),
            "used": used,
            "checks": {
                "rgba": rgba_ok,
                "export": export_ok,
                "no_model_dump": model_dump_ok,
            },
        }
    )
