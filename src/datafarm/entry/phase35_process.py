"""Build separate DEV_ONLY process inputs from a pinned native development adapter."""
import argparse
from pathlib import Path
import sys

from datafarm.adapters.sandbox.scene_runtime import runtime_dependencies
from datafarm.expert.adapter import TaskAdapter
from datafarm.entry.reproduction import write_new
from datafarm.kernel.io import read_json, sha256_file


def prepare(adapter, output):
    adapter, output = Path(adapter).resolve(strict=True), Path(output).absolute()
    if output.parent != adapter.parent or output == adapter:
        raise ValueError('Use a new sibling adapter to preserve relative paths')
    raw = read_json(adapter)
    rollout = raw['rollout']
    if rollout.get('dev_only') is not True or 'judge_bundle' in raw['verifier']:
        raise ValueError('Only a DEV_ONLY adapter without formal claims can be converted')
    for role in ('agent','rollout'):
        isolation = raw['isolation'][role]
        if isolation.get('mode') not in ('process','proot') or isolation.get('acknowledge_weak_isolation') is not True:
            raise ValueError('Cannot downgrade a strong or unacknowledged boundary')
    TaskAdapter(raw,adapter)
    argv = rollout['sim']['argv']
    config = Path(argv[argv.index('--config')+1])
    trusted = rollout['trusted_scene']
    if not config.is_absolute() or sha256_file(config) != trusted['configuration_sha256']:
        raise ValueError('Pinned absolute development configuration required')
    doc = read_json(config)
    if (doc.get('dev_only') is not True or doc.get('judge_freeze') is not None
            or doc.get('task_contract_ref') is not None or sha256_file(config) != trusted['configuration_sha256']):
        raise ValueError('Unchanged DEV_ONLY deployment required')
    if raw['agent'].get('auth') or set(raw['agent'].get('env', {})) - {'LD_LIBRARY_PATH'}:
        raise ValueError('Keep credentials and custom environment outside the process adapter')
    raw['agent']['env'] = {}
    runtime = {'mode':'process','acknowledge_weak_isolation':True}
    raw['isolation'].update(agent=runtime, rollout=runtime)
    doc.update(expert_runtime=runtime, expert_runtime_dependencies=runtime_dependencies(runtime))
    target = config.with_name(config.name + '.' + output.name + '.process.json')
    if target in (adapter,output) or target.is_symlink() or output.is_symlink():
        raise ValueError('Output paths must be distinct')
    argv[0] = sys.executable
    factory = Path(__file__).with_name('native_scene_rollout.py').resolve()
    if Path(argv[argv.index('--factory')+1]).resolve().name != factory.name:
        raise ValueError('Only a native scene factory can be rebound')
    write_new(target,doc)
    for flag, value in [('--config',str(target)),('--factory',str(factory)),
                        ('--config-sha256',sha256_file(target)),('--factory-sha256',sha256_file(factory))]:
        argv[argv.index(flag)+1] = value
    if '--expert-isolation' not in argv:
        argv.extend(['--expert-isolation','process'])
    trusted.update(configuration_sha256=sha256_file(target), factory_sha256=sha256_file(factory))
    files = raw.setdefault('manifest',{}).setdefault('files',[])
    for path in (target,factory):
        if str(path) not in files:
            files.append(str(path))
    TaskAdapter(raw,output)
    write_new(output,raw)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--acknowledge-weak-isolation',action='store_true',required=True)
    args = parser.parse_args()
    print(prepare(args.adapter,args.output))


if __name__ == '__main__':
    main()
