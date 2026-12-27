"""All configuration, read from environment variables (CLAUDE.md section 10)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Every field maps to the upper-case environment variable."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    plates_root: Path = Path("/plates")
    uploads_root: Path = Path("/uploads")
    data_root: Path = Path("/data")
    models_root: Path = Path("/models")
    model_repos_root: Path = Path("/models")
    ocio_config: str = ""

    prompts_root: Path = Path("prompts")
    scope_source: Literal["typed", "mock"] = "typed"

    video_start_frame: int = Field(default=1001, ge=0)

    database_url: str = "postgresql+pg8000://autotate:autotate@postgres:5432/autotate"
    redis_url: str = "redis://redis:6379/0"

    vlm_backend: Literal["mock", "vllm"] = "mock"
    vlm_base_url: str = "http://vlm:8000/v1"
    vlm_model: str = ""

    segmenter_backend: Literal["mock", "real"] = "mock"
    segmenter_base_url: str = "http://segmenter:8001"
    gdino_model_path: str = ""
    gdino_box_threshold: float = Field(default=0.30, ge=0.0, le=1.0)
    gdino_text_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    sam2_checkpoint_path: str = ""
    sam2_config: str = ""
    sam2_repo_path: str = ""
    """The local checkout of the SAM 2 source code, which is imported from there."""

    depth_backend: Literal["none", "moge", "mock"] = "none"
    moge_model_path: str = ""

    example_backend: Literal["none", "owlv2", "mock"] = "none"
    owlv2_model_path: str = ""
    owlv2_threshold: float = Field(default=0.6, ge=0.0, le=1.0)

    max_keyframes: int = Field(default=12, ge=3)
    chroma_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    camera_static_threshold: float = Field(default=0.02, ge=0.0, le=1.0)
    keyframe_view_shift: float = Field(default=0.15, gt=0.0, le=1.0)
    keyframe_new_content: float = Field(default=0.05, gt=0.0, le=1.0)
    tracking_frame_change: float = Field(default=0.05, ge=0.0, le=1.0)
    tracking_max_gap: int = Field(default=12, ge=1)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, read once from the environment."""
    return Settings()
