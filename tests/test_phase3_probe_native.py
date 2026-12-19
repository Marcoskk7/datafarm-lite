"""Scripted Actor, real sandboxed program and MuJoCo CPU motion. No formal Judge."""
import subprocess
from copy import deepcopy

import pytest

from datafarm.adapters.agent_harness.scene_execution import run_expert
from datafarm.adapters.sandbox import probe_available
from datafarm.cap.io import read_json
from datafarm.cap.library import SkillLibrary
from datafarm.cap.search import SearchConfig, SearchRunner
from test_native_runtime_physics import make_host, CLOCK, SOLVER


@pytest.mark.parametrize('transport', ['native_fixture', 'bwrap'])
def test_probe_native(tmp_path, transport):
    if transport == 'bwrap':
        if not probe_available('bwrap')[0]:
            pytest.skip('bwrap unavailable')
        preflight = subprocess.run(['bwrap', '--unshare-net', '--ro-bind', '/usr', '/usr',
                                    '--ro-bind', '/lib', '/lib', '--ro-bind', '/lib64', '/lib64',
                                    '/usr/bin/true'], capture_output=True, text=True, timeout=5)
        if preflight.returncode and 'NETLINK_ROUTE' in preflight.stderr:
            pytest.skip('host denies bwrap loopback setup: NETLINK_ROUTE')
        preflight.check_returncode()
    source = """def run(api):
    pose = api.observe()['tcp']
    pose['position_m'][0] += 0.006
    api.move_tcp({'target_pose': pose, 'mode': 'position', 'linear_speed_m_s': 0.02,
                  'angular_speed_rad_s': 0.2, 'max_control_steps': 200})
"""
    class NativeEngine:
        def evaluate(self, code, seeds, phase):
            assert list(seeds) == [3] and phase == 'debug'
            host = make_host(tmp_path, CLOCK, SOLVER)
            before = host.observe()
            path = tmp_path / 'probe.py'
            path.write_text(code)
            if transport == 'bwrap':
                run_expert(path, host, timeout_s=10, max_calls=2, expected_source=code.encode())
            else:
                # Trusted fixed motion fixture only. Never evaluate generated Python in this process.
                assert code == source
                pose = deepcopy(before['tcp'])
                pose['position_m'][0] += .006
                result = host.move_tcp(dict(target_pose=pose, mode='position', linear_speed_m_s=.02,
                                            angular_speed_rad_s=.2, max_control_steps=200))
                assert result['reason_code'] == 'TARGET_REACHED'
            after = host.observe()
            assert host.data.time == pytest.approx(host.control_step * .02)
            return dict(episodes=[dict(seed=3, phase=phase, episode_id='dev3',
                execution=dict(expert_error=False), trace=[dict(event_id=0, api='move_tcp',
                before=before, after=after, start_step=0, end_step=host.control_step)])])

    class Scripted:
        def decide(self, request):
            if not request['development_probes']:
                return dict(action='probe', code=source, hypothesis='slide moves in +X',
                            expected_failure='no displacement', event_ids=[])
            assert request['development_probes'][0]['recent_events'][0]['end_step'] > 1
            return dict(action='propose', code=source, hypothesis='use observed slide response',
                        check="def check(episode):\n    return episode['trace'][0]['after']['q'][0] > 0\n")

    runner = SearchRunner(Scripted(), NativeEngine(), SkillLibrary(tmp_path/'skills'),
                          SearchConfig(debug_seeds=(3,), max_probes=1))
    runner.program({'api':{'move_tcp':'move_tcp(request)'}}, [], [], tmp_path)
    episode = read_json(tmp_path/'probes/001/episode.json')
    row, = episode['trace']
    delta = row['after']['tcp']['position_m'][0] - row['before']['tcp']['position_m'][0]
    print(f'MuJoCo probe displacement={delta:.9f} m, steps={row["end_step"]}')
    assert delta == pytest.approx(.006, abs=.002)
