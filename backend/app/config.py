from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"

    DATABASE_URL: str = "mysql+asyncmy://app_user:password@mysql:3306/qna"
    REDIS_URL: str = "redis://redis:6379/0"

    JWT_PRIVATE_KEY: str = ""
    JWT_PUBLIC_KEY: str = ""

    # Required for /auth/oauth2-callback to accept X-Auth-Request-* identity
    # headers. Unset (the default) means the callback refuses every request —
    # fail closed, since those headers are otherwise a trivial impersonation
    # vector for anyone with network access to this service. Set this to a
    # random secret and configure the same value in the OAuth2 reverse proxy
    # sitting in front of this service, which must strip any client-supplied
    # copy of this header and set its own.
    OAUTH2_PROXY_SHARED_SECRET: str = ""

    CORS_ORIGINS: str = (
        "http://localhost:8080,http://localhost:8000,http://localhost:5173"
    )
    FRONTEND_URL: str = "http://localhost:8080"
    # HTTPS is the production default. The course's HTTP-only VM needs an
    # explicit opt-out for read-only file citations; never changes refresh
    # cookies or enables development login in production.
    FILE_COOKIE_SECURE: bool = True

    # Bootstrap — set once to create the first admin; ignored once an admin exists
    ADMIN_USERNAME: str = ""
    ADMIN_PASSWORD: str = ""

    # Course grader account — base64 of a bcrypt hash published by course staff.
    # When set, startup keeps an ADMIN user named "grader" with this hash, so
    # staff can sign in to your deployment without you sharing a password.
    GRADER_PASSWORD_HASH: str = ""

    # RAG services, reached by Compose service name (docs/design-rag.md, B.4).
    OLLAMA_URL: str = "http://ollama:11434"
    CHROMA_URL: str = "http://chromadb:8000"
    # Embedding model id -> the Infinity container serving it (B.2). Set as
    # JSON in the environment to override.
    INFINITY_ENDPOINTS: dict[str, str] = {
        "sentence-transformers/all-MiniLM-L6-v2": "http://infinity-minilm:7997",
        "Alibaba-NLP/gte-Qwen2-1.5B-instruct": "http://infinity-gte:7997",
    }

    # Uploaded originals and cloned repositories (backend_files volume, C.2)
    FILES_DIR: str = "/data/files"

    # Retrieval and generation (D.8). Identical on every call, so none of
    # them becomes an extra comparison axis.
    RAG_TOP_K: int = 5
    # "chroma" queries ChromaDB over HTTP. "faiss" searches an index held in
    # this process, built from ChromaDB, which stays the store of record
    # (docs/faiss-retrieval.md).
    RAG_RETRIEVER: Literal["chroma", "faiss"] = "chroma"
    # Up to this many chunks, Faiss compares the question with every chunk
    # (exact). Above it, an approximate HNSW graph.
    FAISS_EXACT_MAX_CHUNKS: int = 20_000
    # HNSW search width: higher finds more of the true top k, more slowly.
    FAISS_HNSW_EF_SEARCH: int = 128
    # Similar resolved threads shown while a student writes a question. The
    # threshold only fits MiniLM's scores (docs/similar-questions.md).
    SIMILAR_QUESTIONS_THRESHOLD: float = 0.65
    SIMILAR_QUESTIONS_SHOWN: int = 3
    # Auto-answer tasks waiting at once before new ones are skipped (E.1)
    RAG_MAX_PENDING_ANSWERS: int = 20
    OLLAMA_NUM_CTX: int = 4096
    OLLAMA_NUM_PREDICT: int = 384
    OLLAMA_TEMPERATURE: float = 0.0
    OLLAMA_SEED: int = 42
    # Must leave room under the harness's 180 s per-call timeout for a wait
    # behind another generation (D.6).
    OLLAMA_TIMEOUT_SECONDS: float = 150.0
    EMBEDDING_TIMEOUT_SECONDS: float = 60.0

    # Defaults for a course's live auto-answer settings (D.7); keep these
    # equal to the baseline in eval/configs.json.
    RAG_DEFAULT_THRESHOLD: float = 0.45
    RAG_DEFAULT_MODEL: str = "qwen2.5:1.5b"
    RAG_DEFAULT_SYSTEM_PROMPT: str = (
        "Only use the information provided in the tagged context to answer "
        "questions. If the context does not contain enough information to "
        "answer, say so rather than guessing."
    )

    # Lets ingestion fetch pages from private addresses (e.g. a page served
    # from your laptop at host.docker.internal). Honored only in development;
    # production always refuses them (docs/design-rag.md, C.4).
    FETCH_ALLOW_PRIVATE_HOSTS: bool = False

    # GitLab access token for cloning course repositories (T4). A runtime
    # secret: set it in .env (the VM's .env in production), never in code or
    # GitLab CI/CD variables. Needs read_repository on each course repo.
    GITLAB_TOKEN: str = ""
    # The only origin GITLAB_TOKEN is ever sent to. A repository URL on any
    # other host is cloned without credentials.
    GITLAB_URL: str = "https://git.doit.wisc.edu"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"


settings = Settings()
