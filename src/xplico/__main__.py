"""Allow running the CLI with `python -m xplico`."""

from __future__ import annotations

from xplico.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
