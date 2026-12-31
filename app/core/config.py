"""Settings, read from environment variables. Docker Compose sets them from .env."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every value that can be changed without changing code.

    A value without a default here must be set in .env. See .env.example.
    """

    # An error names the missing setting, but never shows passwords.
    model_config = SettingsConfigDict(env_ignore_empty=True, hide_input_in_errors=True)

    blog_api_url: str

    listen_host: str
    mcp_port: int
    # The chat agents reach this gateway here.
    gateway_url: str
    # The website's address, for the links to posts in the chat.
    website_url: str
    # The names under which programs may call the gateway.
    allowed_hosts: list[str]

    rate_limit_per_second: float = Field(gt=0)
    rate_limit_burst: int = Field(ge=1)

    # The same Okta application as the blog. See docs/okta-setup.md.
    okta_issuer: str = ""
    okta_audience: str
    okta_client_id: str = ""
    okta_client_secret: SecretStr = SecretStr("")
    # Okta sends the browser to this address after the sign-in.
    okta_callback_url: str
    okta_callback_port: int

    # The AI model of the website's chat agents. See docs/chat-agents.md.
    openai_api_key: SecretStr = SecretStr("")
    openai_chat_model: str
    # What people without a sign-in may write in the website's chat: each one per hour,
    # and all together per day.
    visitor_questions_per_hour: int = Field(ge=0)
    visitor_questions_per_day: int = Field(ge=0)
    visitor_question_length: int = Field(ge=1, le=4000)


# lru_cache remembers the result, so the settings are read only once.
@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load the settings once and reuse them.

    Returns:
        The settings.
    """
    return Settings()
