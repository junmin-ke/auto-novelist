"""Application configuration."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# Database
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite+aiosqlite:///{BASE_DIR / 'data' / 'novelist.db'}")

# ── LLM Provider ──
# Supported: "dashscope" (阿里千问), "anthropic" (Claude)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "dashscope")

# Anthropic
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")

# DashScope (阿里云百炼)
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = os.getenv(
    "DASHSCOPE_BASE_URL",
    "https://dashscope.aliyuncs.com/compatible-mode/v1",
)
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen-plus")

# Resolve the active model and API key based on provider
if LLM_PROVIDER == "anthropic":
    DEFAULT_MODEL = ANTHROPIC_MODEL
    DEFAULT_API_KEY = ANTHROPIC_API_KEY
else:
    DEFAULT_MODEL = QWEN_MODEL
    DEFAULT_API_KEY = DASHSCOPE_API_KEY

# Path to the original skill's guides (for system prompts)
GUIDES_DIR = Path(os.getenv("GUIDES_DIR", BASE_DIR.parent.parent / "skills" / "auto-novelist" / "references" / "guides"))

# Data directory
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
