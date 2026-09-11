from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    setup_key: SecretStr = SecretStr("")
    provider_encryption_key: SecretStr = SecretStr("")
    allowed_origins: list[str] = ["http://localhost:5173"]
    secure_cookies: bool = True


settings = Settings()
