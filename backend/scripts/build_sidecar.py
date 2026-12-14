"""Build the PyInstaller sidecar binary into app/src-tauri/binaries/."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
CONTENT = BACKEND.parent / "content"
SEED = BACKEND.parent / "data" / "seed"
OUT_DIR = BACKEND.parent / "app" / "src-tauri" / "binaries"


def main() -> int:
    triple = subprocess.run(
        ["rustc", "--print", "host-tuple"], check=True, capture_output=True, text=True
    ).stdout.strip()
    ext = ".exe" if sys.platform == "win32" else ""
    name = "mrscholar-backend"
    entry = BACKEND / "scripts" / "sidecar_entry.py"
    work = BACKEND / "build"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--console",
            "--name",
            name,
            "--paths",
            str(BACKEND / "src"),
            "--distpath",
            str(work / "dist"),
            "--workpath",
            str(work / "work"),
            "--specpath",
            str(work),
            "--collect-submodules",
            "uvicorn",
            # migrations are loaded with importlib (digit-leading names), so collect them
            "--collect-submodules",
            "mrscholar_backend",
            # built-in content, read via sys._MEIPASS/content (see mrscholar_backend.content)
            "--add-data",
            f"{CONTENT}{os.pathsep}content",
            "--add-data",
            f"{SEED}{os.pathsep}data/seed",
            "--hidden-import",
            "sqlalchemy.dialects.sqlite",
            "--hidden-import",
            "mrscholar_backend",
            str(entry),
        ],
        check=True,
        cwd=BACKEND,
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / f"{name}-{triple}{ext}"
    shutil.copy2(work / "dist" / f"{name}{ext}", target)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
