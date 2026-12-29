from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=None,
        extra="ignore",
    )

    llm_api_key: str | None = Field(default=None, validation_alias="LLM_API_KEY")
    llm_model_id: str | None = Field(default=None, validation_alias="LLM_MODEL_ID")
    llm_timeout_seconds: float = Field(
        default=8.0,
        validation_alias="LLM_TIMEOUT_SECONDS",
        gt=0,
    )
    environment: str = Field(default="development", validation_alias="ENVIRONMENT")


settings = Settings()