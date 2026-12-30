# My Tuition Room — Implementation Plan

Private, GPU-first, all-Docker AI tuition teacher for a CBSE Class 7 learner in Kerala.

## Inspection findings (2026-12-29)

| Item | Result |
| --- | --- |
| Workspace | `D:\Class` was empty. Project lives at the workspace root. |
| OS | Windows 11 Pro N, 10.0.26300 |
| CPU | AMD Ryzen 5 5600, 6 cores / 12 threads |
| System RAM | 8,118 MB physical. About 2.0 GB free at inspection. Committed virtual memory was already high. |
| GPU | NVIDIA RTX 2000 Ada Generation, WDDM, 16,380 MiB dedicated VRAM, compute capability 8.9, driver 621.47, CUDA UMD 13.5. ~890 MiB dedicated VRAM in use. nvidia-smi reports ~12.3 GB shared GPU memory in use (WDDM shared, not dedicated). |
| WSL | WSL 3.0.5.0, default version 2. `docker-desktop` is running from `D:\Docker\wsl\main`. No `%USERPROFILE%\.wslconfig`. |
| Docker | Desktop installed. Client 29.10.2, Compose v5.8.1. WSL disks relocated to `D:\Docker\wsl`. Existing `mtr-*` images, containers, and volumes preserved. |
| Disk | After the move, C: had about 16 GB free. D: still has hundreds of GB free. |
| Native tools | Python 3.12.10, Node v26.15.0, Git present. Not required at runtime. Native Ollama, Tesseract, ffmpeg not found. |
| Existing AI services | `mtr-n8n` and `mtr-qdrant` remain Created. `mtr-ollama` is Exited. Volumes `mtr_mtr_*` were preserved. Tuition Compose project `my-tuition-room` is running; only `127.0.0.1:8080` is published. |

Constraints followed: do not modify `.wslconfig` without permission; do not download large models or the CUDA smoke-test image without permission; do not delete existing Docker volumes; do not publish Ollama, Qdrant, or speech.

## Architecture

One private Compose network. Only `127.0.0.1:8080` is published by default.

- **app** — FastAPI + compiled React, SQLite, parser, deterministic evaluator, GPU job scheduler client
- **n8n** — SQLite, concurrency 1, execution payload retention off
- **qdrant** — disk-backed, CPU search, no GPU
- **ollama** — NVIDIA GPU, one loaded model, one parallel request
- **speech** — faster-whisper + MMS-TTS, lazy mutually exclusive GPU loading
- **ocr** — optional profile, CPU Tesseract, never started during class
- **init** — profile for model/voice downloads after parent permission

Persistent bind mounts under `D:\Class\data` so books, SQLite, vectors, n8n, and models stay on the large SSD.

## Milestones

1. **M0 Inspect + plan** — done after this file.
2. **M1 Packaging skeleton** — Compose, pinned images, scripts, WSL example, env example.
3. **M2 Library + retrieval** — parent PIN area, import, parse, chunk, FTS, Qdrant, chapter map.
4. **M3 Text classroom (slice 1)** — lesson plan, n8n workflows, Ollama tutor/evaluator, state machine, resume.
5. **M4 Speech + interruptions (slice 2)** — STT/TTS service, captions, barge-in, doubt stack.
6. **M5 Subjects, board, avatar, reports (slice 3)** — profiles, KaTeX/number line, SVG teacher, dashboard.
7. **M6 Tests + doctor** — unit/integration/Playwright, GPU/memory diagnostics, README commands.

## Model policy

- Default LLM candidate: `qwen2.5:7b-instruct-q4_K_M` (4.7 GB). Low-memory alternative: `qwen2.5:3b-instruct`.
- Embeddings: `bge-m3` (1.2 GB).
- STT: faster-whisper `small`, CUDA, `int8_float16`.
- GPU TTS: `facebook/mms-tts-eng`, `facebook/mms-tts-hin`, `facebook/mms-tts-mal` (CC-BY-NC 4.0, personal non-commercial use). Captions always available. CPU Piper only with explicit parent opt-in.
- No model download until the parent confirms.

## Memory / GPU policy

- Sequential GPU jobs. Unload idle models. Refuse work above VRAM admission threshold.
- Reject silent CPU offload. Parent may opt into CPU mode explicitly.
- Keep Windows responsive; treat swap as a warning.

## Live bring-up (2026-12-29)

- CUDA visible in Docker. Models present: `qwen2.5:7b-instruct-q4_K_M`, `bge-m3`, Whisper small, MMS-TTS en/hi/ml caches.
- Live fixture Integers class ran through n8n + Ollama GPU. A correct typed answer advanced the lesson.
- Host RAM/swap pressure remains the main runtime risk on this 8 GB PC.

## Remaining parent decisions

1. Optional `.wslconfig` (example provided; not applied).
2. Supply the child's textbook before a real Chapter 1 class.
