# TASKS.md — My Tuition Room

## Current status

- Source for the all-Docker tuition stack is in `D:\Class`.
- Docker Compose stack is **running**. Classroom: http://127.0.0.1:8080
- Existing `mtr-*` containers/images/volumes were preserved. `mtr-ollama` is stopped, not deleted.
- Docker Desktop WSL data lives at `D:\Docker\wsl`.
- Host fixture tests: **13 passed** on 2026-12-29. These are not live GPU tests.
- Live Docker classroom measured on 2026-12-29:
  - Home subject cards, Integers chapter, Start class, captions, source chip, typed answer.
  - n8n `tutor-turn` called Ollama `/api/chat` and app `/internal/validate-turn`.
  - `ollama ps` showed `qwen2.5:7b-instruct-q4_K_M` at **100% GPU**.
  - Intro English TTS returned 200. Speech `/status` reported `device=cuda`, `cuda=true`, `allow_cpu=false`.
  - Typed answer `Zero is in the middle of the number line.` was stored as `correct` and the class advanced to objective 2.
  - WebM decode + Whisper STT ran on CUDA. The sine-tone clip returned empty text, which is expected.
- `.wslconfig` was not applied.

## Measured resources (2026-12-29)

- GPU: RTX 2000 Ada, 16380 MiB dedicated. During a live class with Qwen and English TTS loaded, `nvidia-smi` dedicated use was about 5.3–5.8 GiB.
- After Qwen unload and Whisper load, dedicated use was 1174 MiB.
- Host RAM: 8118 MB Windows visible. WSL sees 3879 MiB RAM and 1024 MiB swap. Swap was partly or fully used while models were loaded.
- First Qwen load can exceed two minutes and can fail with `Cannot allocate memory` if speech still holds about 1.2 GiB host RAM.
- Ollama GPU discovery timed out once at 30s during this session, then later loaded 100% GPU.

## Blockers

- [x] Docker Desktop engine running after the C: to D: disk move.
- [x] Docker storage relocated from C: to `D:\Docker\wsl`.
- [x] CUDA smoke and model downloads completed after parent permission.
- [x] Live stack started and fixture Integers class exercised in the browser.
- [ ] `.wslconfig` not applied.
- [ ] Child textbook not imported. Real Chapter 1 waits for the parent book.
- [ ] Playwright, classroom microphone capture, 15-minute lesson, and Malayalam/Hindi ear check not run.

## Next exact steps

1. Open http://127.0.0.1:8080 and start a fixture chapter, or import the child's book from Parent.
2. Keep speech and Qwen from competing for the 8 GB host: first model load is the slow path.
3. Apply `.wslconfig` only after parent review. Restarting WSL is required after a change.
4. Import the child's textbook from Parent, then Start class on the real Chapter 1.

## Do not claim

- All-GPU execution for every component
- Offline class
- Playwright, classroom microphone, or 15-minute lesson results
- Malayalam/Hindi voice quality
until those runs are actually measured.
