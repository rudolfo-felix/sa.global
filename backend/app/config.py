from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

def local_path(name: str, default: str) -> Path:
    value = Path(os.getenv(name, default)).expanduser()
    return value if value.is_absolute() else (ROOT / value).resolve()

SOURCE_DB = local_path("SOURCE_DB", "data/input/source.sqlite")
RUNTIME_DIR = local_path("RUNTIME_DIR", "data/runtime")
SEMANTIC_INDEX = local_path("SEMANTIC_INDEX", "data/index/semantic.sqlite")
REFERENCE_DATE = os.getenv("REFERENCE_DATE", "2026-04-01T00:00:00Z")
AZURE_API_BASE = os.getenv("AZURE_API_BASE", "")
AZURE_API_KEY = os.getenv("AZURE_API_KEY", "")
AZURE_API_VERSION = os.getenv("AZURE_API_VERSION", "2024-10-21")
CHAT_DEPLOYMENT = os.getenv("CHAT_DEPLOYMENT", "gpt-4.1-mini")
EMBEDDING_DEPLOYMENT = os.getenv("EMBEDDING_DEPLOYMENT", "text-embedding-3-small")

