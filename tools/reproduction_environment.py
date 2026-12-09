#!/usr/bin/env python3
"""Thin stdlib-host environment installer, inventory and L0-L2 probe."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datafarm.entry.reproduction_environment import main  # noqa: E402
if __name__ == "__main__":
    raise SystemExit(main())
