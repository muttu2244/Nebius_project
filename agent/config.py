"""Configuration for the AI Job & Market Intelligence Agent.



Every setting comes from an environment variable (optionally via a .env file),

so no key is ever hard-coded. Every setting has a safe default so the whole

pipeline can be demonstrated with zero credentials using ``--offline``.

"""



from __future__ import annotations



import os

from dataclasses import dataclass, field

from pathlib import Path



from .models import local_today



try:  # dotenv is optional: the agent still runs off real env vars without it

    from dotenv import load_dotenv

except ImportError:  # pragma: no cover - depends on install

    load_dotenv = None  # type: ignore[assignment]



PROJECT_ROOT = Path(__file__).resolve().parent.parent



DEFAULT_JOB_QUERIES = (

    "Staff Machine Learning Engineer job",

    "Principal AI Engineer LLM job",

    "Lead MLOps Engineer job opening",

    "AI Solutions Architect job",

)



DEFAULT_NEWS_QUERIES = (

    "AI industry hiring trends",

    "machine learning engineer salary trends",

)



DEFAULT_TECH_BUSINESS_NEWS_QUERIES = (

    # Companies releasing product/tooling: what they launched, their features, how it helps businesses.

    "company launches new AI product",

    "AI platform releases new model",

    "AI startup shipping agentic workflow tool",

)



DEFAULT_SENIORITY_KEYWORDS = (

    "staff",

    "principal",

    "lead",

    "architect",

    "manager",

    "head of",

    "director",

)





def _env(name: str, default: str | None = None) -> str | None:

    value = os.environ.get(name)

    if value is None:

        return default

    value = value.strip()

    return value or default





def _flag(name: str, default: bool = False) -> bool:

    raw = _env(name)

    if raw is None:

        return default

    return raw.lower() in {"1", "true", "yes", "on"}





def _number(name: str, default: float) -> float:

    raw = _env(name)

    if raw is None:

        return default

    try:

        return float(raw)

    except ValueError:

        return default





def _whole(name: str, default: int) -> int:

    return int(_number(name, float(default)))





def _items(name: str, default: tuple[str, ...]) -> tuple[str, ...]:

    raw = _env(name)

    if not raw:

        return default

    parts = [part.strip() for part in raw.split(",")]

    cleaned = tuple(part for part in parts if part)

    return cleaned or default





@dataclass(frozen=True)

class Settings:

    """Immutable, fully resolved run configuration."""



    offline: bool = False

    # The calendar day the digest belongs to, in this machine's local time zone.

    run_date: str = field(default_factory=local_today)



    # --- Nebius Token Factory (LLM inference) -------------------------------

    nebius_api_key: str | None = None

    nebius_model: str = "Qwen/Qwen3-30B-A3B-Instruct-2507"

    nebius_base_url: str = "https://api.tokenfactory.nebius.com/v1/"



    # --- Tavily (web search) ------------------------------------------------

    tavily_api_key: str | None = None



    # --- What we look for ---------------------------------------------------

    job_queries: tuple[str, ...] = DEFAULT_JOB_QUERIES

    news_queries: tuple[str, ...] = DEFAULT_NEWS_QUERIES

    tech_business_news_queries: tuple[str, ...] = DEFAULT_TECH_BUSINESS_NEWS_QUERIES

    search_news: bool = True

    seniority_keywords: tuple[str, ...] = DEFAULT_SENIORITY_KEYWORDS

    results_per_query: int = 5

    max_results_per_run: int = 40

    max_followup_rounds: int = 1

    min_quality_score: int = 5



    # --- Where state and output live ----------------------------------------

    db_path: Path = PROJECT_ROOT / "data" / "agent.sqlite3"

    digests_dir: Path = PROJECT_ROOT / "digests"

    logs_dir: Path = PROJECT_ROOT / "logs"

    deliver_webhook_url: str | None = None

    http_timeout_seconds: float = 30.0



    # --- Budget / credit guardrails ------------------------------------------

    # The Builder Program's current listing grants $25 of Token Factory credit

    # (expires 90 days after issue); override with NEBIUS_CREDIT_USD.

    nebius_credit_usd: float = 25.0

    nebius_usd_per_million_tokens: float = 0.55

    tavily_credit_total: int = 1000

    tavily_credits_per_search: int = 1

    low_credit_fraction: float = 0.20



    # --- Reliability ---------------------------------------------------------

    llm_max_retries: int = 2

    llm_retry_backoff_seconds: float = 1.5



    # --- WhatsApp Business Cloud API (daily delivery) ------------------------

    # Send the daily digest to your WhatsApp Business number. Requires a valid

    # access token from the Meta WhatsApp Business Cloud API.

    whatsapp_phone_number: str | None = None

    # Meta's "Phone number ID" (WhatsApp > API Setup): the URL path segment for

    # POST /{version}/{phone_number_id}/messages. The recipient MSISDN goes in

    # the payload, not the path.

    whatsapp_phone_number_id: str | None = None

    whatsapp_access_token: str | None = None

    whatsapp_api_version: str = "18.0"

    whatsapp_reply_to_thread: bool = False



    @property

    def live_search_ready(self) -> bool:

        return bool(self.tavily_api_key)



    @property

    def live_llm_ready(self) -> bool:

        return bool(self.nebius_api_key)



    @property

    def all_queries(self) -> tuple[str, ...]:

        """Every query the daily run executes: jobs plus news."""



        queries = list(self.job_queries) + list(self.news_queries)
        if self.search_news:
            queries.extend(self.tech_business_news_queries)
        return tuple(queries)



    @property

    def all_news_queries(self) -> tuple[str, ...]:

        """Jobs never included; news queries plus tech/business news queries.



        This is the full set of queries the daily run executes when ``search_news``

        is true, in two pools: the legacy ``news_queries`` and the newer

        ``tech_business_news_queries``.

        """



        return self.news_queries + self.tech_business_news_queries



    def ensure_directories(self) -> None:

        for path in (self.db_path.parent, self.digests_dir, self.logs_dir):

            path.mkdir(parents=True, exist_ok=True)





def load_settings(

    *,

    offline: bool | None = None,

    run_date: str | None = None,

    env_file: Path | None = None,

    overrides: dict[str, object] | None = None,

) -> Settings:

    """Build :class:`Settings` from the environment.



    ``offline=True`` forces the fully local, credential-free path. ``offline``

    left as ``None`` is auto-detected: if either live credential is missing we

    run offline so a demo never crashes on a missing key.

    """



    if load_dotenv is not None:

        load_dotenv(dotenv_path=env_file or PROJECT_ROOT / ".env", override=False)



    values: dict[str, object] = {

        "run_date": run_date or os.environ.get("RUN_DATE") or local_today(),

        "nebius_api_key": _env("NEBIUS_API_KEY"),

        "nebius_model": _env("NEBIUS_MODEL", "Qwen/Qwen3-30B-A3B-Instruct-2507"),

        "nebius_base_url": _env(

            "NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1/"

        ),

        "tavily_api_key": _env("TAVILY_API_KEY"),

        "job_queries": _items("JOB_QUERIES", DEFAULT_JOB_QUERIES),

        "news_queries": _items("NEWS_QUERIES", DEFAULT_NEWS_QUERIES),

        "tech_business_news_queries": _items(

            "TECH_BUSINESS_NEWS_QUERIES", DEFAULT_TECH_BUSINESS_NEWS_QUERIES

        ),

        "search_news": _flag("SEARCH_NEWS", True),

        "seniority_keywords": _items("SENIORITY_KEYWORDS", DEFAULT_SENIORITY_KEYWORDS),

        "results_per_query": _whole("RESULTS_PER_QUERY", 5),

        "max_results_per_run": _whole("MAX_RESULTS_PER_RUN", 40),

        "max_followup_rounds": _whole("MAX_FOLLOWUP_ROUNDS", 1),

        "min_quality_score": _whole("MIN_QUALITY_SCORE", 5),

        "db_path": Path(_env("DB_PATH", str(PROJECT_ROOT / "data" / "agent.sqlite3"))),

        "digests_dir": Path(_env("DIGESTS_DIR", str(PROJECT_ROOT / "digests"))),

        "logs_dir": Path(_env("LOGS_DIR", str(PROJECT_ROOT / "logs"))),

        "deliver_webhook_url": _env("DIGEST_WEBHOOK_URL"),

        "http_timeout_seconds": _number("HTTP_TIMEOUT_SECONDS", 30.0),

        "nebius_credit_usd": _number("NEBIUS_CREDIT_USD", 25.0),

        "nebius_usd_per_million_tokens": _number("NEBIUS_USD_PER_MTOK", 0.55),

        "tavily_credit_total": _whole("TAVILY_CREDIT_TOTAL", 1000),

        "tavily_credits_per_search": _whole("TAVILY_CREDITS_PER_SEARCH", 1),

        "low_credit_fraction": _number("LOW_CREDIT_FRACTION", 0.20),

        "llm_max_retries": _whole("LLM_MAX_RETRIES", 2),

        "llm_retry_backoff_seconds": _number("LLM_RETRY_BACKOFF_SECONDS", 1.5),

        # --- WhatsApp Business Cloud API (daily delivery) --------------------

        "whatsapp_phone_number": _env("WHATSAPP_PHONE_NUMBER"),

        "whatsapp_phone_number_id": _env("WHATSAPP_PHONE_NUMBER_ID"),

        "whatsapp_access_token": _env("WHATSAPP_ACCESS_TOKEN"),

        "whatsapp_api_version": _env("WHATSAPP_API_VERSION", "18.0"),

        "whatsapp_reply_to_thread": _flag("WHATSAPP_REPLY_TO_THREAD", False),

    }

    if overrides:

        values.update(overrides)



    if offline is None:

        offline = not (values["nebius_api_key"] and values["tavily_api_key"])

    values["offline"] = bool(offline)



    return Settings(**values)  # type: ignore[arg-type]

