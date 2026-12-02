#!/usr/bin/env python3
"""Search, probe and fetch NVIDIA SimReady assets.

    python tools/simready.py --endpoint https://hf-mirror.com search plate --limit 5
    python tools/simready.py search cabinet --require-joint prismatic
    python tools/simready.py search cube --source api --dataset PalatialSim/palatial-nv-asset-library
    python tools/simready.py --index-cache /data/simready-cache/simready-index.json index
    python tools/simready.py probe fixture_cabinet_b01
    python tools/simready.py fetch fixture_cabinet_b01 --dest /data/simready-cache

Search tries the SimReady Central USD Search API first (every publisher's Hub dataset, semantic
ranking), degrades to the cached catalog written by ``index``, then to the Hub tree listing of
``$HF_ENDPOINT``. ``--source`` pins one rung; each hit reports which one answered. The Hub endpoint
defaults to $HF_ENDPOINT, then https://huggingface.co; the search endpoint defaults to
$SIMREADY_SEARCH_ENDPOINT. Options before the subcommand are global; put them there. Fetch resolves
the branch to a commit sha first and prints it, so a later fetch can reproduce a search.
"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from datafarm.adapters.assets.simready import (SEARCH_SOURCES, Candidate, SimReadyClient, SimReadyError,
                                               endpoint_from_env, index_cache_from_env,
                                               search_endpoint_from_env, thumbnails_only_skip)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--endpoint', default=endpoint_from_env(), help='Hub endpoint ($HF_ENDPOINT)')
    parser.add_argument('--search-endpoint', default=search_endpoint_from_env(),
                        help='SimReady Central USD Search API ($SIMREADY_SEARCH_ENDPOINT)')
    parser.add_argument('--index-cache', type=Path, default=index_cache_from_env(),
                        help='catalog cache written by `index` and read when the API is unreachable')
    parser.add_argument('--revision', default='main', help='branch or 40-hex commit sha')
    sub = parser.add_subparsers(dest='command', required=True)
    search = sub.add_parser('search')
    search.add_argument('terms', nargs='+')
    search.add_argument('--limit', type=int, default=10)
    search.add_argument('--source', choices=SEARCH_SOURCES, default=os.environ.get('SIMREADY_SEARCH_SOURCE', 'auto'))
    search.add_argument('--dataset', help='keep only hits from this Hub dataset')
    search.add_argument('--require-joint', choices=['prismatic', 'revolute'])
    search.add_argument('--context', nargs='*', default=[], help='terms scored against source collection and joint names')
    search.add_argument('--probe', action='store_true', help='read license, collection and joints of each hit')
    search.add_argument('--min-joints', type=int, default=1)
    index = sub.add_parser('index', help='cache the whole catalog for offline/blocked searches')
    index.add_argument('--dest', type=Path, help='cache path (defaults to --index-cache)')
    probe = sub.add_parser('probe')
    probe.add_argument('assets', nargs='+')
    probe.add_argument('--dataset', help='Hub dataset the asset belongs to')
    probe.add_argument('--commit', help='commit sha for a non-default --dataset (from a search hit)')
    fetch = sub.add_parser('fetch')
    fetch.add_argument('assets', nargs='+')
    fetch.add_argument('--dest', type=Path, required=True)
    fetch.add_argument('--dataset', help='Hub dataset the asset belongs to')
    fetch.add_argument('--commit', help='commit sha for a non-default --dataset (from a search hit)')
    fetch.add_argument('--all-files', action='store_true', help='also download texture preview thumbnails')
    args = parser.parse_args()
    client = SimReadyClient(endpoint=args.endpoint, revision=args.revision,
                            search_endpoint=args.search_endpoint, index_cache=args.index_cache)
    note = lambda message: print(message, file=sys.stderr, flush=True)
    try:
        if args.command == 'index':
            target = args.dest or args.index_cache
            if target is None:
                note('index needs --dest or --index-cache, written before the subcommand')
                return 2
            document = client.refresh_index(target, log=note)
            print(json.dumps({k: document[k] for k in ('schema', 'search_endpoint', 'captured_at', 'total', 'asset_count')}
                             | {'cache': str(target)}, indent=2, ensure_ascii=False))
            return 0
        if args.command == 'search':
            found = client.search(args.terms, source=args.source, context=args.context, limit=args.limit,
                                  probe=args.probe, require_joint=args.require_joint,
                                  min_joints=args.min_joints, dataset=args.dataset, log=note)
            out = {'terms': args.terms,
                   'sources': sorted({c.source for c in found if c.source}) or [args.source],
                   'revisions': sorted({c.revision for c in found if c.revision}),
                   'results': [c.to_dict() for c in found]}
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        revision = client.pin()
        if args.command == 'probe':
            out = {'revision': revision, 'results': [client.probe(
                Candidate(asset=a, score=0.0, dataset=args.dataset, revision=args.commit)).to_dict()
                for a in args.assets]}
        else:
            skip = None if args.all_files else thumbnails_only_skip
            out = {'revision': revision, 'results': []}
            for asset in args.assets:
                manifest = client.fetch(asset, args.dest, skip=skip, log=lambda m: note('fetch ' + m),
                                        dataset=args.dataset, revision=args.commit)
                out['results'].append({k: manifest[k] for k in
                                       ('asset', 'dataset', 'package_id', 'license', 'bom_sha256', 'root_usds')}
                                      | {'revision': manifest['revision'],
                                         'files': len(manifest['files']), 'skipped': len(manifest['skipped'])})
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except SimReadyError as exc:
        print(json.dumps({
            'ok': False,
            'command': args.command,
            'error': str(exc),
            'attempts': getattr(exc, 'attempts', []),
            'endpoint': args.endpoint,
            'search_endpoint': args.search_endpoint,
            'index_cache': str(args.index_cache) if args.index_cache else None,
            'source': getattr(args, 'source', None),
            'dataset': getattr(args, 'dataset', None),
        }, indent=2, ensure_ascii=False))
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
