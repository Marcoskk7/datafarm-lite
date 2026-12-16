#!/usr/bin/env python3
"""Source-checkout observation quality gate; no rendering or mutation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datafarm.entry.observation_quality_cli import main

if __name__ == "__main__":
    raise SystemExit(main())
