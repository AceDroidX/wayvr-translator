"""XDG configuration management for WayVR Translator."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .i18n import default_system_prompt


@dataclass
class AppConfig:
    language: str = "auto"
    base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    api_key: str = ""
    model: str = "gemini-3.5-flash-lite"
    proxy_url: str = ""
    system_prompt: str = field(default_factory=lambda: default_system_prompt("auto"))
    font_size: int = 22
    max_history: int = 30
    compress_image: bool = True
    max_image_dim: int = 1600
    jpeg_quality: int = 85
    crop_top_enabled: bool = False
    crop_top_px: int = 36
    restore_token: str = ""
    sync_wayvr_panel: bool = True
    wayvr_panel_name: str = "wayvr-translator"
    haptics_intensity: float = 0.85
    haptics_duration: float = 0.25

    def effective_api_key(self) -> str:
        if self.api_key.strip():
            return self.api_key.strip()
        for env_name in (
            "WAYVR_TRANSLATOR_API_KEY",
            "GEMINI_API_KEY",
            "OPENAI_API_KEY",
        ):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""


def get_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg)
    else:
        base = Path.home() / ".config"
    return base / "wayvr-translator"


def get_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        base = Path(xdg)
    else:
        base = Path.home() / ".cache"
    cache_dir = base / "wayvr-translator"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path or get_config_path()
    if not cfg_path.exists():
        cfg = AppConfig()
        save_config(cfg, cfg_path)
        return cfg

    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return AppConfig()

    defaults = asdict(AppConfig())
    merged = {k: raw.get(k, v) for k, v in defaults.items()}
    return AppConfig(**merged)


def save_config(cfg: AppConfig, path: Path | None = None) -> None:
    cfg_path = path or get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(cfg_path.parent),
        prefix=".config-",
        suffix=".tmp",
    )
    try:
        os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp_name, cfg_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
