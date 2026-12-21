import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Forzamos la ruta como string absoluto para que Pydantic no se confunda
BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILENAME = os.getenv("ENV_FILE", ".env.development")
ENV_PATH = str(BACKEND_DIR / ENV_FILENAME)

load_dotenv(dotenv_path=ENV_PATH, override=False)

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "ElectroStore API"
    environment: str = "development"
    debug: bool = False

    database_url: str
    database_echo: bool = False

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    allowed_hosts: str = "localhost,127.0.0.1"
    forwarded_allow_ips: str = "127.0.0.1"
    frontend_url: str = "http://localhost:3000"
    public_api_url: str = "http://localhost:8000"

    admin_token: SecretStr | None = None
    comprobante_token_secret: SecretStr | None = None

    mercadopago_access_token: SecretStr = SecretStr("")
    mercadopago_webhook_secret: SecretStr | None = None
    mercadopago_webhook_tolerance_seconds: int | None = Field(default=300, ge=1)

    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_server: str = "smtp.gmail.com"
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_use_tls: bool = True
    alert_email_receiver: str = ""
    low_stock_threshold: int = Field(default=5, ge=0)

    andreani_user: str | None = None
    andreani_pass: SecretStr | None = None
    andreani_contrato: str | None = None
    andreani_base_url: str = "https://api.qa.andreani.com"

    max_upload_mb: int = Field(default=5, ge=1, le=25)
    max_excel_rows: int = Field(default=5000, ge=1, le=50_000)
    max_order_items: int = Field(default=50, ge=1, le=200)

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        allowed_schemes = (
            "postgresql://",
            "postgresql+psycopg://",
            "postgresql+psycopg2://",
            "mysql+pymysql://",
            "mariadb+pymysql://",
        )
        if not value.startswith(allowed_schemes):
            raise ValueError(
                "DATABASE_URL debe usar un driver síncrono: "
                "postgresql://, postgresql+psycopg://, "
                "postgresql+psycopg2://, mysql+pymysql:// o mariadb+pymysql://"
            )
        return value


MIN_PRODUCTION_SECRET_LENGTH = 32


def validar_secretos_produccion(settings: Settings | None = None) -> None:
    """Fail-fast al iniciar en producción si faltan secretos críticos o son débiles."""
    cfg = settings or get_settings()
    if (cfg.environment or "").strip().lower() != "production":
        return

    admin_token = (
        os.getenv("ADMIN_TOKEN")
        or (cfg.admin_token.get_secret_value() if cfg.admin_token else "")
    ).strip()
    comprobante_secret = (
        os.getenv("COMPROBANTE_TOKEN_SECRET")
        or (cfg.comprobante_token_secret.get_secret_value() if cfg.comprobante_token_secret else "")
    ).strip()

    errores: list[str] = []
    if len(admin_token) < MIN_PRODUCTION_SECRET_LENGTH:
        errores.append(
            f"ADMIN_TOKEN debe configurarse con al menos {MIN_PRODUCTION_SECRET_LENGTH} caracteres en producción"
        )
    if len(comprobante_secret) < MIN_PRODUCTION_SECRET_LENGTH:
        errores.append(
            f"COMPROBANTE_TOKEN_SECRET debe configurarse con al menos {MIN_PRODUCTION_SECRET_LENGTH} caracteres en producción"
        )

    if errores:
        raise RuntimeError("Configuración de seguridad inválida para producción: " + "; ".join(errores))


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore #type: ignore