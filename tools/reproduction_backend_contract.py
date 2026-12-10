#!/usr/bin/env python3
"""Read-only backend contract inventory and explicit smoke readback (not a simulator run)."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datafarm.entry.reproduction_backend_contract import main
if __name__ == "__main__":
    raise SystemExit(main())
