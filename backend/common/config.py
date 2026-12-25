
import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(str(BASE_DIR / ".env"))


class Config:

    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "change-this-secret-key"
    )

    DEBUG = os.getenv(
        "DEBUG",
        "False"
    ).lower() == "true"

    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        ""
    )

    DOCUMENTS_DIR = (
        BASE_DIR / "data" / "documents"
    )

    CACHE_DIR = (
        BASE_DIR / "data" / "extracted_cache"
    )

    INDEX_DIR = (
        BASE_DIR / "data" / "index"
    )

    SUPPORT_URL = os.getenv(
        "SUPPORT_URL",
        ""
    )

    TOP_K = int(
        os.getenv("TOP_K", "10")
    )

    CONFIDENCE_THRESHOLD = float(
        os.getenv(
            "CONFIDENCE_THRESHOLD",
            "0.8"
        )
    )


config = Config()