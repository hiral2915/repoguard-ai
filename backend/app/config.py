from functools import lru_cache
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPOGUARD_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./repoguard.db"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    import_root: str | None = None
    semgrep_image: str = ""
    gitleaks_image: str = ""
    trivy_image: str = ""
    test_image: str = ""
    defect_risk_dir: str = ""
    semgrep_rules: str = ""
    embedding_model_dir: str = ""
    embedding_model_version: str = ""
    semantic_threshold: float = Field(0.85, ge=0, le=1)
    use_pgvector: bool = False
    openai_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    env: str = "local"
    version: str = "0.1.0"

    @field_validator("database_url")
    @classmethod
    def _check_db(cls, v: str) -> str:
        if not v.startswith(("sqlite:///", "postgresql+psycopg://")):
            raise ValueError("database_url must start with sqlite:/// or postgresql+psycopg://")
        return v

    @field_validator("port")
    @classmethod
    def _check_port(cls, v: int) -> int:
        if not 1 <= v <= 65535:
            raise ValueError("port must be 1-65535")
        return v

    @field_validator("env")
    @classmethod
    def _check_env(cls, v: str) -> str:
        if v not in {"local", "dev", "prod"}:
            raise ValueError("env must be local, dev or prod")
        return v

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
