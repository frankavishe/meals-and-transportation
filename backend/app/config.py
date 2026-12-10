from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_AUTH_SECRET = "dev-only-auth-secret-change-me-0123456789abcdef"
DEV_DEVICE_SECRET = "dev-only-device-master-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kadi Moja API"
    app_env: str = "dev"
    database_url: str = "postgresql+psycopg://kadi:kadi@localhost:5433/kadi"
    cors_origins: list[str] = ["http://localhost:3000"]
    timezone: str = "Africa/Dar_es_Salaam"
    max_amount: int = 10_000_000

    # Guardian sign-in (Phase 2). AUTH_SECRET must be set outside dev.
    auth_secret: str = DEV_AUTH_SECRET
    otp_ttl_min: int = 5
    otp_max_attempts: int = 5
    otp_max_requests: int = 3
    otp_window_min: int = 10
    session_ttl_hours: int = 12

    # Top-ups
    topup_min: int = 1_000
    topup_max: int = 500_000
    topup_pending_timeout_min: int = 30

    # ClickPesa: empty client id / api key selects the mock provider.
    clickpesa_base_url: str = "https://api.clickpesa.com"
    clickpesa_client_id: str = ""
    clickpesa_api_key: str = ""
    clickpesa_checksum_key: str = ""

    # Canteen terminals (Phase 3). Device secrets are derived from this master key.
    device_secret_master: str = DEV_DEVICE_SECRET
    device_clock_skew_s: int = 300
    device_nonce_ttl_min: int = 10

    @field_validator("auth_secret")
    @classmethod
    def _default_secret(cls, value: str) -> str:
        # An empty AUTH_SECRET= line in .env means "use the dev placeholder".
        return value or DEV_AUTH_SECRET

    @field_validator("device_secret_master")
    @classmethod
    def _default_device_master(cls, value: str) -> str:
        return value or DEV_DEVICE_SECRET


settings = Settings()

if settings.app_env != "dev" and settings.auth_secret == DEV_AUTH_SECRET:
    raise RuntimeError("AUTH_SECRET must be set when APP_ENV is not 'dev'")
if settings.app_env != "dev" and settings.device_secret_master == DEV_DEVICE_SECRET:
    raise RuntimeError("DEVICE_SECRET_MASTER must be set when APP_ENV is not 'dev'")
