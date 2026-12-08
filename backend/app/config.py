from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kadi Moja API"
    database_url: str = "postgresql+psycopg://kadi:kadi@localhost:5433/kadi"
    cors_origins: list[str] = ["http://localhost:3000"]
    timezone: str = "Africa/Dar_es_Salaam"


settings = Settings()
