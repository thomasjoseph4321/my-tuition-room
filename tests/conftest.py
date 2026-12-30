import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("TUITION_DATA_DIR", str(ROOT / "data" / "test-app"))
os.environ.setdefault("TUITION_FIXTURES_DIR", str(ROOT / "fixtures"))
os.environ.setdefault("TUITION_PROMPTS_DIR", str(ROOT / "prompts"))
os.environ.setdefault("TUITION_STATIC_DIR", str(ROOT / "app" / "frontend" / "dist"))
os.environ.setdefault("TUITION_TEACHER_MODE", "fixture")
os.environ.setdefault("TUITION_CPU_MODE", "1")
os.environ.setdefault("TUITION_SKIP_N8N_BOOTSTRAP", "1")
sys.path.insert(0, str(ROOT / "app" / "backend"))
