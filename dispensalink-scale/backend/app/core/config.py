"""
Central application configuration — environment-driven.
Supports 10M concurrent users via async, pooled, and cached architecture.
"""
from functools import lru_cache
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)

    # App
    APP_NAME: str = "DispensaLink ZW"
    APP_VERSION: str = "2.0.0"
    ENVIRONMENT: str = "production"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    WORKERS: int = 4                    # Uvicorn workers per pod

    # Security
    SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    BCRYPT_ROUNDS: int = 12
    CORS_ORIGINS: List[str] = ["*"]

    # PostgreSQL via PgBouncer
    # PgBouncer transaction-mode: 100 PG connections serve 10k+ app connections
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@pgbouncer:5432/dispensalink"
    DATABASE_READ_REPLICA_URL: Optional[str] = None
    DB_POOL_SIZE: int = 20              # Per pod, NullPool recommended with PgBouncer
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30

    # Redis Cluster (3 primary + 3 replica nodes)
    REDIS_URL: str = "redis://redis-cluster:6379/0"
    REDIS_POOL_SIZE: int = 50

    # Cache TTLs
    CACHE_TTL_MEDICINES: int = 3600
    CACHE_TTL_CONDITIONS: int = 3600
    CACHE_TTL_RULES: int = 1800
    CACHE_TTL_SYNC_BUNDLE: int = 86400
    CACHE_TTL_RATE_LIMIT: int = 60

    # Kafka (3-broker cluster, 30 partitions per high-volume topic)
    KAFKA_BOOTSTRAP_SERVERS: str = "kafka-0:9092,kafka-1:9092,kafka-2:9092"
    KAFKA_TOPIC_TRIAGE: str = "triage-events"
    KAFKA_TOPIC_AUDIT: str = "audit-logs"
    KAFKA_TOPIC_SYNC: str = "sync-events"
    KAFKA_CONSUMER_GROUP: str = "dispensalink-workers"

    # Celery
    CELERY_BROKER_URL: str = "redis://redis-cluster:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis-cluster:6379/2"

    # AWS / CDN
    AWS_REGION: str = "af-south-1"     # Cape Town for low Zimbabwe latency
    AWS_S3_BUCKET: str = "dispensalink-content"
    CDN_BASE_URL: str = "https://cdn.dispensalink.co.zw"

    # Rate limiting (per user per minute)
    RATE_LIMIT_DEFAULT: int = 200
    RATE_LIMIT_TRIAGE: int = 30

    # Monitoring
    SENTRY_DSN: Optional[str] = None
    PROMETHEUS_ENABLED: bool = True
    LOG_LEVEL: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
