"""Preferências do usuário salvas em JSON (pasta de destino, qualidade, etc.)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    return Path(base) / "YTDownloader"


def _default_download_dir() -> str:
    downloads = Path.home() / "Downloads"
    return str(downloads if downloads.is_dir() else Path.home())


@dataclass
class Settings:
    download_dir: str = ""
    quality: str = "720p"
    max_parallel: int = 3
    appearance: str = "System"  # System | Light | Dark

    @classmethod
    def load(cls) -> "Settings":
        settings = cls()
        try:
            data = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
            for key, value in data.items():
                if hasattr(settings, key):
                    setattr(settings, key, value)
        except (OSError, ValueError):
            pass
        if not settings.download_dir or not os.path.isdir(settings.download_dir):
            settings.download_dir = _default_download_dir()
        return settings

    def save(self) -> None:
        try:
            folder = config_dir()
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "settings.json").write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass
