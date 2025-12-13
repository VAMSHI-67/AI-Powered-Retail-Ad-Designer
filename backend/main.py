import base64
import io
import json
import os
import random
import tempfile
import time
import subprocess
from typing import List, Optional, Tuple, Any
import re
import zipfile

import numpy as np
from fastapi import FastAPI, File, UploadFile, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from PIL import Image, ImageChops, ImageFilter, ImageColor
from rembg import new_session

# --- SDXL optional setup ---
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
        from diffusers import (
            StableDiffusionXLControlNetPipeline,
            ControlNetModel,
            AutoencoderKL,
            EulerAncestralDiscreteScheduler,
        )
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

_inference_mode = torch.inference_mode() if torch else (lambda fn: fn)

# --- FastAPI app ---
app = FastAPI(title="ARC Builder API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# rembg session initialized once (Render needs this)
REMBG_SESSION = None


@app.on_event("startup")
async def _on_startup():
    global REMBG_SESSION
    try:
        REMBG_SESSION = new_session(model_name="u2net")
    except Exception as exc:
        print(f"rembg session init failed: {exc}")
        REMBG_SESSION = None
    print("🔥 FastAPI backend started successfully")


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
        return dict(obj)
    except Exception:
        return {}


def _encode_image(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    encoded = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/{fmt.lower()};base64,{encoded}"


def load_rgba(image_bytes: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    return img


def _decode_image(data_uri: str) -> Image.Image:
    if not data_uri or "," not in data_uri:
        raise ValueError("invalid data uri")
    _, encoded = data_uri.split(",", 1)
    return load_rgba(base64.b64decode(encoded))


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
    except Exception as exc:
        print(f"SDXL inference failed: {exc}")
        return []
    return outs


def _ensure_diversity(palette: List[str], headline: str, cta: str, desired: int = 8) -> List[LayoutSpec]:
    layers_base = [
        LayoutLayer(id="background", type="shape", x=0, y=0, w=1080, h=1080, fill=palette[1] if len(palette) > 1 else "#111827"),
        LayoutLayer(id="packshot", type="image", source="packshot", x=360, y=320, w=360, h=360),
        LayoutLayer(id="logo", type="image", source="brandLogo", x=48, y=48, w=180, h=180),
        LayoutLayer(id="headline", type="text", text=headline, x=96, y=740, size=68, color=palette[3] if len(palette) > 3 else "#FFFFFF"),
        LayoutLayer(id="cta", type="shape", x=96, y=860, w=280, h=96, fill=palette[0] if palette else "#E31C5F"),
    ]
    variants: List[LayoutSpec] = []
    for i in range(desired):
        dx = random.randint(-60, 60)
        dy = random.randint(-80, 80)
        layers = []
        for l in layers_base:
            d = l.model_dump()
            if l.id == "packshot":
                d["x"] = _clamp(l.x + dx, 120, 520)
                d["y"] = _clamp(l.y + dy, 240, 520)
            elif l.id == "logo":
                d["x"] = _clamp(l.x + dx // 2, 24, 900)
                d["y"] = _clamp(l.y + dy // 2, 24, 300)
            elif l.id == "headline":
                d["y"] = _clamp(l.y + dy, 560, 820)
            elif l.id == "cta":
                d["y"] = _clamp(l.y + dy, 820, 920)
            layers.append(LayoutLayer(**d))
        variants.append(
            LayoutSpec(
                version="1.0",
                canvas={"width": 1080, "height": 1080, "background": {"value": palette[1] if len(palette) > 1 else "#111827"}},
                layers=layers,
                brand={"palette": palette},
                guidance={"cta": cta},
                thumb=None,
                meta={},
            )
        )
    return variants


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


def _build_candidates_from_backgrounds(
    bgs: List[Image.Image],
    packshot_img: Image.Image,
    logo_img: Image.Image,
    palette: List[str],
    headline: str,
    cta_text: str,
) -> List[dict]:
    candidates: List[dict] = []
    for bg in bgs:
        spec = _ensure_diversity(palette, headline, cta_text, desired=1)[0]
        spec.canvas["background"] = {"value": "#111827"}
        thumb = _compose_thumb(spec, packshot_img, logo_img, override_bg=bg)
        spec.thumb = thumb
        spec.meta = {"score": 0.9}
        candidates.append({"layout": _as_dict(spec), "thumb": thumb, "meta": spec.meta})
    return candidates


def _apply_autofix(spec: LayoutSpec) -> LayoutSpec:
    for layer in spec.layers:
        if layer.id == "logo":
            layer.x = max(layer.x, 24)
            layer.y = max(layer.y, 24)
    return spec


def _compose_thumb(layout: LayoutSpec, packshot: Image.Image, logo: Image.Image, override_bg: Optional[Image.Image] = None) -> str:
    canvas_w = int(layout.canvas.get("width", 1080))
    canvas_h = int(layout.canvas.get("height", 1080))
    bg = layout.canvas.get("background", {"value": "#111827"})
    out = _make_background((canvas_w, canvas_h), bg) if override_bg is None else override_bg.convert("RGBA")
    out = out.resize((canvas_w, canvas_h))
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


@app.post("/api/bg-remove")
async def bg_remove(file: UploadFile = File(...)):
    global REMBG_SESSION
    content = await file.read()
    if REMBG_SESSION is None:
        try:
            REMBG_SESSION = new_session(model_name="u2net")
        except Exception as exc:
            print(f"rembg init failed: {exc}")
            return JSONResponse(status_code=500, content={"error": "background removal unavailable"})
    try:
        from rembg import remove

        result = remove(content, session=REMBG_SESSION)
    except Exception as exc:
        print(f"rembg failed: {exc}")
        return JSONResponse(status_code=500, content={"error": "background removal unavailable"})
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    tmp.write(result)
    tmp.flush()
    return FileResponse(tmp.name, media_type="image/png", filename="bg-removed.png")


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


def compose_layers(layout: LayoutSpec, assets: dict, fmt: str) -> Image.Image:
    preset = {
        "facebookSquare": (1080, 1080),
        "story": (1080, 1920),
        "portrait": (1080, 1350),
        "post_1x1": (1080, 1080),
        "story_9x16": (1080, 1920),
        "landscape_16x9": (1280, 720),
    }.get(fmt, (layout.canvas.get("width", 1080), layout.canvas.get("height", 1080)))

    base = Image.new("RGBA", preset, _rgba_color(layout.canvas.get("background", {}).get("value", "#111827")))

    for layer in layout.layers:
        if layer.type == "image" and layer.source and assets.get(layer.source):
            img = _decode_image(assets[layer.source])
            img = img.resize((int(layer.w or img.width), int(layer.h or img.height)))
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            base.paste(img, (int(layer.x), int(layer.y)), img)
        elif layer.type == "text" and layer.text:
            # Placeholder: text rendering could be added with PIL ImageDraw + fonts
            pass
        elif layer.type == "shape":
            fill_rgba = _rgba_color(getattr(layer, "fill", None) or "#E31C5F")
            shape_img = Image.new("RGBA", (int(layer.w or 0), int(layer.h or 0)), fill_rgba)
            base.paste(shape_img, (int(layer.x), int(layer.y)), shape_img)

    return base


@app.post("/api/layout/compose")
async def layout_compose(body: LayoutRequest):
    layout = body.layout
    assets = body.assets
    fmt = body.format or "facebookSquare"
    try:
        composed = compose_layers(layout, assets, fmt)
        buf = io.BytesIO()
        composed.save(buf, format="PNG")
        buf.seek(0)
        return Response(content=buf.getvalue(), media_type="image/png")
    except Exception as exc:
        print(f"compose failed: {exc}")
        return JSONResponse(status_code=500, content={"error": "composition failed"})


@app.post("/api/export/bundle")
async def export_bundle(body: LayoutRequest):
    layout = body.layout
    assets = body.assets

    bundle_dir = tempfile.mkdtemp()
    outputs = {}
    formats = {
        "post_1x1": (1080, 1080),
        "story_9x16": (1080, 1920),
        "landscape_16x9": (1280, 720),
    }

    # Save layer assets
    layer_paths = {}
    for key in ("packshot", "brandLogo", "background"):
        if assets.get(key):
            try:
                img = _decode_image(assets[key])
                path = os.path.join(bundle_dir, f"{key}.png")
                img.save(path, format="PNG")
                layer_paths[key] = path
            except Exception:
                pass

    # Compose per format
    for fmt_key in formats:
        try:
            composed = compose_layers(layout, assets, fmt_key)
            buf = io.BytesIO()
            composed.save(buf, format="PNG")
            buf.seek(0)
            path = os.path.join(bundle_dir, f"{fmt_key}.png")
            with open(path, "wb") as f:
                f.write(buf.getvalue())
            outputs[fmt_key] = path
        except Exception as exc:
            print(f"compose {fmt_key} failed: {exc}")

    # Default final image (use post_1x1 or first available)
    final_path = outputs.get("post_1x1") or next(iter(outputs.values()), None)

    meta = {
        "formats": list(outputs.keys()),
        "layout": _as_dict(layout),
    }
    meta_path = os.path.join(bundle_dir, "metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    text_json_path = os.path.join(bundle_dir, "text.json")
    with open(text_json_path, "w", encoding="utf-8") as f:
        json.dump({"layers": [_as_dict(l) for l in layout.layers]}, f, ensure_ascii=False, indent=2)

    zip_path = os.path.join(bundle_dir, "arc-bundle.zip")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zipf:
        # formats
        for name, path in outputs.items():
            zipf.write(path, arcname=f"formats/{name}.png")
        # layers
        for name, path in layer_paths.items():
            zipf.write(path, arcname=f"layers/{name}.png")
        # metadata and text
        zipf.write(meta_path, arcname="metadata.json")
        zipf.write(text_json_path, arcname="layers/text.json")
        # final.png
        if final_path:
            zipf.write(final_path, arcname="final.png")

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


@app.post("/selftest")
async def selftest():
    palette = ["#E31C5F", "#6E56CF", "#111111", "#FFFFFF"]
    headline = "Test"
    cta_text = "Shop now"
    rgba_val = _rgba_color("rgba(0,0,0,0.2)")
    rgba_ok = isinstance(rgba_val, tuple) and len(rgba_val) == 4 and rgba_val[3] < 255

    packshot_b64 = _encode_image(Image.new("RGBA", (8, 8), (255, 0, 0, 255)))
    logo_b64 = _encode_image(Image.new("RGBA", (6, 6), (255, 255, 255, 255)))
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

    export_ok = "skipped"
    try:
        first_layout = LayoutSpec(**_as_dict(candidates[0]["layout"])) if candidates else None
        if first_layout is not None:
            assets = {"packshot": packshot_b64, "brandLogo": logo_b64}
            export_resp = await export_bundle(LayoutRequest(layout=first_layout, assets=assets, format=None))
            export_path = getattr(export_resp, "path", None)
            if export_path and os.path.exists(export_path):
                export_ok = os.path.getsize(export_path) > 0
                try:
                    os.remove(export_path)
                except Exception:
                    pass
    except Exception as exc:
        export_ok = f"fail: {exc}"

    return {
        "used": used,
        "rgba_ok": rgba_ok,
        "thumb_ok": thumb_ok,
        "count_ok": count_ok,
        "export_ok": export_ok,
    }
