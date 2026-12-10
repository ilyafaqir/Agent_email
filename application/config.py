import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATABASE_DIR = BASE_DIR / "database"
UPLOAD_DIR = BASE_DIR / "uploads" / "clients"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-env")
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATABASE_DIR / 'application.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Sécurité des sessions et formulaires
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Limite de taille des fichiers importés (16 Mo)
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    # Chemins de stockage
    DATABASE_DIR = DATABASE_DIR
    UPLOAD_FOLDER = UPLOAD_DIR

    # Paramètres SMTP Gmail
    SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_DRY_RUN = os.environ.get("SMTP_DRY_RUN", "false").lower() == "true"

    # Paramètres par défaut des campagnes
    DEFAULT_DELAY_SECONDS = int(os.environ.get("DEFAULT_DELAY_SECONDS", "5"))
    DEFAULT_SEND_LIMIT = int(os.environ.get("DEFAULT_SEND_LIMIT", "50"))

    # Identifiants administrateur
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
