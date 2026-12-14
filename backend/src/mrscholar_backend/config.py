from dataclasses import dataclass
from pathlib import Path

ALLOWED_ORIGINS = [
    "tauri://localhost",
    "http://tauri.localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    token: str

    def __post_init__(self) -> None:
        if not self.token:
            raise ValueError("auth token must not be empty")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mrscholar.sqlite"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"
