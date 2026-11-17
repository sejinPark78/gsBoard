from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    APP_NAME: str = "GS-Board"
    DEBUG: bool = True
    
    DB_HOST: str = "db"
    DB_PORT: int = 3306
    DB_USER: str = "gnuuser"
    DB_PASSWORD: str = "gnupassword"
    DB_NAME: str = "gnuboard"
    DB_TABLE_PREFIX: str = "gs_"
    
    REDIS_URL: str = "redis://redis:6379/0"

    # 이메일 인증 발송용 SMTP 설정 (.env에서 설정 가능)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""      # 예: mychurch@gmail.com
    SMTP_PASSWORD: str = ""  # 구글 16자리 앱 비밀번호

    @property
    def async_database_url(self) -> str:
        return (
            f"mysql+asyncmy://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
