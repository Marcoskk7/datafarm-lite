"""Opt-in single-session Research Responses CaP inside the original RoundRunner.

Requires an existing prepared round and its frozen adapter. No new broker,
gateway, reviewer, sandbox policy or automatic source/budget amendment.
"""
import argparse
from pathlib import Path
import sys

from datafarm.adapters.agent_harness.cap_session import CapSessionBackend
from datafarm.adapters.llm import responses
from datafarm.cap.io import read_json
from datafarm.cap.library import SkillLibrary
from datafarm.entry.research_provider import ResearchCodexProvider
from datafarm.expert.layout import RoundPaths
from datafarm.expert.round import RoundRunner, load_round_adapter
from datafarm.expert.util import Clock


def build_backend(config, *, paths, adapter):
    allowed = {'provider','task','search','library','engine','python','self_check','decision_timeout_s'}
    if not isinstance(config,dict) or set(config)-allowed or not {'provider','task','search','library','engine'} <= set(config):
        raise ValueError('Explicit provider/task/search/library/engine required')
    provider_config = responses.validate_config(config['provider'])
    responses._tokens(provider_config.get('output_tokens'))
    if provider_config['call_log'] is not True:
        raise ValueError('Retained Responses call evidence required')
    if adapter.budgets.max_sessions != 1 or adapter.budgets.max_concurrent_rollouts != 1:
        raise ValueError('Opt-in CaP requires pinned max_sessions=1 and max_concurrent_rollouts=1')
    if adapter.budgets.max_usd is not None:
        raise ValueError('Responses USD cost unknown; cannot bypass pinned budget')
    if adapter.agent.get('model') != provider_config['model']:
        raise ValueError('Pinned agent model must equal Responses model')
    if (Path(provider_config['work_root']).resolve().is_relative_to(paths.root)
            or Path(config['library']).resolve().is_relative_to(paths.root)):
        raise ValueError('Private provider/initial library must remain outside the author round')
    secret = provider_config['api_key_env']
    if secret in adapter.agent.get('auth',{}).get('env_passthrough',[]) or secret in adapter.agent.get('env',{}):
        raise ValueError('Responses credential must stay on host')
    if config.get('decision_timeout_s',360) <= provider_config['timeout_s']:
        raise ValueError('Decision wait must exceed the existing Responses call timeout')
    if config.get('self_check') is not None:
        from datafarm.cap.self_check import validate
        validate(config['self_check'])
    engine = dict(config['engine'])
    from datafarm.cap.xh import XHEngine
    XHEngine(**engine)  # Existing broker/trace/config validation; never launches a rollout.
    if engine.get('round_dir') != str(paths.root) or engine.get('observation_mode') != 'privileged_state':
        raise ValueError('Engine must identify the same prepared round/state mode')
    if engine.get('expert_class') != adapter.expert_policy.get('default_class'):
        raise ValueError('Expert class differs from pinned adapter')
    from datafarm.cap.search import SearchConfig
    search = SearchConfig(**config['search']).validate()
    for seeds in (search.debug_seeds,search.validation_seeds,search.verification_seeds):
        if any(seed not in adapter.dev_seeds for seed in seeds):
            raise ValueError('All CaP partitions must be broker development seeds')
    def call(request, **kwargs):
        value,folder = responses.structured_call(request,with_folder=True,**kwargs)
        backend.receipts.append(folder/'receipt.json')
        return value
    provider = ResearchCodexProvider(provider_config,call)
    backend = CapSessionBackend(provider=provider,task=config['task'],search=config['search'],engine=engine,
        library=SkillLibrary(config['library']),python=config.get('python',sys.executable),
        self_check=config.get('self_check'),decision_timeout_s=config.get('decision_timeout_s',360),
        run_as=adapter.isolation('agent').get('run_as'))
    return backend


def build_runner(config, *, round_dir, adapter_path=None, approve_agent_spend=False):
    paths = RoundPaths(Path(round_dir))
    adapter = load_round_adapter(paths,adapter_path)
    backend = build_backend(config,paths=paths,adapter=adapter)
    return RoundRunner(paths,adapter,clock=Clock(),agent_backend=backend,
                       rollout_backend_kind='local',approve_agent_spend=approve_agent_spend)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--round-dir',required=True)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--adapter')
    parser.add_argument('--approve-agent-spend',action='store_true')
    args = parser.parse_args(argv)
    result = build_runner(read_json(args.config),round_dir=args.round_dir,adapter_path=args.adapter,
                          approve_agent_spend=args.approve_agent_spend).run()
    print(__import__('json').dumps(result,ensure_ascii=False,indent=2))
    code = int(result.get('exit_code',0))
    return code if code else (0 if result.get('status') == 'completed' else 2)


if __name__ == '__main__':
    raise SystemExit(main())
