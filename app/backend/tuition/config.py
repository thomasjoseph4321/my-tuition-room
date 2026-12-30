from __future__ import annotations

import os
from pathlib import Path


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


DATA_DIR = Path(env("TUITION_DATA_DIR", "/data"))
STATIC_DIR = Path(env("TUITION_STATIC_DIR", "/app/static"))
PROMPTS_DIR = Path(env("TUITION_PROMPTS_DIR", "/prompts"))
FIXTURES_DIR = Path(env("TUITION_FIXTURES_DIR", "/fixtures"))
INTERNAL_TOKEN = env("TUITION_INTERNAL_TOKEN", "dev-internal-token")
N8N_WEBHOOK_BASE = env("TUITION_N8N_WEBHOOK_BASE", "http://n8n:5678/webhook")
N8N_API = env("TUITION_N8N_API", "http://n8n:5678")
N8N_WEBHOOK_TOKEN = env("N8N_WEBHOOK_TOKEN", "dev-n8n-token")
OLLAMA_URL = env("TUITION_OLLAMA_URL", "http://ollama:11434")
QDRANT_URL = env("TUITION_QDRANT_URL", "http://qdrant:6333")
SPEECH_URL = env("TUITION_SPEECH_URL", "http://speech:8090")
LLM_MODEL = env("TUITION_LLM_MODEL", "qwen2.5:7b-instruct-q4_K_M")
LLM_FALLBACK = env("TUITION_LLM_FALLBACK_MODEL", "qwen2.5:3b-instruct")
EMBED_MODEL = env("TUITION_EMBED_MODEL", "bge-m3")
TEACHER_MODE = env("TUITION_TEACHER_MODE", "live")
CPU_MODE = env("TUITION_CPU_MODE", "0") == "1"
CPU_TTS = env("TUITION_CPU_TTS", "0") == "1"
CPU_OCR = env("TUITION_CPU_OCR", "0") == "1"
VRAM_RESERVE_MIB = int(env("TUITION_VRAM_RESERVE_MIB", "2048"))
VRAM_ADMISSION_MIB = int(env("TUITION_VRAM_ADMISSION_MIB", "14000"))
HOST_RAM_MIN_MIB = int(env("TUITION_HOST_RAM_MIN_MIB", "1536"))
GPU_QUEUE_MAX = int(env("TUITION_GPU_QUEUE_MAX", "4"))
EMBED_BATCH = int(env("TUITION_EMBED_BATCH", "6"))
MAX_UPLOAD_MB = int(env("TUITION_MAX_UPLOAD_MB", "40"))
DB_PATH = DATA_DIR / "tuition.sqlite"
BOOKS_DIR = DATA_DIR / "books"
PAGES_DIR = DATA_DIR / "pages"
LLM_KEEP_ALIVE = env("TUITION_LLM_KEEP_ALIVE", "60m")
EMBED_KEEP_ALIVE = env("TUITION_EMBED_KEEP_ALIVE", "30m")
LLM_CONTEXT = int(env("TUITION_LLM_CONTEXT", "4096"))
COLLECTION = "tuition_chunks_v1"
CHUNKER_VERSION = "chunker-1"
