"""Thin wrapper for `python -m datafarm.entry.e2e`."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from datafarm.entry.e2e import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
