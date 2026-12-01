#!/usr/bin/env python3
"""Migrate prepared scene assets into portable, checked MJCF packages."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from datafarm.entry.mujoco_migration import migrate_prepared  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402


def run(work, recipes_path=None):
    prepared = json.loads((work / 'prepared.json').read_text(encoding='utf-8'))
    recipes = json.loads(recipes_path.read_text(encoding='utf-8')) if recipes_path else {}
    results = migrate_prepared(work, ArtifactStore(work / 'store'), prepared, recipes)
    for asset_id, result in results.items():
        print(f"{asset_id}: {result['status']} {result.get('reason', result.get('package', ''))}")
    return int(not results or any(result['status'] == 'blocked' for result in results.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--recipes', type=Path)
    args = parser.parse_args()
    return run(args.work, args.recipes)


if __name__ == '__main__':
    raise SystemExit(main())
