"""Application settings. Secrets are loaded from .env and never returned by APIs."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    database_path: Path = Path(os.getenv("DATABASE_PATH", BASE_DIR / "storage" / "manjv.db"))
    static_dir: Path = BASE_DIR / "app" / "static"
    deepseek_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
    deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    deepseek_model: str = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    knowledge_dir: Path = Path(os.getenv("KNOWLEDGE_DIR", BASE_DIR / "docs" / "rag" / "kb"))
    knowledge_chunks_path: Path = Path(
        os.getenv("KNOWLEDGE_CHUNKS_PATH", BASE_DIR / "docs" / "rag" / "knowledge_chunks.json")
    )
    agent_runs_dir: Path = Path(os.getenv("AGENT_RUNS_DIR", BASE_DIR / "docs" / "agent" / "runs"))
    agent_log_path: Path = Path(os.getenv("AGENT_LOG_PATH", BASE_DIR / "storage" / "agent.log"))
    exp7_runs_dir: Path = Path(os.getenv("EXP7_RUNS_DIR", BASE_DIR / "storage" / "exp7_runs"))
    # The largest legitimate body is a 3,000-character story plus JSON overhead.
    # 64 KiB leaves room for multibyte UTF-8 while rejecting bulk uploads early.
    max_request_bytes: int = int(os.getenv("MAX_REQUEST_BYTES", "65536"))


settings = Settings()
