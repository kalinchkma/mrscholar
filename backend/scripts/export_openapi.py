"""Write the OpenAPI schema to app/src/lib/api-schema.json (input for UI type generation).

uv run python scripts/export_openapi.py [output-path]
"""

import json
import secrets
import sys
import tempfile
from pathlib import Path

from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "app" / "src" / "lib" / "api-schema.json"


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Settings(data_dir=Path(tmp), token=secrets.token_hex(8)))
        schema = app.openapi()
        app.state.engine.dispose()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
