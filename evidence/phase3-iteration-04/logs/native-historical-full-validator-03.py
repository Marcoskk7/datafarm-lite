"""Read-only independent historical Native validator sidecar; no export or simulator."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import traceback

ROOT = Path('/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research')
R = ROOT / 'iteration-04-camera-quality'
OLD = ROOT / 'iteration-03-grasp-physical'
S = Path('/home/ubuntu/datafarm-i04-regression-1e83fde-exact')
STORE = OLD / 'runs/integration-scene-10/store'
PREFIX = 'native-historical-full-validator-03'
REPORT = R / ('reports/' + PREFIX + '.json')
NAMES = {'manual': 'manual-online-hdf5-12.json', 'cap': 'cap-online-hdf5-16.json'}
ORIGINAL_COMMIT = '1e83fde575b6340b0ca60577dcf883ff12a4971d'
MODULES = ['datafarm.adapters.export.hdf5_native_online', 'datafarm.adapters.export.hdf5_episode',
           'datafarm.expert.episode', 'datafarm.render.native_online_capture',
           'datafarm.render.terminal_capture', 'datafarm.kernel.store', 'datafarm.kernel.io']


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(path):
    st = Path(path).stat()
    return {'bytes': st.st_size, 'mtime_ns': st.st_mtime_ns}


def save(path, value):
    path = Path(path)
    partial = path.with_name(path.name + '.partial')
    partial.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    os.replace(partial, path)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=S, text=True).strip()


def source_audit():
    base = R / 'reports/fixed-source-and-evidence-integrity-01.json'
    expected = json.loads(base.read_text())
    if expected['source_commit'] != ORIGINAL_COMMIT or len(expected['files']) != 988:
        raise ValueError('wrong source inventory')
    errors = []
    for name, pin in expected['files'].items():
        p = S / name
        if sha(p) != pin['sha256'] or bool(p.stat().st_mode & 0o111) != pin['executable']:
            errors.append(name)
    tracked = [p for p in git('ls-files', '-z').split('\0') if p]
    status = git('status', '--porcelain')
    return {'status': 'pass' if not errors and not status and set(tracked) == set(expected['files']) else 'fail',
            'original_commit': ORIGINAL_COMMIT, 'linux_archive_commit': git('rev-parse', 'HEAD'),
            'linux_archive_subject': git('log', '-1', '--format=%s'), 'source_root': str(S),
            'inventory_reference': {'path': str(base), 'sha256': sha(base)},
            'archive_sha256': expected['archive_sha256'], 'checked_files': len(expected['files']),
            'errors': errors, 'git_status': status, 'file_list_exact': set(tracked) == set(expected['files'])}


def child(label):
    start = time.monotonic()
    output = R / ('logs/' + PREFIX + '-' + label + '.result.json')
    progress_path = R / ('logs/' + PREFIX + '-' + label + '.progress.json')
    allowed = {str(p) for p in (output, progress_path, output.with_name(output.name + '.partial'),
                                progress_path.with_name(progress_path.name + '.partial'))}
    blocked = []
    def guard(event, args):
        if event == 'open':
            p, mode, flags = args
            writing = (mode is not None and any(x in mode for x in 'wax+')) or (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            if writing and isinstance(p, (str, bytes, os.PathLike)) and os.fsdecode(p) not in allowed:
                blocked.append([event, os.fsdecode(p)])
                raise PermissionError('sidecar forbids writes outside its own outputs')
        elif event in ('os.rename', 'os.remove', 'os.mkdir', 'os.rmdir', 'os.chmod', 'os.utime', 'os.link', 'os.symlink'):
            paths = args[:2] if event in ('os.rename', 'os.link', 'os.symlink') else args[:1]
            if any(isinstance(p, (str, bytes, os.PathLike)) and os.fsdecode(p) not in allowed for p in paths):
                blocked.append([event, str(paths)])
                raise PermissionError('sidecar forbids filesystem mutation')
        elif event in ('subprocess.Popen', 'os.system'):
            blocked.append([event])
            raise PermissionError('child cannot launch tools/simulation/export')
    sys.addaudithook(guard)
    result = {'receipt_name': NAMES[label], 'status': 'running', 'started_at': now(),
              'pid': os.getpid(), 'python': sys.executable, 'python_version': sys.version,
              'cap_s': 600, 'full_validate': {'status': 'not_executed'},
              'files_recheck': {'status': 'not_executed'}, 'errors': [],
              'prohibited_write_attempts': blocked}
    progress = {'phase': 'loading', 'read_attempts': 0, 'read_completed': 0,
                'png_reads_completed': 0, 'bytes_authenticated': 0, 'last_file': None,
                'phase_counts': {}, 'pid': os.getpid()}
    lock = threading.Lock()
    stop = threading.Event()
    stats = {}
    def emit():
        with lock:
            p = dict(progress)
            p.update(observed_at=now(), elapsed_s=time.monotonic()-start)
        save(progress_path, p)
    def heartbeat():
        while not stop.wait(5):
            emit()
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        modules = {name: importlib.import_module(name) for name in MODULES}
        validator = modules[MODULES[0]]
        result['source_sha256'] = {name: sha(mod.__file__) for name, mod in modules.items()}
        result['module_origins'] = {name: mod.__file__ for name, mod in modules.items()}
        if not all(Path(mod.__file__).is_relative_to(S / 'src') for mod in modules.values()):
            raise ValueError('import escaped fixed source')
        receipt_path = OLD / 'manifests' / NAMES[label]
        receipt = json.loads(receipt_path.read_bytes())
        manifest_path = Path(receipt['online_manifest_path'])
        hdf5_path = Path(receipt['path'])
        result['input_receipt'] = {'path': str(receipt_path), 'sha256': sha(receipt_path), 'payload': receipt}
        result['inputs_before'] = {str(p): snapshot(p) for p in (receipt_path, manifest_path, hdf5_path)}
        ArtifactRef = modules['datafarm.kernel.store'].ArtifactRef
        ArtifactStore = modules['datafarm.kernel.store'].ArtifactStore
        if not STORE.is_dir():
            raise ValueError('existing store missing; must not create it')
        store = object.__new__(ArtifactStore)
        store.root = STORE.resolve(strict=True)
        ref = ArtifactRef.from_dict(receipt['episode_ref'])
        document = store.document(ref)
        payload = document.payload
        result['episode'] = {'id': document.artifact_id, 'ref': receipt['episode_ref'],
                             'store': str(STORE), 'states': len(payload['state_trace']),
                             'actions': len(payload['actions']), 'replay': payload['replay'],
                             'judgement': payload['judgement'], 'source_sha256': payload['setup']['source_sha256']}
        original_read = validator._Files.read
        def observed_read(files, reference):
            path = Path(reference['path'])
            with lock:
                progress['read_attempts'] += 1
                progress['last_file'] = str(path)
            before = snapshot(path)
            data = original_read(files, reference)
            after = snapshot(path)
            if before != after:
                raise ValueError('source file stat changed while reading: ' + str(path))
            stats.setdefault(str(path), before)
            with lock:
                progress['read_completed'] += 1
                progress['png_reads_completed'] += int(path.suffix == '.png')
                progress['bytes_authenticated'] += len(data)
                phase = progress['phase']
                progress['phase_counts'][phase] = progress['phase_counts'].get(phase, 0) + 1
            return data
        validator._Files.read = observed_read
        with lock:
            progress['phase'] = 'full_validate'
        emit()
        save(output, result)
        print(now(), label, 'FULL_VALIDATE_START', flush=True)
        stage_start = time.monotonic()
        episode, manifest, files = validator._validate(payload, receipt['episode_ref'], store,
                                                     str(manifest_path), receipt['online_manifest_sha256'])
        result['full_validate'] = {'status': 'pass', 'elapsed_s': time.monotonic()-stage_start,
                                 'frames': len(manifest['frames']), 'callbacks': len(manifest['callbacks']),
                                 'invocations': len(manifest['callback_invocations']),
                                 'camera_ids': [c['camera_id'] for c in manifest['render_request']['cameras']]}
        result['historical_capture'] = {'source_sha256': manifest['source_sha256'],
                                      'created_at': manifest['created_at'], 'source_pin_rebound': False}
        comparison = {}
        for name, historical in manifest['source_sha256'].items():
            path = S / 'src' / Path(*name.split('.')).with_suffix('.py')
            current = sha(path) if path.is_file() else None
            comparison[name] = {'historical': historical, 'current': current,
                                'equal': historical == current if current else None}
        result['current_vs_historical_source_pins'] = comparison
        inventory = {str(p): digest for p, digest in files.inventory.items()}
        result['validated_inventory'] = {'count': len(inventory),
                                         'by_suffix': dict(Counter(Path(p).suffix for p in inventory)),
                                         'files': inventory}
        print(now(), label, 'FULL_VALIDATE_PASS', len(inventory), 'files', flush=True)
        save(output, result)
        with lock:
            progress['phase'] = 'files_recheck'
        emit()
        stage_start = time.monotonic()
        files.recheck()
        result['files_recheck'] = {'status': 'pass', 'elapsed_s': time.monotonic()-stage_start,
                                   'count': len(files.inventory), 'inventory_unchanged': inventory == {str(p): d for p, d in files.inventory.items()}}
        print(now(), label, 'FILES_RECHECK_PASS', flush=True)
        # Only read the historical small provenance inventory, never the HDF5 RGB arrays or full-file hash.
        import h5py
        with h5py.File(hdf5_path, 'r') as handle:
            old_inventory = json.loads(handle['provenance/verified_file_inventory_json'][()])
        result['historical_hdf5_inventory_comparison'] = {'status': 'pass' if old_inventory == inventory else 'fail',
            'historical_count': len(old_inventory), 'current_count': len(inventory),
            'missing_current_paths': sorted(set(old_inventory)-set(inventory)),
            'new_current_paths': sorted(set(inventory)-set(old_inventory)),
            'changed_hash_paths': sorted(p for p in set(inventory)&set(old_inventory) if old_inventory[p] != inventory[p]),
            'hdf5_open_mode': 'r', 'rgb_arrays_read': False, 'full_hdf5_rehashed': False}
        checks = {p: snapshot(p) == before for p, before in {**result['inputs_before'], **stats}.items()}
        result['input_size_mtime_unchanged'] = {'checked_files': len(checks), 'all_unchanged': all(checks.values()),
                                               'changed_files': [p for p, ok in checks.items() if not ok]}
        result['status'] = 'pass' if result['historical_hdf5_inventory_comparison']['status'] == 'pass' and all(checks.values()) else 'fail'
    except Exception as exc:
        phase = progress['phase']
        if phase in ('full_validate', 'files_recheck'):
            result[phase] = {'status': 'fail', 'elapsed_s': time.monotonic()-stage_start}
        result['status'] = 'fail'
        result['errors'].append({'type': type(exc).__name__, 'message': str(exc), 'traceback': traceback.format_exc()})
        print(traceback.format_exc(), flush=True)
    finally:
        stop.set()
        thread.join(timeout=6)
        with lock:
            progress['phase'] = 'finished'
        emit()
        result['elapsed_s'] = time.monotonic()-start
        result['finished_at'] = now()
        result['final_progress'] = json.loads(progress_path.read_text())
        result['simulation_modules_loaded'] = [name for name in sys.modules if name.split('.')[0] in ('mujoco', 'torch', 'isaaclab', 'isaacsim', 'warp')]
        save(output, result)
    return 0 if result['status'] == 'pass' else 2


def parent():
    if REPORT.exists():
        raise FileExistsError('No automatic repeats or replacement of 03 results')
    report = {'schema': 'phase3.native-historical-full-validator/1', 'status': 'running',
              'started_at': now(), 'data_kind': 'simulation_synthetic', 'read_only': True,
              'scope': 'full current native online capture validator and file recheck; supplements 02',
              'script': {'path': str(Path(__file__).resolve()), 'sha256': sha(__file__)},
              'prior_readback': {'path': str(R/'reports/native-historical-readback-02.json'),
                                'sha256': sha(R/'reports/native-historical-readback-02.json')},
              'isolation_claim': 'Separate read-only subprocess execution with write audit; not an agent/runtime independence certificate. A main-agent status summary is not an isolation certificate.',
              'episodes': [], 'not_executed': ['simulation', 'GPU', 'export', 'tests', 'full HDF5 RGB pixel comparison or full HDF5 rehash', 'judgement/admission upgrade'],
              'limits': ['02 retains the HDF5 full hashes, metadata and 12 pixel spotchecks; this run does not repeat them.',
                         'File/stat consistency does not establish physical success, pixel calibration or training eligibility.']}
    report['source_before'] = source_audit()
    save(REPORT, report)
    if report['source_before']['status'] != 'pass':
        raise ValueError('fixed source integrity failed; no validation launched')
    for label in NAMES:
        log_path = R / ('logs/' + PREFIX + '-' + label + '.log')
        result_path = R / ('logs/' + PREFIX + '-' + label + '.result.json')
        progress_path = R / ('logs/' + PREFIX + '-' + label + '.progress.json')
        for p in (log_path, result_path, progress_path):
            if p.exists():
                raise FileExistsError(p)
        start = time.monotonic()
        entry = {'label': label, 'receipt_name': NAMES[label], 'status': 'running',
                 'started_at': now(), 'cap_s': 600, 'log_path': str(log_path),
                 'result_path': str(result_path), 'progress_path': str(progress_path)}
        report['episodes'].append(entry)
        with log_path.open('x') as log:
            proc = subprocess.Popen([sys.executable, '-u', str(Path(__file__).resolve()), '--child', label],
                                    cwd=S, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            entry['pid'] = proc.pid
            save(REPORT, report)
            print(now(), label, 'CHILD_LAUNCHED', proc.pid, flush=True)
            try:
                proc.wait(timeout=600)
                entry['status'] = 'pass' if proc.returncode == 0 else 'fail'
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=15)
                entry['status'] = 'incomplete_timeout'
                entry['reason'] = '600s process-group cap exceeded; no automatic repeat'
            entry['exit_code'] = proc.returncode
        entry['elapsed_s'] = time.monotonic()-start
        entry['finished_at'] = now()
        if result_path.exists():
            entry['result'] = json.loads(result_path.read_text())
            entry['result_sha256'] = sha(result_path)
        if progress_path.exists():
            entry['last_progress'] = json.loads(progress_path.read_text())
        entry['log_sha256'] = sha(log_path)
        print(now(), label, entry['status'], 'elapsed', round(entry['elapsed_s'], 2), flush=True)
        save(REPORT, report)
    report['source_after'] = source_audit()
    report['prior_report_unchanged'] = sha(report['prior_readback']['path']) == report['prior_readback']['sha256']
    report['status'] = ('pass_with_limitations' if all(e['status'] == 'pass' for e in report['episodes'])
                        and report['source_after']['status'] == 'pass' and report['prior_report_unchanged'] else 'incomplete_or_fail')
    report['finished_at'] = now()
    report['summary'] = {'completed_full_validators': sum(e.get('result', {}).get('full_validate', {}).get('status') == 'pass' for e in report['episodes']),
                         'completed_inventory_rechecks': sum(e.get('result', {}).get('files_recheck', {}).get('status') == 'pass' for e in report['episodes']),
                         'episodes': len(report['episodes']), 'judgement_admission_upgraded': False}
    save(REPORT, report)
    print(json.dumps({'status': report['status'], 'summary': report['summary'], 'report_path': str(REPORT)}), flush=True)
    return 0 if report['status'] == 'pass_with_limitations' else 2


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--child', choices=list(NAMES))
    args = parser.parse_args()
    sys.exit(child(args.child) if args.child else parent())
