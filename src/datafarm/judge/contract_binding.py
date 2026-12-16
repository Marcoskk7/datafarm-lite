"""Portable source-bound task authority and immutable full-Episode Judge receipts."""
from copy import deepcopy
import json
import math
from pathlib import Path
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.schema import canonical_json_bytes, validate_ref
from datafarm.task.request_profile import validate_task_payload
from datafarm.judge.compiler import verify_bundle, evaluate_bundle
from datafarm.judge.episode_input import project_episode, evidence_path

PROFILE = "datafarm.judge-episode-contract/1"


def source_binding(store, task_ref, scene_ref):
    validate_ref(task_ref, "task_ref")
    validate_ref(scene_ref, "scene_ref")
    if task_ref['kind'] != 'task-ir' or scene_ref['kind'] != 'ir.scene-graph':
        raise ValueError('typed task and scene references required')
    task = store.document(ArtifactRef.from_dict(task_ref))
    payload = validate_task_payload(task.payload)
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    from datafarm.ir.scene_graph import validate
    validate(graph)
    if scene_ref not in [v.to_dict() for v in task.evidence] or payload['scene_id'] != graph['scene_id'] or task.artifact_id != payload['task_revision']:
        raise ValueError('task revision/scene binding differs')
    if len(task.predecessors) != 1 or task.predecessors[0].kind != 'task-request':
        raise ValueError('one normalized request predecessor required')
    request_ref = task.predecessors[0].to_dict()
    from datafarm.task.request_profile import validate_request
    request = validate_request(store.load(task.predecessors[0]))
    if payload['request_id'] != request['request_id']:
        raise ValueError('request identity differs')
    store.load_bytes(ArtifactRef.from_dict(request['original_request_ref']))
    nodes = [n['node_id'] for n in graph['nodes']]
    return {'node_ids':nodes, 'task_id': payload['task_id'], 'task_revision': payload['task_revision'], 'task_ref':deepcopy(task_ref),
            'scene_ref':deepcopy(scene_ref), 'request_ref':request_ref,
            'original_request_ref':deepcopy(request['original_request_ref'])}


def observation_spec(payload, public_task, binding):
    from datafarm.cap.public_task import validate_public_task
    public = validate_public_task(public_task)
    if public['task_id'] != binding['task_id'] or public['task_revision'] != binding['task_revision']:
        raise ValueError('public task binding differs')
    from datafarm.judge.episode_input import validated_geometry_catalog
    episode = project_episode(payload, detach=False)
    catalog = validated_geometry_catalog(episode)
    if any(episode[k] != binding[k] for k in ('task_id', 'task_revision', 'scene_ref', 'node_ids')):
        raise ValueError('measurement exemplar binding differs')
    fields = []
    def walk(value, parts):
        if isinstance(value, dict) and set(value) == {"$geometry_ref"}:
            value = catalog[value["$geometry_ref"]]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, parts+[k])
        elif isinstance(value, list):
            if value and all(isinstance(v, dict) for v in value):
                # Only expose fields present/non-null for all samples.
                common = set(value[0])
                for item in value:
                    common &= set(item)
                for k in sorted(common):
                    walk([v[k] for v in value], parts+[k])
            elif value and all(isinstance(v, (int, float, str, bool)) for v in value):
                fields.append(evidence_path(parts))
            elif value and all(isinstance(v, list) for v in value):
                fields.append(evidence_path(parts))
                flattened = [item for sample in value for item in sample]
                if all(value) and flattened and all(isinstance(v, dict) for v in flattened):
                    # Geometry channels contain an ordered shape list per solver
                    # sample. Expose common shape fields without inventing indices.
                    walk(flattened, parts)
        elif value is not None:
            fields.append(evidence_path(parts))
    # Measurement channels only; no termination labels/targets as score authority.
    for key in ('state_trace', 'contacts', 'episode_measurements'):
        if key in episode:
            walk(episode[key], [key])
    from datafarm.judge.episode_input import path_exists
    fields = sorted({f for f in fields if path_exists(episode, f, geometry_catalog=catalog)})
    spec = {'profile':'judge-episode/1', 'source_binding':deepcopy(binding), 'public_task':public,
            'available_fields':fields, 'capabilities':[o['id'] for o in public['observations'] if o['availability']=='available']}
    from .episode_input import validate_observation_spec
    return validate_observation_spec(spec)


def bind_contract(store, task_ref, scene_ref, bundle, anchor, *, allow_fixture=False):
    bundle = Path(bundle)
    binding = source_binding(store, task_ref, scene_ref)
    contract = verify_bundle(bundle, anchor, allow_fixture=allow_fixture)
    if contract.get('schema_version') != 'task-contract/1' or contract.get('source_binding') != binding:
        raise ValueError('freeze belongs to a different task/source revision')
    # Freeze is deployment-local; store its immutable bytes, not manifest locators.
    freeze_ref = store.put_bytes('judge-freeze-anchor', (bundle / 'freeze.json').read_bytes(), media_type='application/vnd.datafarm.freeze+json')
    source_ref = store.put_bytes('judge-source', (bundle / 'judge.py').read_bytes(), media_type='text/x-python')
    frozen_contract_ref = store.put_bytes('judge-frozen-contract', (bundle / 'task-contract.json').read_bytes(), media_type='application/vnd.datafarm.judge-contract+json')
    authority = {'schema':PROFILE, **binding, 'freeze_sha256':anchor, 'freeze_id':contract['freeze_id'],
                 'freeze_ref':freeze_ref.to_dict(), 'frozen_contract_ref':frozen_contract_ref.to_dict(), 'judge_source_ref':source_ref.to_dict(),
                 'conditions':deepcopy(contract['conditions']), 'thresholds':deepcopy(contract['thresholds']),
                 'required_capabilities':deepcopy(contract['required_capabilities'])}
    canonical_json_bytes(authority)
    return store.put_json('judge-episode-contract', authority)


def verify_contract(store, reference, *, task_ref=None, scene_ref=None, bundle=None, anchor=None, allow_fixture=False):
    validate_ref(reference, 'judge_contract_ref')
    if reference['kind'] != 'judge-episode-contract':
        raise ValueError('Judge Episode contract ref required')
    value = store.load(ArtifactRef.from_dict(reference))
    if value.get('schema') != PROFILE or source_binding(store, value['task_ref'], value['scene_ref']) != {k:value[k] for k in ('node_ids','task_id','task_revision','task_ref','scene_ref','request_ref','original_request_ref')}:
        raise ValueError('invalid portable Judge contract binding')
    if task_ref is not None and task_ref != value['task_ref'] or scene_ref is not None and scene_ref != value['scene_ref']:
        raise ValueError('contract task/scene differs')
    if value['freeze_ref']['sha256'] != value['freeze_sha256']:
        raise ValueError('freeze anchor differs')
    frozen_bytes = store.load_bytes(ArtifactRef.from_dict(value['freeze_ref']))
    frozen = json.loads(frozen_bytes)
    source_bytes = store.load_bytes(ArtifactRef.from_dict(value['judge_source_ref']))
    if frozen.get('schema_version') != 'judge-freeze/1' or frozen.get('freeze_id') != value['freeze_id'] or (frozen.get('ready_for_cap') is not True and not allow_fixture):
        raise ValueError('invalid frozen production authority')
    # Verify content retained inside the opaque freeze without using local locators.
    entries = frozen['manifest']['entries']
    contract_digest = frozen['task_contract_ref']['sha256']
    if value['frozen_contract_ref']['sha256'] != contract_digest:
        raise ValueError('frozen contract reference differs')
    original = json.loads(store.load_bytes(ArtifactRef.from_dict(value['frozen_contract_ref'])))
    binding = {k:value[k] for k in ('node_ids','task_id','task_revision','task_ref','scene_ref','request_ref','original_request_ref')}
    if original.get('schema_version') != 'task-contract/1' or original.get('source_binding') != binding or original.get('judge_ref',{}).get('sha256') != value['judge_source_ref']['sha256']:
        raise ValueError('frozen source contract differs')
    if any(original.get(k) != value[k] for k in ('freeze_id','conditions','thresholds','required_capabilities')):
        raise ValueError('portable authority differs from frozen contract')
    if not any(v.get('sha256') == contract_digest for v in entries.values()):
        raise ValueError('frozen TaskContract digest missing from manifest')
    from datafarm.kernel.io import sha256_bytes
    if not any(v.get('sha256') == value['judge_source_ref']['sha256'] for v in entries.values()):
        raise ValueError('Judge source digest missing from freeze manifest')
    if sha256_bytes(source_bytes) != value['judge_source_ref']['sha256']:
        raise ValueError('Judge source bytes differ')
    if bundle is not None:
        if anchor != value['freeze_sha256']:
            raise ValueError('deployment freeze anchor differs')
        current = verify_bundle(bundle, anchor, allow_fixture=allow_fixture)
        if current['freeze_id'] != value['freeze_id'] or current['judge_ref']['sha256'] != value['judge_source_ref']['sha256'] or current['conditions'] != value['conditions'] or current['thresholds'] != value['thresholds']:
            raise ValueError('deployment freeze content differs')
    return value


def _verify_runtime_clock(graph, runtime, setup):
    """Native physics substeps differ from the Episode's measured control clock.

    The caller first checks the complete runtime against the source scene (including
    solver settings). Isaac keeps its original one-record-per-physics-step contract.
    """
    from datafarm.ir.scene_graph import BACKEND, NATIVE_MUJOCO_BACKEND

    if graph["backend"] == BACKEND:
        if runtime.get("physics_dt_s") != setup["control_dt_s"]:
            raise ValueError('Episode clock/runtime differs from source scene')
        return
    if (graph["backend"] != NATIVE_MUJOCO_BACKEND
            or runtime.get("backend") != NATIVE_MUJOCO_BACKEND["physics"]
            or runtime.get("version") != NATIVE_MUJOCO_BACKEND["version"]):
        raise ValueError('Episode native runtime backend differs from source scene')
    physics_dt, control_dt = runtime.get("physics_dt_s"), runtime.get("control_dt_s")
    substeps = runtime.get("substeps")
    if (any(type(dt) not in (int, float) or not math.isfinite(dt) or dt <= 0
            for dt in (physics_dt, control_dt))
            or type(substeps) is not int or substeps <= 0):
        raise ValueError('Episode native clock/substeps differ from source scene')
    try:
        measured_period = physics_dt * substeps
    except OverflowError:
        raise ValueError('Episode native clock/substeps differ from source scene') from None
    if (not math.isclose(measured_period, control_dt, rel_tol=1e-12, abs_tol=0.0)
            or control_dt != setup["control_dt_s"]):
        raise ValueError('Episode native clock/substeps differ from source scene')
    profile = runtime.get("control_profile")
    if (not isinstance(runtime.get("solver"), dict) or not isinstance(profile, dict)
            or type(profile.get("dt_s")) not in (int, float) or profile["dt_s"] != control_dt
            or setup.get("control_profile") != profile):
        raise ValueError('Episode native solver/control profile differs from source scene')
    if setup["runtime_ref"] != graph["runtime_profile"]:
        raise ValueError('Episode native runtime reference differs from source scene')


def evaluate_episode(store, episode_ref, contract_ref, bundle, anchor, *, allow_fixture=False,
                     classification=False, require_images=False, image_review_ref=None, diagnose_execution=False,
                     geometry_requests=None, geometry_limits=None, resource_diagnostics_sink=None,
                     diagnose_resources=False):
    if type(diagnose_resources) is not bool:
        raise ValueError('explicit boolean resource diagnostic mode required')
    if type(diagnose_execution) is not bool:
        raise ValueError('explicit diagnostic mode required')
    diagnostic_options = {'diagnose_execution': True} if diagnose_execution else {}
    if diagnose_resources:
        diagnostic_options['diagnose_resources'] = True
    if resource_diagnostics_sink is not None:
        diagnostic_options['resource_diagnostics_sink'] = resource_diagnostics_sink
    if geometry_requests is not None:
        diagnostic_options.update(geometry_store=store, geometry_requests=geometry_requests, geometry_limits=geometry_limits)
    if type(classification) is not bool or type(require_images) is not bool:
        raise ValueError('explicit classification mode required')
    if not classification and (require_images or image_review_ref is not None):
        raise ValueError('image classification requires explicit sidecar mode')
    validate_ref(episode_ref, 'episode_ref')
    reference = ArtifactRef.from_dict(episode_ref)
    if reference.kind != 'episode-ir':
        raise ValueError('Episode IR reference required')
    document = store.document(reference)
    payload = document.payload
    setup = payload['setup']
    authority = verify_contract(store, contract_ref, task_ref=setup['task_ref'], scene_ref=setup['scene_ref'], bundle=bundle, anchor=anchor, allow_fixture=allow_fixture)
    evidence = [r.to_dict() for r in document.evidence]
    if setup.get('task_contract_ref') != contract_ref or contract_ref not in evidence or any(setup[k] not in evidence for k in ('task_ref','scene_ref','request_ref','original_request_ref','expert_ref','runtime_ref')):
        raise ValueError('Episode has no exact contract/expert evidence binding')
    binding = {k:authority[k] for k in ('node_ids','task_id','task_revision','task_ref','scene_ref','request_ref','original_request_ref')}
    if any(setup[k] != v for k,v in binding.items()):
        raise ValueError('Episode binding differs from contract')
    graph = store.load(ArtifactRef.from_dict(setup['scene_ref']))
    runtime = store.load(ArtifactRef.from_dict(setup['runtime_ref']))
    if runtime != store.load(ArtifactRef.from_dict(graph['runtime_profile'])):
        raise ValueError('Episode clock/runtime differs from source scene')
    _verify_runtime_clock(graph, runtime, setup)
    store.load_bytes(ArtifactRef.from_dict(setup['expert_ref']))
    if classification:
        try:
            projected = project_episode(payload, detach=False)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            from .protocol import error_result
            result = error_result('INVALID_EPISODE_PROJECTION:' + str(exc)[:300])
        else:
            result = evaluate_bundle(bundle, projected, anchor, allow_fixture=allow_fixture, **diagnostic_options)
    else:
        result = evaluate_bundle(bundle, project_episode(payload, detach=False), anchor, allow_fixture=allow_fixture, **diagnostic_options)
    receipt = {'schema':'datafarm.judge-episode-receipt/1', 'episode_ref':reference.to_dict(),
               'contract_ref':deepcopy(contract_ref), 'freeze_sha256':anchor, 'expert_ref':deepcopy(setup['expert_ref']),
               'execution_status':payload['termination']['status'], 'qualification':'software_fixture' if allow_fixture else 'production_evaluation', 'result':result}
    if diagnose_execution:
        receipt['diagnose_execution'] = True
    if diagnose_resources:
        receipt['diagnose_resources'] = True
    if classification:
        from .execution_classification import classify_episode
        from datafarm.kernel.io import sha256_file, sha256_json
        root = Path(__file__).resolve().parent
        _verify_classification_dependencies(bundle)
        raw_ref = store.put_json('judge-raw-result', result)
        sources = {**{k: deepcopy(setup[k]) for k in
                     ('task_ref', 'scene_ref', 'runtime_ref', 'expert_ref')},
                   'episode_ref': reference.to_dict(), 'contract_ref': deepcopy(contract_ref),
                   'raw_result_ref': raw_ref.to_dict(), 'freeze_sha256': anchor,
                   'classifier_sha256': sha256_file(root / 'execution_classification.py'),
                   'control_profile_sha256': sha256_json(runtime.get('control_profile'))}
        capture_verified = _classification_capture_verified(payload, bundle)
        image_review = None
        if image_review_ref is not None:
            validate_ref(image_review_ref, 'image_review_ref')
            image_review = {'reference': image_review_ref,
                            'review': store.load(ArtifactRef.from_dict(image_review_ref))}
        sidecar = classify_episode(payload, runtime,
            verify_bundle(bundle, anchor, allow_fixture=allow_fixture), result, sources,
            capture_verified=capture_verified, require_images=require_images, image_review=image_review)
        receipt['classification_ref'] = store.put_json('judge-execution-classification', sidecar).to_dict()
    return receipt, store.put_json('judge-episode-receipt', receipt)


def _classification_capture_verified(payload, bundle):
    """Capture hashes must match the actual implementation pinned by this freeze.

    This is provenance verification inside the trusted host, not a signature or
    isolation proof. Never let a producer select the store/freeze trust root.
    """
    from datafarm.kernel.io import sha256_file
    package = Path(__file__).resolve().parent.parent
    sources = {
        'datafarm.entry.native_scene_rollout': 'entry/native_scene_rollout.py',
        'datafarm.adapters.sim.mujoco_runtime': 'adapters/sim/mujoco_runtime.py',
        'datafarm.simulation.tcp_control': 'simulation/tcp_control.py',
        'datafarm.entry.scene_job': 'entry/scene_job.py',
        'datafarm.adapters.agent_harness.scene_execution': 'adapters/agent_harness/scene_execution.py',
        'datafarm.adapters.agent_harness.scene_worker': 'adapters/agent_harness/scene_worker.py',
        'datafarm.expert.episode': 'expert/episode.py',
    }
    entries = json.loads((Path(bundle) / 'freeze.json').read_bytes())['manifest']['entries']
    pins = payload['setup'].get('source_sha256', {})
    return all(pins.get(module) == sha256_file(package / relative)
               and entries.get(str((package / relative).resolve()), {}).get('sha256') == pins.get(module)
               for module, relative in sources.items())


def _verify_classification_dependencies(bundle):
    """Old freezes cannot silently enable new classification semantics."""
    from datafarm.kernel.io import sha256_file
    package = Path(__file__).resolve().parent.parent
    entries = json.loads((Path(bundle) / 'freeze.json').read_bytes())['manifest']['entries']
    for relative in ('judge/execution_classification.py', 'judge/contract_binding.py',
                     'ir/execution_outcome.py', 'entry/native_scene_rollout.py',
                     'adapters/sim/mujoco_runtime.py', 'simulation/tcp_control.py', 'render/terminal_capture.py'):
        path = (package / relative).resolve()
        if entries.get(str(path), {}).get('sha256') != sha256_file(path):
            raise ValueError('classification requires a new source-pinned freeze: ' + relative)
