
import os

class Settings:
    APP_NAME: str = "Tagging App"
    # DB (use Postgres in production; can test locally with SQLite by changing URL)
    # DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql+psycopg2://user:pass@localhost:5432/taggingdb")
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
    "mssql+pyodbc://@localhost/TaggingDB?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes"
)
    # JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "CHANGE_ME_SECRET")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60*12  # 12 hours
    # Paths
    BASE_DIR: str = os.getenv("BASE_DIR", os.path.abspath(os.path.dirname(__file__)))
    STORAGE_DIR: str = os.getenv("STORAGE_DIR", os.path.join(os.path.dirname(BASE_DIR), "storage"))
    UPLOAD_DIR: str = os.path.join(STORAGE_DIR, "uploads")
    OUTPUT_DIR: str = os.path.join(STORAGE_DIR, "outputs")
    # External APIs
    API_PLATFORM: str = os.getenv("API_PLATFORM", "http://10.0.0.16:8219/predict")
    API_AMNIATI: str = os.getenv("API_AMNIATI", "http://10.0.0.16:8220/predict")
    API_HAKEMIATI: str = os.getenv("API_HAKEMIATI", "http://10.0.0.16:8221/predict")
    # Celery/Redis
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    # max
    # config.py
    MAX_ACCEPTABLE_FAILURES = 5

settings = Settings()

# Ensure storage dirs
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.OUTPUT_DIR, exist_ok=True)
