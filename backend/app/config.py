import os
from pathlib import Path
from typing import List
from dotenv import load_dotenv

# Base directory paths
# Path to this file: backend/app/config.py
# Backend root: backend/
BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
ENV_PATH_BACKEND = BACKEND_DIR / ".env"
ENV_PATH_ROOT = ROOT_DIR / ".env"

# Load environment variables from backend/.env first, then root .env if present
if ENV_PATH_BACKEND.exists():
    load_dotenv(dotenv_path=ENV_PATH_BACKEND, override=True)
elif ENV_PATH_ROOT.exists():
    load_dotenv(dotenv_path=ENV_PATH_ROOT, override=True)
else:
    load_dotenv()


class Settings:
    """Application settings loaded from environment variables."""

    # Project metadata
    PROJECT_NAME: str = "RE:BUILD API"
    VERSION: str = "0.1.0"
    API_PREFIX: str = "/api"

    # AI Configuration (Optional for initial bootstrap)
    @property
    def GEMINI_API_KEY(self) -> str | None:
        return os.getenv("GEMINI_API_KEY") or None

    @property
    def GEMINI_MODEL(self) -> str:
        return os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    # CORS configuration
    @property
    def CORS_ORIGINS(self) -> List[str]:
        raw = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000",
        )
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    # Data directory for JSON storage
    DATA_DIR: Path = BACKEND_DIR / "data"
    PROJECTS_FILE: Path = DATA_DIR / "projects.json"

    @property
    def is_gemini_configured(self) -> bool:
        """Helper to check if a valid Gemini API key is configured."""
        key = self.GEMINI_API_KEY
        return bool(key and key.strip())


# Global settings singleton instance
settings = Settings()
