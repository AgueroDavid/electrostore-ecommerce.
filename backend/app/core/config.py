import hmac
import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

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
    mercadopago_use_sandbox: bool = False
    mercadopago_binary_mode: bool = True
    mercadopago_send_notification_url: bool = True
    mercadopago_cuotas_sin_interes: int = 0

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
    rate_limit_storage_uri: str = "memory://"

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

    @field_validator("mercadopago_cuotas_sin_interes")
    @classmethod
    def _validate_mp_cuotas_sin_interes(cls, value: int) -> int:
        if value not in {0, 3, 6, 9, 12}:
            raise ValueError(
                "MERCADOPAGO_CUOTAS_SIN_INTERES debe ser uno de: 0, 3, 6, 9 o 12"
            )
        return value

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

_SECRET_PLACEHOLDER_MARKERS = (
    "replace-with",
    "your-",
    "changeme",
    "example",
    "tu_secreto",
    "cambia-esta-clave",
)


def _es_placeholder_secreto(valor: str) -> bool:
    norm = valor.strip().lower()
    return any(marker in norm for marker in _SECRET_PLACEHOLDER_MARKERS)


def _contiene_wildcard_lista(valor: str) -> bool:
    return any(item.strip() == "*" for item in (valor or "").split(","))


def es_public_api_url_valida(raw_url: str | None) -> bool:
    """Valida que PUBLIC_API_URL sea una URL HTTPS pública válida (no local ni con caracteres de control)."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_url):
        return False
    url = raw_url.strip()
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    host = (parsed.hostname or "").strip().lower()
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username
        or parsed.password
        or host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
        or host.endswith(".local")
    ):
        return False
    return True


def validar_secretos_produccion(settings: Settings | None = None) -> None:
    """Fail-fast al iniciar en producción si faltan secretos críticos, son débiles, son placeholders o hay wildcards '*'."""
    cfg = settings or get_settings()
    if (cfg.environment or "").strip().lower() != "production":
        return

    cors_origins_raw = (os.getenv("CORS_ORIGINS") or cfg.cors_origins or "").strip()
    allowed_hosts_raw = (os.getenv("ALLOWED_HOSTS") or cfg.allowed_hosts or "").strip()
    forwarded_allow_ips_raw = (
        os.getenv("FORWARDED_ALLOW_IPS") or cfg.forwarded_allow_ips or ""
    ).strip()

    errores_wildcard: list[str] = []
    if _contiene_wildcard_lista(cors_origins_raw):
        errores_wildcard.append("CORS_ORIGINS no puede contener '*' en producción")
    if _contiene_wildcard_lista(allowed_hosts_raw):
        errores_wildcard.append("ALLOWED_HOSTS no puede contener '*' en producción")
    if _contiene_wildcard_lista(forwarded_allow_ips_raw):
        errores_wildcard.append("FORWARDED_ALLOW_IPS no puede contener '*' en producción")
    if errores_wildcard:
        raise ValueError(
            "Configuración insegura para producción: " + "; ".join(errores_wildcard)
        )

    admin_token = (
        os.getenv("ADMIN_TOKEN")
        or (cfg.admin_token.get_secret_value() if cfg.admin_token else "")
    ).strip()
    comprobante_secret = (
        os.getenv("COMPROBANTE_TOKEN_SECRET")
        or (cfg.comprobante_token_secret.get_secret_value() if cfg.comprobante_token_secret else "")
    ).strip()
    mp_webhook_secret = (
        os.getenv("MERCADOPAGO_WEBHOOK_SECRET")
        or (
            cfg.mercadopago_webhook_secret.get_secret_value()
            if cfg.mercadopago_webhook_secret
            else ""
        )
    ).strip()
    mp_access_token = (
        os.getenv("MERCADOPAGO_ACCESS_TOKEN")
        or (
            cfg.mercadopago_access_token.get_secret_value()
            if cfg.mercadopago_access_token
            else ""
        )
    ).strip()
    public_api_url = (os.getenv("PUBLIC_API_URL") or cfg.public_api_url or "").strip()

    errores: list[str] = []
    if len(admin_token) < MIN_PRODUCTION_SECRET_LENGTH or _es_placeholder_secreto(admin_token):
        errores.append(
            f"ADMIN_TOKEN debe configurarse con al menos {MIN_PRODUCTION_SECRET_LENGTH} caracteres y sin valores placeholder en producción"
        )
    if len(comprobante_secret) < MIN_PRODUCTION_SECRET_LENGTH or _es_placeholder_secreto(comprobante_secret):
        errores.append(
            f"COMPROBANTE_TOKEN_SECRET debe configurarse con al menos {MIN_PRODUCTION_SECRET_LENGTH} caracteres y sin valores placeholder en producción"
        )
    if admin_token and comprobante_secret and hmac.compare_digest(admin_token, comprobante_secret):
        errores.append(
            "ADMIN_TOKEN y COMPROBANTE_TOKEN_SECRET deben ser distintos en producción"
        )
    if not mp_webhook_secret or _es_placeholder_secreto(mp_webhook_secret):
        errores.append(
            "MERCADOPAGO_WEBHOOK_SECRET debe configurarse con un valor real (no placeholder) en producción"
        )
    if not mp_access_token or _es_placeholder_secreto(mp_access_token):
        errores.append(
            "MERCADOPAGO_ACCESS_TOKEN debe configurarse con una credencial real (no placeholder) en producción"
        )
    elif mp_access_token.upper().startswith("TEST-"):
        errores.append(
            "MERCADOPAGO_ACCESS_TOKEN no puede usar credenciales de prueba (TEST-) en producción"
        )

    if not es_public_api_url_valida(public_api_url):
        errores.append(
            "PUBLIC_API_URL debe ser una URL HTTPS pública válida (no localhost) en producción"
        )

    if errores:
        raise RuntimeError("Configuración de seguridad inválida para producción: " + "; ".join(errores))


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore #type: ignore