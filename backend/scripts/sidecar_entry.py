"""PyInstaller entry point (absolute imports, so the package works when frozen)."""

import sys

from mrscholar_backend.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
