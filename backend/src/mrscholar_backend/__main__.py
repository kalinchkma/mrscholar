import argparse
import json
import logging
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from .app import create_app
from .config import Settings


class ReadyServer(uvicorn.Server):
    """uvicorn server that announces its port on stdout once it is listening."""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started and sockets:
            port = sockets[0].getsockname()[1]
            sys.stdout.write(json.dumps({"event": "ready", "port": port}, separators=(",", ":")))
            sys.stdout.write("\n")
            sys.stdout.flush()


def _setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stderr),
        logging.FileHandler(log_dir / "backend.log", encoding="utf-8"),
    ]
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)


def _watch_stdin(server: uvicorn.Server) -> None:
    try:
        while sys.stdin.buffer.read(4096):
            pass
    except (OSError, ValueError):
        pass
    logging.getLogger("mrscholar").info("stdin closed, shutting down")
    server.should_exit = True


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="mrscholar-backend")
    p.add_argument(
        "--data-dir", required=True, type=Path, help="data directory (created if missing)"
    )
    p.add_argument("--no-stdin-watch", action="store_true", help="do not exit on stdin EOF")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    token = os.environ.get("MRSCHOLAR_TOKEN", "")
    if not token.strip():
        print("error: MRSCHOLAR_TOKEN is missing or empty", file=sys.stderr)
        return 2

    data_dir: Path = args.data_dir.expanduser().resolve()
    if data_dir.exists() and not data_dir.is_dir():
        print(f"error: --data-dir {data_dir} exists and is not a directory", file=sys.stderr)
        return 2
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        settings = Settings(data_dir=data_dir, token=token)
        _setup_logging(settings.log_dir)
        app = create_app(settings)
    except OSError as exc:
        print(f"error: cannot use data dir {data_dir}: {exc.strerror or exc}", file=sys.stderr)
        return 2

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    sock.set_inheritable(True)

    config = uvicorn.Config(app, log_config=None, access_log=False, lifespan="on")
    server = ReadyServer(config)
    if not args.no_stdin_watch:
        threading.Thread(target=_watch_stdin, args=(server,), daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
