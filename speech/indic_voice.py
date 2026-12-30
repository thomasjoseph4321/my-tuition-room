"""Indic Tiny TTS voices (Indian English, Malayalam, Hindi) by Sulabh Katiyar, CC-BY-4.0."""
from __future__ import annotations

import os
import re
import sys
from typing import Any

# Pinned revisions: the repositories ship Python code that this service imports.
MODELS = {
    "en": ("sulabhkatiyar/indic-tiny-tts-english", "c2b1dd7607a2198483a7373a4d861e6663cc1c7c"),
    "ml": ("sulabhkatiyar/indic-tiny-tts-malayalam", "4a95a196354826c52729065d46da2fa3d4d1dd31"),
    "hi": ("sulabhkatiyar/indic-tiny-tts-hindi", "0ec944736087f6815201c3efc6403e58b24ae091"),
}
VOICES = ("female", "male")

_SCRIPTS = {"hi": r"[\u0900-\u097F]", "ml": r"[\u0D00-\u0D7F]"}


def pick_language(text: str, requested: str) -> str:
    """Choose the voice from the script actually written."""
    latin = len(re.findall(r"[A-Za-z]", text))
    counts = {lang: len(re.findall(pat, text)) for lang, pat in _SCRIPTS.items()}
    lang, n = max(counts.items(), key=lambda kv: kv[1])
    if requested == "ml-en" and counts["ml"]:
        return "ml"
    if n and n >= latin / 2:
        return lang
    if latin:
        return "en"
    return requested if requested in MODELS else "en"


_NUM = r"(\d|\))"
_NEXT = r"(?=\s*[(\-]?\s*\d)"


def speakable_english(text: str) -> str:
    """Spell out maths symbols and grammar suffixes the voice would otherwise drop."""
    t = text.replace("−", "-").replace("–", "-").replace("—", ", ")
    t = re.sub(r"(\d)\s*\*\s*(\d)", r"\1 times \2", t)
    t = t.replace("**", "").replace("*", "")
    t = re.sub(r"_{2,}", " blank ", t)
    t = t.replace("²", " squared").replace("³", " cubed").replace("√", " square root of ")
    t = re.sub(r"\s*(?:->|→|-->)\s*", " becomes ", t)
    t = t.replace("×", " times ").replace("÷", " divided by ").replace("≠", " is not equal to ")
    t = t.replace("≥", " is greater than or equal to ").replace("≤", " is less than or equal to ")
    t = re.sub(r"(?<=[\w)])\s*>\s*(?=[\w(\-])", " is greater than ", t)
    t = re.sub(r"(?<=[\w)])\s*<\s*(?=[\w(\-])", " is less than ", t)
    t = re.sub(r"\s*\+\s*", " plus ", t)
    t = re.sub(r"\s*=\s*", " equals ", t)
    t = re.sub(r"(\d)\s*[xX]\s*(\d)", r"\1 times \2", t)
    t = re.sub(_NUM + r"\s*-\s*" + _NEXT, r"\1 minus ", t)
    t = re.sub(r"(?<![\w)])-(?=\s*\d)", "minus ", t)
    t = re.sub(r"\(([^()]{1,30})\)", r"\1", t)
    # Grammar endings such as -s, -es, -ed.
    t = re.sub(r"(?<![\w])-(s|es|ed|ies|d)\b", lambda m: " ".join(m.group(1).upper()), t)
    t = re.sub(r"(?<![\w])-(ing|ly|er|est|ful|ness|less|ment|tion)\b", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def load(root: str, lang: str, device: str) -> Any:
    repo, revision = MODELS[lang]
    folder = os.path.join(root, "indic", lang)
    if not os.path.exists(os.path.join(folder, "vocoder.safetensors")):
        from huggingface_hub import snapshot_download

        snapshot_download(repo, revision=revision, local_dir=folder, ignore_patterns=["onnx/*", "samples/*", "assets/*"])
    if "indic_tiny_tts" not in sys.modules:
        sys.path.insert(0, folder)
    from indic_tiny_tts import TinyTTS

    tts = TinyTTS.from_pretrained(folder, device=device)
    tts.pause_s = 0.25  # slightly longer pauses suit a classroom pace
    return tts
