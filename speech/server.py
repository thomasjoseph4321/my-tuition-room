"""Local GPU speech service: faster-whisper STT + Indic Tiny TTS. Models stay resident on the GPU."""
from __future__ import annotations

import gc
import io
import os
import subprocess
import tempfile
import threading
import time
from typing import Any

import numpy as np
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import indic_voice
import mixed_speech

app = FastAPI(title="Tuition Speech", docs_url=None, redoc_url=None)

DATA_DIR = os.environ.get("SPEECH_DATA_DIR", "/models")
DEVICE_PREF = os.environ.get("SPEECH_DEVICE", "cuda")
ALLOW_CPU = os.environ.get("SPEECH_ALLOW_CPU", "0") == "1"
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
WHISPER_COMPUTE = os.environ.get("WHISPER_COMPUTE", "int8_float16")
PRELOAD = os.environ.get("SPEECH_PRELOAD", "1") == "1"
PRELOAD_VOICES = [v.strip() for v in os.environ.get("SPEECH_PRELOAD_VOICES", "en").split(",") if v.strip()]

DEFAULT_VOICE = os.environ.get("SPEECH_VOICE", "female")
# Slightly slower than the model's reading pace, for a classroom.
BASE_SPEED = float(os.environ.get("SPEECH_BASE_SPEED", "0.95"))

# Separate locks so recognition and synthesis do not block each other.
_stt_lock = threading.Lock()
_tts_lock = threading.Lock()
_state: dict[str, Any] = {
    "whisper": None,
    "tts": {},
    "last_error": None,
    "last_latency_ms": None,
    "device": None,
}


def _cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _device() -> str:
    if _state["device"]:
        return _state["device"]
    if DEVICE_PREF == "cuda" and _cuda_available():
        _state["device"] = "cuda"
        return "cuda"
    if ALLOW_CPU:
        _state["device"] = "cpu"
        return "cpu"
    raise HTTPException(
        status_code=503,
        detail="GPU speech is required. CUDA is unavailable and CPU speech is not opted in.",
    )


def _loaded() -> list[str]:
    names = ["whisper"] if _state["whisper"] is not None else []
    return names + [f"tts:{lang}" for lang in _state["tts"]]


def _unload() -> None:
    _state["whisper"] = None
    _state["tts"] = {}
    try:
        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _decode_audio(raw: bytes) -> np.ndarray:
    """Return mono float32 audio at 16 kHz, which is what Whisper expects."""
    try:
        audio, sr = sf.read(io.BytesIO(raw), dtype="float32")
        if sr == 16000:
            return audio.mean(axis=1) if audio.ndim > 1 else audio
    except Exception:
        pass
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as src:
        src.write(raw)
        src_path = src.name
    try:
        out = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", src_path, "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        return np.frombuffer(out.stdout, dtype=np.float32).copy()
    finally:
        try:
            os.remove(src_path)
        except OSError:
            pass


def _load_whisper() -> Any:
    if _state["whisper"] is not None:
        return _state["whisper"]
    device = _device()
    from faster_whisper import WhisperModel

    kwargs = {
        "device": device,
        "compute_type": WHISPER_COMPUTE if device == "cuda" else "int8",
        "download_root": os.path.join(DATA_DIR, "whisper"),
    }
    try:
        model = WhisperModel(WHISPER_MODEL, local_files_only=True, **kwargs)
    except Exception:
        model = WhisperModel(WHISPER_MODEL, **kwargs)
    _state["whisper"] = model
    return model


def _load_tts(lang: str) -> Any:
    lang = lang if lang in indic_voice.MODELS else "en"
    if lang not in _state["tts"]:
        _state["tts"][lang] = indic_voice.load(DATA_DIR, lang, _device())
    return _state["tts"][lang]


def _synthesize(text: str, lang: str, voice: str | None = None, speed: float = 1.0, mixed: bool = False) -> tuple[np.ndarray, int]:
    tts = _load_tts(lang)
    if tts.lang == "en":
        text = indic_voice.speakable_english(text)
    elif mixed and tts.lang == "ml":
        text = mixed_speech.speakable(text)
    voice = voice if voice in indic_voice.VOICES else DEFAULT_VOICE
    rate = max(0.6, min(1.4, speed or 1.0)) * BASE_SPEED
    wav = tts.synthesize(text, voice=voice, speed=rate, seed=0)
    if not len(wav):
        raise ValueError("Nothing speakable in the text")
    # A short lead-in keeps the first word from being clipped.
    pad = np.zeros(int(0.1 * tts.sample_rate), dtype=np.float32)
    return np.concatenate([pad, wav]), int(tts.sample_rate)


def _transcribe(audio: np.ndarray, lang: str | None) -> tuple[str, Any]:
    model = _load_whisper()
    segments, info = model.transcribe(
        audio,
        language=lang,
        beam_size=5,
        vad_filter=True,
        without_timestamps=True,
        condition_on_previous_text=False,
        # A single temperature avoids repeated decoding passes on noisy clips.
        temperature=0.0,
    )
    return " ".join(seg.text.strip() for seg in segments).strip(), info


def _preload() -> None:
    started = time.perf_counter()
    sample = None
    try:
        for lang in PRELOAD_VOICES:
            with _tts_lock:
                wav, _ = _synthesize({"en": "Hello, let us begin.", "ml": "നമസ്കാരം.", "hi": "नमस्ते।"}.get(lang, "Hello."), lang)
                sample = wav
    except Exception as exc:
        print(f"TTS preload failed: {exc}", flush=True)
    try:
        with _stt_lock:
            model = _load_whisper()
            audio = sample[::3].repeat(2) if sample is not None else np.zeros(16000, dtype=np.float32)
            # Run the full decoder once so the first real request is fast.
            segments, _ = model.transcribe(audio, language="en", beam_size=1, without_timestamps=True, temperature=0.0)
            list(segments)
            _transcribe(audio, "en")
    except Exception as exc:
        print(f"Whisper preload failed: {exc}", flush=True)
    print(f"Speech models preloaded in {time.perf_counter() - started:.1f}s: {_loaded()}", flush=True)


@app.on_event("startup")
def startup() -> None:
    if PRELOAD:
        threading.Thread(target=_preload, daemon=True).start()


class TtsRequest(BaseModel):
    text: str
    language: str = "en"
    speed: float = 1.0
    turn_id: str | None = None
    voice: str | None = None


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "speech"}


@app.get("/status")
def status() -> dict[str, Any]:
    vram = None
    try:
        import torch

        if torch.cuda.is_available():
            vram = {
                "allocated_mib": round(torch.cuda.memory_allocated() / 1024 / 1024, 1),
                "reserved_mib": round(torch.cuda.memory_reserved() / 1024 / 1024, 1),
                "name": torch.cuda.get_device_name(0),
            }
    except Exception as exc:
        vram = {"error": str(exc)}
    cuda = _cuda_available()
    return {
        "loaded": ", ".join(_loaded()) or None,
        "device": _state["device"] or ("cuda" if cuda else "unavailable"),
        "cuda": cuda,
        "allow_cpu": ALLOW_CPU,
        "last_error": _state["last_error"],
        "last_latency_ms": _state["last_latency_ms"],
        "voices": {
            lang: {"engine": "indic-tiny-tts", "model": repo, "license": "CC-BY-4.0", "gpu": True, "voice": DEFAULT_VOICE}
            for lang, (repo, _) in indic_voice.MODELS.items()
        },
        "whisper": {"model": WHISPER_MODEL, "compute": WHISPER_COMPUTE},
        "vram": vram,
    }


@app.post("/unload")
def unload() -> dict[str, Any]:
    with _stt_lock, _tts_lock:
        _unload()
    return {"ok": True, "loaded": None}


@app.post("/stt")
def stt(
    audio: UploadFile = File(...),
    language: str = Form("en"),
) -> dict[str, Any]:
    started = time.perf_counter()
    raw = audio.file.read()
    if len(raw) > 8_000_000:
        raise HTTPException(413, "Audio segment too large")
    # Whisper small writes Malayalam poorly but usually renders it in English when asked for English.
    lang_map = {"ml-en": "en", "en": "en", "hi": "hi", "ml": "ml", "english": "en", "hindi": "hi", "malayalam": "ml"}
    whisper_lang = lang_map.get(language.lower(), None)
    try:
        try:
            audio_np = _decode_audio(raw)
        except subprocess.CalledProcessError:
            # Browsers can emit a header-only clip when nothing was captured.
            if len(raw) > 4096:
                raise
            audio_np = np.zeros(0, dtype=np.float32)
        text, info = "", None
        if len(audio_np) >= 1600:
            with _stt_lock:
                text, info = _transcribe(audio_np, whisper_lang)
        latency = int((time.perf_counter() - started) * 1000)
        _state["last_latency_ms"] = latency
        _state["last_error"] = None
        print(f"stt {latency} ms for {len(audio_np) / 16000:.1f}s audio", flush=True)
        return {
            "text": text,
            "language": getattr(info, "language", whisper_lang),
            "device": _state["device"],
            "latency_ms": latency,
        }
    except HTTPException:
        raise
    except Exception as exc:
        _state["last_error"] = str(exc)
        raise HTTPException(500, f"STT failed: {exc}") from exc


@app.post("/tts")
def tts(req: TtsRequest) -> Response:
    started = time.perf_counter()
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(400, "Empty text")
    if len(text) > 600:
        text = text[:600]
    try:
        lang = indic_voice.pick_language(text, req.language)
        with _tts_lock:
            wav, rate = _synthesize(text, lang, req.voice, req.speed, mixed=req.language == "ml-en")
        buf = io.BytesIO()
        sf.write(buf, wav, rate, format="WAV")
        payload = buf.getvalue()
        latency = int((time.perf_counter() - started) * 1000)
        _state["last_latency_ms"] = latency
        _state["last_error"] = None
        return Response(
            content=payload,
            media_type="audio/wav",
            headers={
                "X-Speech-Device": str(_state["device"]),
                "X-Speech-Language": lang,
                "X-Speech-Latency-Ms": str(latency),
                "X-Turn-Id": req.turn_id or "",
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        _state["last_error"] = str(exc)
        raise HTTPException(500, f"TTS failed: {exc}") from exc
