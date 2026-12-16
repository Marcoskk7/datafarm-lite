"""Export quality-admitted training samples; ordinary episode_export remains archival."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from datafarm.adapters.export.quality_hdf5 import write_training_sample
from datafarm.kernel.store import ArtifactStore


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('store', 'episode-ref', 'quality-receipt-ref', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument("--measurement-transport-policy", type=Path)
    parser.add_argument("--binary-geometry-policy", type=Path)
    parser.add_argument('--modality', action='append', choices=('state_action', 'rgb'))
    parser.add_argument('--camera-id', action='append', default=[])
    parser.add_argument('--segment', nargs=2, type=int, metavar=('START', 'END'))
    args = parser.parse_args(argv)
    try:
        def read(path, key):
            value = json.loads(path.read_text(encoding='utf-8-sig'))
            return value.get(key, value)
        from datafarm.kernel.measurement_transport import read_policy, transport_scope
        from datafarm.kernel.measurement_geometry_codec import read_binary_geometry_policy, binary_geometry_scope
        with transport_scope(read_policy(args.measurement_transport_policy) if args.measurement_transport_policy else None):
            with binary_geometry_scope(read_binary_geometry_policy(args.binary_geometry_policy) if args.binary_geometry_policy else None):
                report = write_training_sample(ArtifactStore(args.store), read(args.episode_ref, 'episode_ref'),
                    read(args.quality_receipt_ref, 'quality_receipt_ref'), args.output,
                    modalities=tuple(args.modality or ['state_action', 'rgb']), camera_ids=args.camera_id,
                    segment=args.segment)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f'{type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
