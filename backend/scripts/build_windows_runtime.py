"""Build a Windows x64 Python runtime (embeddable CPython + win_amd64 wheels) for cross-bundling.

PyInstaller cannot cross-compile, so the Windows app ships python.exe plus site-packages
under app/src-tauri/winpy/ (bundled as ``pyruntime/``). Works from macOS/Linux/Windows.
Idempotent: winpy/ is wiped and rebuilt on every run. Wheels only, hash-checked, no shell.
"""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PY_VERSION = "3.12.10"
EMBED_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
# SHA-256 of the file served by python.org for the URL above (python.org lists no SHA-256).
EMBED_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
PLATFORM = "x86_64-pc-windows-msvc"

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
OUT = ROOT / "app" / "src-tauri" / "winpy"
SITE = OUT / "Lib" / "site-packages"


def run(args: list[str], **kw: object) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, check=True, **kw)  # type: ignore[call-overload]


def download(dest: Path) -> None:
    print(f"downloading {EMBED_URL}", flush=True)
    if not EMBED_URL.startswith("https://www.python.org/"):
        raise SystemExit("refusing non-python.org URL")
    with urllib.request.urlopen(EMBED_URL, timeout=120) as r:  # noqa: S310
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != EMBED_SHA256:
        raise SystemExit(f"SHA-256 mismatch for embeddable zip: got {digest}")
    dest.write_bytes(data)


def main() -> int:
    if shutil.which("uv") is None:
        raise SystemExit("uv not found on PATH")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        zpath = tmp / "embed.zip"
        download(zpath)
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():  # zip-slip guard
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    raise SystemExit(f"unsafe path in zip: {name}")
            z.extractall(OUT)
        SITE.mkdir(parents=True)

        reqs = tmp / "requirements.txt"
        with reqs.open("w") as f:
            run(
                ["uv", "export", "--no-dev", "--frozen", "--no-emit-project", "--no-header"],
                cwd=BACKEND,
                stdout=f,
            )
        target = [
            "--target",
            str(SITE),
            "--python-platform",
            PLATFORM,
            "--python-version",
            "3.12",
            "--only-binary",
            ":all:",
        ]
        run(["uv", "pip", "install", *target, "--require-hashes", "-r", str(reqs)], cwd=BACKEND)

        wheels = tmp / "wheels"
        run(["uv", "build", "--wheel", "--out-dir", str(wheels)], cwd=BACKEND)
        built = sorted(wheels.glob("mrscholar_backend-*.whl"))
        if len(built) != 1:
            raise SystemExit(f"expected one project wheel, found {built}")
        run(["uv", "pip", "install", *target, "--no-deps", str(built[0])], cwd=BACKEND)

    # Where mrscholar_backend.content looks via MRSCHOLAR_CONTENT_DIR / MRSCHOLAR_SEED_DIR
    # (set by backend.rs): <pyruntime>/content and <pyruntime>/data/seed.
    shutil.copytree(ROOT / "content", OUT / "content")
    (OUT / "data").mkdir()
    shutil.copytree(ROOT / "data" / "seed", OUT / "data" / "seed")

    pth = OUT / f"python{''.join(PY_VERSION.split('.')[:2])}._pth"
    if not pth.is_file():
        raise SystemExit(f"missing {pth.name} in embeddable runtime")
    pth.write_text(
        f"python{''.join(PY_VERSION.split('.')[:2])}.zip\n.\nLib\\site-packages\nimport site\n",
        encoding="utf-8",
    )

    # Fail loudly if the key pieces are missing.
    required = [
        OUT / "python.exe",
        SITE / "mrscholar_backend" / "__main__.py",
        OUT / "content" / "index.json",
        OUT / "data" / "seed" / "universities.json",
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if not list(SITE.glob("pydantic_core/*win_amd64.pyd")):
        missing.append("pydantic_core *win_amd64.pyd")
    if missing:
        raise SystemExit(f"runtime incomplete, missing: {missing}")
    print(f"Windows runtime ready: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
