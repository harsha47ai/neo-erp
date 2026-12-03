"""Configuration, read from environment variables (and an optional .env file).

Every setting has a safe default so the app runs in mock mode with no secrets.
Nothing secret is ever hard-coded; API keys only come from the environment.
"""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NEO_ERP_",
        env_file=".env",
        extra="ignore",
    )

    # --- Storage -----------------------------------------------------------
    database_url: str = "sqlite:///./neo_erp.db"

    # --- Products ------------------------------------------------------------
    # Which products this container serves: "all" (the Command Centre) or a
    # comma-separated list such as "sales,procurement". See neo_erp/platform/products.py.
    products: str = "all"

    # --- Sign-in ---------------------------------------------------------------
    # headers: callers say who they are with X-Actor-Id (local development, no checks).
    # token: callers sign in at POST /platform/auth/login and send "Authorization: Bearer <token>";
    #        every route that changes data checks the user's role permissions.
    auth_mode: Literal["headers", "token"] = "headers"
    token_ttl_hours: float = 12.0

    # --- Model provider ----------------------------------------------------
    # auto: use Anthropic if ANTHROPIC_API_KEY is set, otherwise the offline mock.
    llm_provider: Literal["auto", "anthropic", "openai_compatible", "mock"] = "auto"
    # Any current Claude model id works.
    model: str = "claude-sonnet-5-5"
    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "NEO_ERP_ANTHROPIC_API_KEY"),
    )
    # For open models served behind an OpenAI-compatible endpoint (vLLM, Ollama, ...).
    openai_base_url: str = "http://localhost:11434/v1"
    openai_api_key: str | None = None
    max_output_tokens: int = 2048

    # --- Limits per agent run ---------------------------------------------
    max_tool_calls: int = 12
    max_model_calls: int = 10
    run_timeout_seconds: float = 90.0
    max_tokens_per_run: int = 60_000
    max_cost_usd_per_run: float = 0.50

    # --- MCP server (python -m neo_erp.mcp_server) -------------------------
    mcp_read_only: bool = False  # hide and refuse every write tool
    mcp_customer_code: str | None = None  # if set, drafts are only allowed for this customer
    mcp_requested_by: str = "mcp-user"  # the person behind the MCP client, as shown in the run trail
    mcp_max_tool_calls: int = 200  # per MCP session; start a new session to reset

    # --- Reliability -------------------------------------------------------
    model_call_timeout_seconds: float = 30.0
    model_max_retries: int = 3
    retry_base_delay_seconds: float = 1.0

    # --- Cost estimate (USD per million tokens) -----------------------------
    # Defaults match the published list price of the default model at the time
    # of writing. Check the Anthropic pricing page and override if they change.
    price_input_per_mtok: float = 2.0
    price_output_per_mtok: float = 10.0

    # --- Observability -----------------------------------------------------
    log_level: str = "INFO"

    def resolved_provider(self) -> str:
        if self.llm_provider != "auto":
            return self.llm_provider
        return "anthropic" if self.anthropic_api_key else "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()
