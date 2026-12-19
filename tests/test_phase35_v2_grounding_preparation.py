# Real MuJoCo software fixtures; not AIRBOT or task-success evidence.
import pytest
from datafarm.grounding.native_preparation import prepare_native
from test_phase35_grounding_preflight import TOL, factory
PROBES = [dict(phase='micro_motion', api='move_tcp_delta', request=[0, 0, .006])]

def run(tmp_path, *, gain=300, cache=None, required=('micro_motion',)):
    return prepare_native(lambda: factory(tmp_path, gain=gain), {'slide': 0.},
                          static_check={'ok': True}, tolerances=TOL, settle_s=.2,
                          hold_steps=10, support_pairs=[('box', None)], probes=PROBES,
                          required_phases=required, cache=cache)

def test_formal_sceneactions_probe_and_public_source_facts(tmp_path):
    result = run(tmp_path)
    assert result['ready_for_expert'] and result['status'] == 'VERIFIED', result
    assert any(r['api'] == 'move_tcp' and r['result']['reason_code'] == 'TARGET_REACHED'
               for r in result['primitive_calls'])
    assert result['samples'] and result['samples'][-1]['qpos']
    assert result['public']['clock']['physics_dt_s'] == .002
    assert result['public']['clock']['control_dt_s'] == .02
    assert result['public']['fields']['contact_force'] == 'unavailable_in_formal_snapshot'
    assert result['task_success'] == 'not_evaluated' and result['visual_status'] == 'unknown'

def test_static_pass_drive_failure_blocks_before_expert(tmp_path):
    result = run(tmp_path, gain=0)
    assert result['preflight']['layers']['scene']['static']['ok']
    assert not result['ready_for_expert'] and result['failure_owner'] == 'grounding'
    assert result['status'] == 'FAILED' and not result['probes']

def test_driver_changed_cached_pass_cannot_admit(tmp_path):
    cache = {}
    first = run(tmp_path, cache=cache)
    failed = run(tmp_path, gain=0, cache=cache)
    assert first['ready_for_expert']
    assert not failed['preflight']['cache']['hit'] and not failed['ready_for_expert']
    assert first['dependency_identity']['components']['controller'] != failed['dependency_identity']['components']['controller']

def test_task_phases_missing_are_blocked_not_certified(tmp_path):
    result = run(tmp_path, required=('micro_motion', 'grasp', 'lift', 'hold', 'release'))
    assert result['status'] == 'BLOCKED' and not result['ready_for_expert']
    assert result['manipulation']['status'] == 'unknown'

def test_cache_hit_still_runs_fresh_formal_probe(tmp_path):
    cache = {}
    first = run(tmp_path, cache=cache)
    second = run(tmp_path, cache=cache)
    assert first['ready_for_expert'] and second['preflight']['cache']['hit']
    assert second['preflight']['reset']['time_s'] == 0
    assert second['primitive_calls'] and second['samples']

@pytest.mark.parametrize('value', [0, -0.01, float('nan'), True])
def test_invalid_or_empty_zero_target_rejected_before_host_creation(value):
    def forbidden():
        raise AssertionError('must validate before creating simulator')
    with pytest.raises(ValueError, match='nonzero'):
        prepare_native(forbidden, {}, static_check={}, tolerances=TOL, settle_s=.2, hold_steps=1,
                       probes=[dict(phase='close', api='move_gripper', request={'width_m': value})])


def test_public_joint_limit_sources_remain_model_not_request_speed(tmp_path):
    result = run(tmp_path)
    joint = result['public']['joint_limits'][0]
    assert joint['name'] == 'slide' and joint['model_velocity_limit'] == 1
    assert joint['effective_position_limits'] == [-.1, .1]
    assert len(joint['source_sha256']) == 64


def test_compiled_appearance_only_changes_visual_not_physics_identity(tmp_path):
    from datafarm.grounding.mujoco_preflight import fingerprint
    host = factory(tmp_path)
    host.reset({'slide': 0.}, 0)
    first = fingerprint(host, {'slide': 0.}, {})
    host.model.geom_rgba[0] = [.1, .2, .3, 1]
    changed = fingerprint(host, {'slide': 0.}, {})
    assert changed['key'] == first['key']
    assert changed['visual'] != first['visual']


def test_clock_changed_invalidates_preparation_dependency(tmp_path):
    from datafarm.grounding.mujoco_preflight import fingerprint
    host = factory(tmp_path)
    host.reset({'slide': 0.}, 0)
    first = fingerprint(host, {'slide': 0.}, {})
    host.runtime_physics = dict(physics_dt_s=.001, control_dt_s=.02, substeps=20)
    assert fingerprint(host, {'slide': 0.}, {})['components']['clock'] != first['components']['clock']
