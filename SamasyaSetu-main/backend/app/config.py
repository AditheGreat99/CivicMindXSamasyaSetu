from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_key: str = ""
    supabase_jwt_secret: str = ""

    # Azure Storage
    azure_storage_connection_string: str = ""
    azure_storage_container: str = "media"

    # Azure Service Bus
    servicebus_connection_string: str = ""
    service_bus_queue_name: str = "feedback-raw"
    service_bus_dlq_name: str = "feedback-dlq"

    # Azure Redis
    azure_redis_connection_string: str = ""

    # Azure Speech
    azure_speech_key: str = ""
    azure_speech_region: str = "centralindia"

    # Google AI (Gemini)
    google_api_key: str = ""

    # App
    app_env: str = "development"
    log_level: str = "INFO"
    allowed_origins: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
