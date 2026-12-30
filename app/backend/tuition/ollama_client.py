from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

import httpx

from .config import CPU_MODE, EMBED_KEEP_ALIVE, EMBED_MODEL, LLM_CONTEXT, LLM_KEEP_ALIVE, LLM_MODEL, OLLAMA_URL

log = logging.getLogger("tuition")


class OllamaError(RuntimeError):
    pass


def _client(timeout: float = 120.0) -> httpx.Client:
    return httpx.Client(base_url=OLLAMA_URL, timeout=timeout)


def list_models() -> list[str]:
    with _client(20) as client:
        res = client.get("/api/tags")
        res.raise_for_status()
        return [m["name"] for m in res.json().get("models", [])]


def ps() -> dict[str, Any]:
    with _client(15) as client:
        res = client.get("/api/ps")
        res.raise_for_status()
        return res.json()


def processor_split(model_name: str | None = None) -> dict[str, Any]:
    info = ps()
    models = info.get("models") or []
    chosen = None
    wanted = {model_name, f"{model_name}:latest"}
    for item in models:
        if model_name is None or item.get("name") in wanted or item.get("model") in wanted:
            chosen = item
            break
    if not chosen:
        return {"resident": False, "processor": "unloaded", "size_vram": 0, "raw": info}
    size = int(chosen.get("size") or 0)
    vram = int(chosen.get("size_vram") or 0)
    if size and vram >= int(size * 0.9):
        processor = "100% GPU"
    elif vram <= 0:
        processor = "100% CPU"
    else:
        processor = f"partial GPU {vram}/{size}"
    return {
        "resident": True,
        "name": chosen.get("name"),
        "processor": processor,
        "size": size,
        "size_vram": vram,
        "raw": chosen,
    }


def require_gpu_resident(model_name: str) -> dict[str, Any]:
    split = processor_split(model_name)
    if CPU_MODE:
        return split
    if not split.get("resident"):
        raise OllamaError("Model is not resident after inference")
    if split.get("size_vram", 0) <= 0 or "CPU" in str(split.get("processor")):
        raise OllamaError(f"Uncontrolled CPU inference rejected: {split}")
    return split


def unload(model: str) -> None:
    with _client(30) as client:
        client.post("/api/generate", json={"model": model, "keep_alive": 0, "prompt": ""})


def embed(texts: list[str], model: str | None = None) -> list[list[float]]:
    model = model or EMBED_MODEL
    with _client(120) as client:
        res = client.post("/api/embed", json={"model": model, "input": texts, "keep_alive": EMBED_KEEP_ALIVE})
        if res.status_code >= 400:
            # Older Ollama embeddings endpoint
            vectors = []
            for text in texts:
                one = client.post("/api/embeddings", json={"model": model, "prompt": text})
                one.raise_for_status()
                vectors.append(one.json()["embedding"])
            require_gpu_resident(model)
            return vectors
        res.raise_for_status()
        data = res.json()
        vectors = data.get("embeddings") or []
        require_gpu_resident(model)
        return vectors


def chat(messages: list[dict[str, str]], *, model: str | None = None, schema_hint: str | None = None) -> str:
    model = model or LLM_MODEL
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {"temperature": 0.3, "num_ctx": LLM_CONTEXT},
        "keep_alive": LLM_KEEP_ALIVE,
    }
    if schema_hint:
        payload["format"] = "json"
    with _client(180) as client:
        res = client.post("/api/chat", json=payload)
        res.raise_for_status()
        content = res.json().get("message", {}).get("content", "")
    require_gpu_resident(model)
    return content


def chat_json(messages: list[dict[str, str]], *, model: str | None = None) -> dict[str, Any]:
    raw = chat(messages, model=model, schema_hint="json")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        repair = messages + [
            {
                "role": "user",
                "content": "The previous reply was not valid JSON. Reply again with JSON only, no markdown.",
            }
        ]
        raw = chat(repair, model=model, schema_hint="json")
        return json.loads(raw)


def build_request(system: str, user: str, schema: dict[str, Any], max_tokens: int, temperature: float = 0.3) -> dict[str, Any]:
    """Chat request with a fixed schema. num_ctx must match every other call or Ollama reloads the model."""
    return {
        "model": LLM_MODEL,
        "stream": False,
        # Hidden reasoning would use up the token limit and slow every reply.
        "think": False,
        "format": schema,
        "keep_alive": LLM_KEEP_ALIVE,
        "options": {"temperature": temperature, "num_ctx": LLM_CONTEXT, "num_predict": max_tokens},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }


_warm_lock = threading.Lock()
_last_warm = 0.0


def _warm(with_embed: bool) -> None:
    try:
        with _client(240) as client:
            # A short generation initialises the GPU kernels.
            client.post(
                "/api/chat",
                json={
                    "model": LLM_MODEL,
                    "stream": False,
                    "think": False,
                    "keep_alive": LLM_KEEP_ALIVE,
                    "options": {"num_ctx": LLM_CONTEXT, "num_predict": 16},
                    "messages": [{"role": "user", "content": "Count from one to twenty. " * 20}],
                },
            ).raise_for_status()
            if with_embed:
                client.post("/api/embed", json={"model": EMBED_MODEL, "input": ["hello"], "keep_alive": EMBED_KEEP_ALIVE})
    except Exception as exc:
        log.warning("Model warm-up failed: %s", exc)
    finally:
        _warm_lock.release()


def warm_up(with_embed: bool = False) -> None:
    """Load the models in the background, at most once a minute."""
    global _last_warm
    if time.monotonic() - _last_warm < 60 and _last_warm:
        return
    if not _warm_lock.acquire(blocking=False):
        return
    _last_warm = time.monotonic()
    threading.Thread(target=_warm, args=(with_embed,), daemon=True).start()
