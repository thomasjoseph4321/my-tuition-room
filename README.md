# My Tuition Room

Private local AI tuition teacher for a CBSE Class 7 learner. Teacher-led spoken class, parent-supplied books, all services in Docker.

## Local URLs

- Classroom: http://127.0.0.1:8080
- Optional n8n admin (loopback only): enable `docker-compose.n8n-admin.yml`, then http://127.0.0.1:5678

Ollama, Qdrant, and speech are **not** published to the host.

## This PC (inspected 2026-12-29)

- Windows 11 Pro N, 8 GB RAM, Ryzen 5 5600
- NVIDIA RTX 2000 Ada Generation, 16 GB dedicated VRAM, compute 8.9, driver 621.47
- Docker Desktop with WSL 2 backend installed
- Docker WSL disks live at `D:\Docker\wsl` (`CustomWslDistroDir` / `DataFolder`). C: leftover `docker_data.vhdx` was removed after the D: copy was verified live.
- App data is bind-mounted under `D:\Class\data`.

## Windows PowerShell

```powershell
cd D:\Class
.\scripts\windows\doctor.ps1
.\scripts\windows\setup.ps1
# Start Docker Desktop first if the engine is stopped.
.\scripts\windows\start.ps1
```

GPU checks:

```powershell
nvidia-smi
wsl --status
docker compose version
```

CUDA smoke test (asks before downloading the image):

```powershell
.\scripts\windows\cuda-smoke.ps1
```

Model download (asks before pulling ~6 GB of Ollama weights):

```powershell
.\scripts\windows\download-models.ps1
```

Stop without deleting data:

```powershell
.\scripts\windows\stop.ps1
```

## Upload a textbook

1. Open http://127.0.0.1:8080/parent
2. Set a PIN
3. Import PDF, DOCX, TXT, Markdown, or paste notes
4. Preview extracted headings
5. Approve and index

## Start Chapter 1

Home → Mathematics → Chapter 1 (title comes from the book, not a hardcoded name) → **Start class**.

Demo fixtures are preloaded for Integers, plant nutrition, Hindi reading, and English grammar. They are original teaching material, not a substitute for the child's textbook.

## Models and voices

- LLM candidate: `qwen2.5:7b-instruct-q4_K_M`
- Low-memory alternative: `qwen2.5:3b-instruct`
- Embeddings: `bge-m3`
- STT: faster-whisper `small`, CUDA, `int8_float16`
- GPU TTS: Facebook MMS-TTS English / Hindi / Malayalam, **CC-BY-NC 4.0** (personal non-commercial use)
- Captions always work. CPU TTS/OCR only after explicit parent opt-in.

Normal mode never silently falls back to CPU inference.

## Architecture

```mermaid
flowchart TB
  Browser[Browser 127.0.0.1:8080] --> App[FastAPI + React]
  App --> SQLite[(SQLite)]
  App --> N8N[n8n]
  App --> Qdrant[Qdrant]
  N8N --> App
  N8N --> Ollama[Ollama GPU]
  App --> Speech[Speech GPU]
```

## WSL memory

See `examples/wslconfig.example`. Do not overwrite an existing `.wslconfig` without review. Restarting WSL is required after a change.

## Tests

Host fixture tests (not live GPU tests):

```powershell
python -m pytest tests/unit tests/integration -q
```

Recorded on 2026-12-29: **13 passed**. These used `TUITION_TEACHER_MODE=fixture` and did not call Ollama, Qdrant, n8n, or the microphone.

Live Docker measurements on 2026-12-29:

- Stack healthy at http://127.0.0.1:8080 with `teacher_mode=live` and `cpu_mode=false`.
- Browser path: home cards → Mathematics → Integers → Start class → live teacher caption and question → typed answer accepted → objective 2.
- `ollama ps`: `qwen2.5:7b-instruct-q4_K_M` **100% GPU**.
- Speech `/status`: CUDA Whisper/TTS path, CPU speech not opted in. Intro TTS succeeded. WebM STT decode ran on CUDA.
- Dedicated VRAM during class with Qwen loaded: about 5.3–5.8 GiB of 16380 MiB.
- Host remains tight: 8 GB Windows RAM, WSL 3.8 GiB RAM + 1 GiB swap.

Classroom microphone capture, Playwright, a 15-minute lesson, and Malayalam/Hindi ear checks were **not run**.

## Offline class

After images, models, and voices are cached, class should run without network. First setup needs network.

## Limitations

- Host RAM is 8 GB. WSL sees about 3.8 GiB RAM and 1 GiB swap. First Qwen load can be slow and can fail if speech still holds host memory.
- `.wslconfig` has not been applied.
- MMS-TTS Malayalam/Hindi quality must be checked by ear; captions are the fallback.
- Shared WDDM GPU memory is not dedicated VRAM and is not used as a success criterion.
- The child's textbook is not imported yet. Fixture chapters are demo material only.
- `.\scripts\windows\start.ps1` rebuilds images with `docker compose up -d --build`.
