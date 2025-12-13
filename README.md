# ARC Builder – AI-Powered Retail Ad Designer

Full-stack demo for retail-media creative generation. Frontend: React + Vite + Tailwind + Framer Motion + Konva + Zustand (TypeScript). Backend: FastAPI with rembg, Pillow, optional Ollama for LLM, pngquant/mozjpeg hooks for compression.

## Features
- Asset upload (packshot, logo, background), palette capture
- Konva canvas with safe margins, zoom, multi-format presets
- AI layout suggestions (Ollama) with rule-based fallback templates
- Similar creative variations (JSON transforms)
- Compliance checker + auto-fix suggestions (margin/text/contrast placeholders)
- Exports: PNG/JPEG per format and ZIP bundle, compression loop targeting <500KB
- Background removal via `rembg`

## Frontend (Vite)
```sh
cd frontend
npm install
npm run dev
```
Proxy hits backend at `http://localhost:8000` for `/api/*`.

## Backend (FastAPI)
```sh
cd backend
python -m venv .venv
. .venv/Scripts/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Install optional tools for better compression: `pngquant`, `mozjpeg` (`cjpeg`).

### Render (no GPU / free tier)
- SDXL/torch is **off by default**. Deploy with env `ENABLE_SDXL=0` (default) and start command `uvicorn backend.main:app --host 0.0.0.0 --port 10000`.
- To enable SDXL on a paid/GPU plan, set `ENABLE_SDXL=1` and install a matching PyTorch build for your CPU/GPU (see https://pytorch.org/get-started/locally/). If torch/diffusers import fails, the app will automatically fall back to the planner-only path.

### Quick PowerShell workflow
1. `cd backend; python -m venv .venv; . .venv/Scripts/activate; pip install -r requirements.txt`
2. `uvicorn main:app --reload --port 8000`
3. In new shell: `cd frontend; npm install; npm run dev`
4. Backend tests: `cd backend; pytest -q`
5. E2E tests: `cd frontend; npx playwright install; npm run test:e2e`

### Ollama (optional AI)
- Install Ollama and pull a local model, e.g. `ollama pull llama3.1:8b` or `mixtral:8x7b`.
- The backend falls back to rule-based templates if the model is unavailable.

## Demo Script
1) Upload packshot
2) Remove background (via /api/bg-remove)
3) Generate AI layouts
4) Select layout
5) Run compliance → Auto-Fix
6) Resize for FB/IG formats
7) Export ZIP bundle
8) Showcase UI polish + smooth animations

## API Endpoints
- `POST /api/bg-remove` → background removal (rembg)
- `POST /api/layout/generate` → 5 LayoutSpec JSONs (LLM or fallback)
- `POST /api/layout/variations` → similar creative transforms
- `POST /api/layout/validate` → ComplianceReport
- `POST /api/layout/compose` → Pillow composition + compression
- `POST /api/export/bundle` → ZIP of multi-format outputs
- `GET /health` → status, SDXL flag, planner flag, rgba parser check
- `POST /selftest` → internal smoke (candidates, rgba, export, model_dump scan)

## Notes
- Contrast/text-area/product-occlusion checks are stubbed; extend with real pixel ops (Pillow/numpy) as needed.
- Compression loop calls external pngquant/mozjpeg if present; otherwise saves PNG.
- UI uses dark glass panels, gradients, focus rings, and keyboard-friendly controls.

## Curl smokes
- Health: `curl -s http://127.0.0.1:8000/health | jq`
- Selftest: `curl -s -X POST http://127.0.0.1:8000/selftest | jq`
- Generate (replace PACK/LOGO with base64):
	```
	curl -s -X POST http://127.0.0.1:8000/api/layout/generate ^
		-H "Content-Type: application/json" ^
		-d "{ \"packshot\":\"data:image/png;base64,PACK...\", \"logo\":\"data:image/png;base64,LOGO...\", \"headline\":\"Test\", \"cta\":\"Shop now\", \"format\":\"1080x1080\", \"palette\":[\"#E31C5F\",\"#6E56CF\",\"#111111\",\"#FFFFFF\"] }" | jq '.candidates|length'
	```
