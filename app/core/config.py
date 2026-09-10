"""Environment-driven configuration (pydantic-settings) + legacy aliases.

Legacy aliases keep ported V1 modules (ocr.py, extractor.py, validation.py)
working unchanged: they reference module attributes like config.OCR_LANGUAGES.
"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Land Record Digitization & Validation API"
    app_version: str = "2.0.0"
    env: str = "dev"  # dev | production

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/sih_new"

    jwt_secret: str = "dev-only-secret-change-me-0123456789abcdef"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    cors_origins: str = "http://localhost:5173"  # comma-separated

    max_upload_mb: float = 10.0
    lockout_threshold: int = 5
    lockout_minutes: int = 15
    rate_limit_enabled: bool = True

    ocr_languages: str = "eng+hin"
    ocr_preprocess: bool = True
    ocr_dpi: int = 300
    ocr_min_text_confidence: float = 35.0
    review_confidence_threshold: float = 75.0
    required_fields: str = "owner_name,survey_number,khata_number,area,village,tehsil,district"
    fields: str = ("owner_name,survey_number,khata_number,area,village,tehsil,district,"
                   "land_classification,mutation_number,registration_date")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

settings = Settings()

REFRESH_COOKIE = "refresh_token"

# --- legacy aliases (ported V1 modules read these) ---
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
LOCAL_TESSDATA_DIR = BASE_DIR / "tessdata"
APP_NAME, APP_VERSION = settings.app_name, settings.app_version
OCR_LANGUAGES = settings.ocr_languages
OCR_PREPROCESS = settings.ocr_preprocess
OCR_DPI, OCR_MIN_TEXT_CONFIDENCE = settings.ocr_dpi, settings.ocr_min_text_confidence
REVIEW_CONFIDENCE_THRESHOLD = settings.review_confidence_threshold
REQUIRED_FIELDS = [f.strip() for f in settings.required_fields.split(",") if f.strip()]
FIELDS = [f.strip() for f in settings.fields.split(",") if f.strip()]
MAX_UPLOAD_MB = settings.max_upload_mb
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".pdf"}

def ensure_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
