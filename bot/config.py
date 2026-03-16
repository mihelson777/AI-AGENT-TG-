from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional


class Settings(BaseSettings):
    # --- Telegram Bot ---
    bot_token: str
    admin_user_id: int = 0

    # --- Telegram Userbot (Telethon) ---
    tg_api_id: int = 0
    tg_api_hash: str = ""
    tg_phone: str = ""

    # --- LLM API Keys ---
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    google_api_key: Optional[str] = None
    deepseek_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None

    # --- News / Data APIs (optional) ---
    cryptopanic_api_key: Optional[str] = None

    # --- Vanessa admin (your main TG account) ---
    vanessa_boss: str = ""  # @username of your main account, e.g. crypto_pro01

    # --- Channels ---
    my_channels: str = ""
    target_channels: str = ""

    # --- Agent Limits ---
    daily_post_limit: int = Field(default=5, ge=1, le=50)
    daily_comment_limit: int = Field(default=20, ge=1, le=100)
    daily_dm_limit: int = Field(default=10, ge=1, le=50)

    # --- Safety delays (seconds) ---
    comment_delay_min: float = Field(default=60.0, ge=10)
    comment_delay_max: float = Field(default=600.0, ge=60)
    dm_delay_min: float = Field(default=30.0, ge=10)
    dm_delay_max: float = Field(default=120.0, ge=30)
    night_pause_start: int = Field(default=0, ge=0, le=23)
    night_pause_end: int = Field(default=8, ge=0, le=23)

    # --- Chat bot settings (legacy) ---
    max_history_messages: int = Field(default=20, ge=1, le=100)
    rate_limit_per_minute: int = Field(default=10, ge=1, le=120)
    stream_chunk_size: int = Field(default=15, ge=5, le=100)
    stream_edit_interval: float = Field(default=1.0, ge=0.5, le=5.0)

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def available_models(self) -> dict[str, str]:
        models: dict[str, str] = {}
        if self.openai_api_key:
            models["gpt-4o"] = "GPT-4o (OpenAI)"
        if self.anthropic_api_key:
            models["claude-3.5-sonnet"] = "Claude 3.5 Sonnet"
        if self.google_api_key:
            models["gemini-2.0-flash"] = "Gemini 2.0 Flash"
        if self.deepseek_api_key:
            models["deepseek-v3"] = "DeepSeek V3"
        if self.groq_api_key:
            models["groq-llama"] = "Llama 3.3 70B (Groq)"
        return models

    @property
    def default_model(self) -> str | None:
        models = self.available_models
        if not models:
            return None
        priority = ["gpt-4o", "claude-3.5-sonnet", "groq-llama", "gemini-2.0-flash", "deepseek-v3"]
        for model_id in priority:
            if model_id in models:
                return model_id
        return next(iter(models))

    @property
    def my_channels_list(self) -> list[str]:
        if not self.my_channels:
            return []
        return [ch.strip() for ch in self.my_channels.split(",") if ch.strip()]

    @property
    def target_channels_list(self) -> list[str]:
        if not self.target_channels:
            return []
        return [ch.strip() for ch in self.target_channels.split(",") if ch.strip()]

    @property
    def userbot_configured(self) -> bool:
        return bool(self.tg_api_id and self.tg_api_hash and self.tg_phone)


settings = Settings()
