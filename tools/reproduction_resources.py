#!/usr/bin/env python3
"""Explicit resource manifests, verified backups and locator bindings."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from datafarm.entry.reproduction_resources import main  # noqa: E402

if __name__ == '__main__':
    raise SystemExit(main())
