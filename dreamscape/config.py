import os
from pathlib import Path
from pydantic import BaseModel, Field
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseModel):
    model: str = "gemini-3.5-flash-lite"
    data_dir: Path = ROOT / "local_data"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_revision: str = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
    top_k: int = Field(default=4, ge=1, le=5)
    max_distance: float = Field(default=0.72, ge=0, le=2)
    max_revisions: int = Field(default=1, ge=0, le=3)
    max_clarifications: int = Field(default=1, ge=0, le=3)
    max_iterations: int = Field(default=15, ge=3, le=40)
    max_requests: int = Field(default=16, ge=3, le=50)
    max_tool_calls: int = Field(default=4, ge=1, le=8)
    max_output_tokens: int = Field(default=4000, ge=512, le=8000)
    timeout: float = Field(default=60, gt=0, le=180)
    # Sparse-input rule: below these, the Evaluator asks one follow-up question instead of finishing,
    # and if that does not add enough, the reflection leaves the meaning open. 0 disables a check.
    min_dream_words: int = Field(default=6, ge=0, le=200)
    min_personal_consistency: float = Field(default=0.6, ge=0, le=1)

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / ".env", override=False)
        mapping = {"model": "GEMINI_MODEL", "data_dir": "DREAMSCAPE_DATA_DIR",
                   "embedding_model": "EMBEDDING_MODEL", "embedding_revision": "EMBEDDING_REVISION"}
        values = {k: os.environ[v] for k, v in mapping.items() if os.getenv(v)}
        for name in cls.model_fields:
            env = "DREAMSCAPE_" + name.upper()
            if env in os.environ:
                values[name] = os.environ[env]
        return cls(**values)
