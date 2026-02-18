"""Configuration for Multi-Property Hotel PMS."""
import os
from dotenv import load_dotenv

load_dotenv()


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Website integration (Ngenda Hotel)
    WEBSITE_API_KEY = os.getenv("WEBSITE_API_KEY", "ngenda-hotel-website-key-2026")
    NGENDA_HOTEL_ID = int(os.getenv("NGENDA_HOTEL_ID", "0") or "0") or None
    TZS_TO_USD = float(os.getenv("TZS_TO_USD", "2500") or "2500")

    # Upload settings (menu images, etc.)
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size
    UPLOAD_FOLDER = os.path.join("static", "uploads")
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    # Use DATABASE_URL for PostgreSQL, or omit for SQLite (dev only)
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "sqlite:///" + os.path.join(os.path.dirname(os.path.dirname(__file__)), "hotel_pms_dev.sqlite")
    )


class ProductionConfig(BaseConfig):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SESSION_COOKIE_SECURE = True
    SECRET_KEY = os.getenv("SECRET_KEY", "")


class TestingConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "TEST_DATABASE_URL",
        "sqlite:///:memory:"
    )
    WTF_CSRF_ENABLED = False  # Simplify API and form tests