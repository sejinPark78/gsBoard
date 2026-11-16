1-1 폴더 생성
core/: DB 엔진, 설정 관리, 기본 모델 등 CMS의 심장부가 들어갑니다.

api/: 앞으로 만들 비동기 라우터(게시판, 회원, 관리자 등)가 위치할 곳입니다.

templates/ & static/: 최신 트렌드 UI(Tailwind CSS + HTMX) 파일들이 들어갈 공간입니다.

1-2 .env 파일 작성

# 1. 최신 비동기 전용 패키지 목록 생성
cat << 'EOF' > requirements.txt
fastapi>=0.115.0
uvicorn[standard]>=0.32.0
sqlalchemy[asyncio]>=2.0.36
asyncmy>=0.2.9
aiomysql>=0.2.0
cryptography>=43.0.0
pydantic>=2.10.0
pydantic-settings>=2.6.0
redis>=5.2.0
jinja2>=3.1.4
python-multipart>=0.0.17
EOF

# 2. 환경변수(.env) 파일 생성
cat << 'EOF' > .env
APP_NAME="GS-Board"
DEBUG=True
DB_HOST=db
DB_PORT=3306
DB_USER=gnuuser
DB_PASSWORD=gnupassword
DB_NAME=gnuboard
DB_TABLE_PREFIX=g6_
REDIS_URL="redis://redis:6379/0"
EOF

1-3 Dockerfile docker-compose.yml 파일 생성 
# 1. 최신 Python 베이스 Dockerfile 생성
cat << 'EOF' > Dockerfile
FROM python:3.13-slim

WORKDIR /app

# asyncmy 등 C 확장 모듈 빌드를 위한 최소 패키지 설치
RUN apt-get update && apt-get install -y \
    build-essential \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
EOF

# 2. docker-compose.yml 생성 (Web + MySQL 8.0 + Redis)
cat << 'EOF' > docker-compose.yml
services:
  web:
    build: .
    container_name: gs-board-web
    ports:
      - "8080:8000"
    volumes:
      - .:/app
    env_file:
      - .env
    restart: always
    depends_on:
      - db
      - redis
    environment:
      - TZ=Asia/Seoul

  db:
    image: mysql:8.0
    container_name: gs-board-db
    restart: always
    environment:
      MYSQL_ROOT_PASSWORD: rootpassword
      MYSQL_DATABASE: gnuboard
      MYSQL_USER: gnuuser
      MYSQL_PASSWORD: gnupassword
      TZ: Asia/Seoul
    ports:
      - "3307:3306"
    volumes:
      - gs_db_data:/var/lib/mysql

  redis:
    image: redis:7-alpine
    container_name: gs-board-redis
    restart: always
    volumes:
      - gs_redis_data:/data

volumes:
  gs_db_data:
  gs_redis_data:
EOF

1-4 코어 파일 #1: core/config.py (환경변수 완벽 제어)

cat << 'EOF' > core/config.py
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
    DB_TABLE_PREFIX: str = "g6_"
    
    REDIS_URL: str = "redis://redis:6379/0"

    # 100% 순수 비동기 드라이버(asyncmy) URL 자동 조합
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
EOF

1-5 코어 파일 #2: core/database.py (100% 순수 비동기 엔진)

cat << 'EOF' > core/database.py
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from core.config import settings

# 1. 순수 비동기 엔진 생성 (커넥션 풀 최적화 포함)
async_engine = create_async_engine(
    settings.async_database_url,
    echo=settings.DEBUG,       # 실행되는 SQL 쿼리를 로그에 출력
    pool_pre_ping=True,        # 끊어진 연결 자동 감지 및 복구
    pool_size=10,              # 기본 커넥션 풀 크기
    max_overflow=20,           # 트래픽 폭주 시 추가 허용 연결 수
)

# 2. 비동기 세션 팩토리
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,    # 비동기 환경에서 커밋 후 객체 속성 접근 에러 방지
    autoflush=False,
)

# 3. SQLAlchemy 2.0 최신 DeclarativeBase (비동기 속성 지연 로딩 지원)
class Base(AsyncAttrs, DeclarativeBase):
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

# 4. FastAPI 라우터 주입용 비동기 DB 세션 의존성 함수
async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
EOF

1-6 코어 파일 #3: main.py (비동기 헬스체크 엔드포인트)

cat << 'EOF' > main.py
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from core.config import settings
from core.database import async_engine, get_async_db

# Redis 비동기 클라이언트 초기화
redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 서버 시작 시 동작
    print(f"🚀 [{settings.APP_NAME}] Starting on Python {sys.version}")
    yield
    # 서버 종료 시 리소스 정리
    await async_engine.dispose()
    await redis_client.aclose()
    print(f"🛑 [{settings.APP_NAME}] Shutdown complete.")

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

@app.get("/")
async def system_status(db: AsyncSession = Depends(get_async_db)):
    # 1. 비동기 MySQL 쿼리 테스트
    result = await db.execute(text("SELECT VERSION()"))
    mysql_version = result.scalar()

    # 2. 비동기 Redis 캐시 읽기/쓰기 테스트
    await redis_client.set("gs_status", "Pure Async Active!")
    redis_status = await redis_client.get("gs_status")

    return {
        "project": settings.APP_NAME,
        "python_version": sys.version.split()[0],
        "architecture": "100% Pure Async (FastAPI + SQLAlchemy 2.0 + asyncmy + Redis)",
        "mysql_version": mysql_version,
        "redis_status": redis_status,
    }
EOF



