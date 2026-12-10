import os
from pathlib import Path

from dotenv import load_dotenv

# Resolve .env / .env.local relative to THIS file's folder (the project root),
# not the current working directory. Without this, "python app.py" only picks
# up .env.local if you happened to `cd` into the project folder first -- if
# you ran it from anywhere else (a shortcut, a parent folder, an IDE "Run"
# button with a different working directory, etc.) the file would silently
# be skipped and every SMTP_*/MONGO_* value would fall back to its default.
BASE_DIR = Path(__file__).resolve().parent

# Load .env first, then let .env.local override it (python-dotenv does not
# read .env.local by default, but this project ships one for local secrets).
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.local", override=True)


class Config:
    """Application configuration for the SkillAlign Flask server."""

    SECRET_KEY = os.getenv("SECRET_KEY", "skillalign-cn6000-dev-secret")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload cap
    ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}
    SPACY_MODEL = os.getenv("SPACY_MODEL", "en_core_web_sm")
    PORT = int(os.getenv("PORT", "5001"))
    DEBUG = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # MongoDB (used for user signup/login accounts)
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/skillalign")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "skillalign")

    # SMTP settings for sending verification / password-reset emails (e.g. Gmail).
    # Verification/reset links are never displayed in the browser.
    # Configure SMTP to deliver them by email.
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "")
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
