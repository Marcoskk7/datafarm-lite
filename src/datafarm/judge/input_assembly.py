"""Explicit current public input composition, not a task/geometry framework.

Consumes a checked SceneGraph, current State API schema, representative readback
and source records. All derived data is a compiler sidecar; original IR survives.
No success trajectory, model call, calibration or host attestation is required.
"""
from copy import deepcopy
from pathlib import Path
import math
import xml.etree.ElementTree as ET

from datafarm.kernel.artifacts import ArtifactRef
from datafarm.ir import asset_record, scene_graph
from datafarm.ir.episode_state import validate_state
from .episode_input import evidence_path
from .protocol import build_input, check, finite_tree, private_fields, sha, file_sha, strict_json_loads


def evidence_index(paths):
    """Index only caller-selected public originals, not arbitrary discovery."""
    rows = []
    for name, path in paths.items():
        path = Path(path).resolve(strict=True)
        check(path.is_file(), 'Public evidence must be a regular file')
        rows.append(dict(id=name, path=str(path), sha256=file_sha(path), bytes=path.stat().st_size))
    return rows


def verify_evidence_index(rows):
    for row in rows:
        path = Path(row['path'])
        check(path.is_file() and file_sha(path) == row['sha256'], 'Public evidence dependency changed')
    return True


def reviewer_inline_evidence(index, selected_ids, *, max_total_bytes):
    """Host-only complete UTF-8 originals from an explicit public allowlist.

    Caller owns public authorization and payload selection; this is NOT a model
    file tool or evidence of Reviewer access/independence. No discovery, summary,
    clipping, implicit truth rebinding or Judge-budget changes. Output records
    retain original byte seals and complete source text in caller-selected order.
    """
    import hashlib
    check(type(max_total_bytes) is int and max_total_bytes > 0, 'Explicit positive inline byte limit required')
    check(isinstance(index,list) and bool(index), 'Explicit public evidence index required')
    for row in index:
        check(isinstance(row,dict) and set(row) == {'id','path','sha256','bytes'} and
              isinstance(row['id'],str) and bool(row['id']) and
              isinstance(row['path'],str) and bool(row['path']) and
              isinstance(row['sha256'],str) and len(row['sha256']) == 64 and
              all(c in '0123456789abcdef' for c in row['sha256']) and
              type(row['bytes']) is int and row['bytes'] >= 0, 'Invalid public evidence index row')
    ids = [row['id'] for row in index]
    check(len(set(ids)) == len(ids), 'Duplicate public evidence index ID')
    check(isinstance(selected_ids,list) and bool(selected_ids) and
          all(isinstance(name,str) and bool(name) for name in selected_ids), 'Explicit inline selection required')
    check(len(set(selected_ids)) == len(selected_ids) and set(selected_ids) <= set(ids),
          'Unknown or duplicate inline selection ID')
    selected = {row['id']:row for row in index}
    check(sum(selected[name]['bytes'] for name in selected_ids) <= max_total_bytes,
          'Complete originals exceed inline byte limit; no truncated substitution')
    verify_evidence_index(index)
    output, total = [], 0
    for name in selected_ids:
        row = selected[name]
        with Path(row['path']).open('rb') as handle:
            raw = handle.read(max_total_bytes-total+1)
        check(total+len(raw) <= max_total_bytes, 'Complete originals exceed inline byte limit')
        check(len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256'],
              'Public evidence original changed while inlining')
        try:
            content = raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('Complete Reviewer original must be UTF-8 text') from exc
        output.append({**row,'content':content,'complete':True})
        total += len(raw)
    verify_evidence_index(index)
    return output


def _paths(value, parts):
    """Index present containers and leaves, not availability or force evidence.

    Empty/null values retain their original state. A representative array shape
    is not full-trajectory coverage; only observed shared child keys are indexed.
    """
    yield evidence_path(parts)
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _paths(child, parts+[key])
    elif isinstance(value, list):
        if value and isinstance(value[0], dict):
            # A representative shape is not whole-trace availability.
            keys = set.intersection(*(set(v) for v in value if isinstance(v, dict)))
            for key in sorted(keys):
                yield from _paths(value[0][key], parts+[key])


def _verified(store, reference, dependencies):
    ref = ArtifactRef.from_dict(reference)
    with store.open_verified_file(ref, max_bytes=8*1024*1024) as handle:
        raw = handle.read()
    # Store owns suffix policy. Obtain actual path from its verified handle policy,
    # not a scan of unrelated files; this API exists on the current ArtifactStore.
    path = store._path(ref.sha256, ref.media_type)
    dependencies['public-'+ref.sha256] = path
    return raw


def _primitive(store, record, reference, dependencies):
    result = dict(status='unknown', reason='exact primitive box source unavailable',
                  source_asset_record=reference, vertices_local_m=None,
                  centre_of_mass_local_m=None, support_plane_local=None,
                  source_motion='unknown',
                  support_plane_semantics='local geometric face only; not stationary support or support force')
    files = [f for f in record['files'] if f['format'] == 'mjcf']
    if len(files) != 1:
        return result
    ref = files[0]['artifact']
    root = ET.fromstring(_verified(store, ref, dependencies))
    bodies = root.findall('./worldbody/body')
    if len(bodies) == 1:
        body = bodies[0]
        result.update(source_mjcf=ref, body_name=body.get('name'))
        # Source root motion is independent of AssetRecord.joints and geometry
        # resolution. Includes/defaults/nested bodies are outside this narrow
        # declaration; never infer stationary from an empty record joint list.
        if (root.find('default') is None and not root.findall('.//include')
                and not body.findall('.//body')):
            joints = body.findall('./joint')
            free_count = len(body.findall('./freejoint')) + sum(j.get('type') == 'free' for j in joints)
            if free_count == 1 and len(joints) == sum(j.get('type') == 'free' for j in joints):
                result['source_motion'] = 'free'
            elif free_count == 0:
                result['source_motion'] = 'jointed' if joints else 'stationary'
    if record['collision']['kind'] != 'primitive':
        return result
    geoms = root.findall('.//geom')
    if len(bodies) != 1 or len(geoms) != 1 or geoms[0] not in list(bodies[0]):
        return result
    body, geom = bodies[0], geoms[0]
    # A deliberately narrow exact-source case. Defaults/includes/nested/articulated
    # transforms are unknown, never reconstructed as a guessed AABB/COM/cavity.
    if root.find('default') is not None or root.findall('.//include') or record['joints']:
        return result
    if any(k in body.attrib for k in ('pos','quat','euler','axisangle','xyaxes','zaxis')) or \
            any(k in geom.attrib for k in ('quat','euler','axisangle','xyaxes','zaxis','fromto')):
        return result
    if geom.get('type') != 'box' or geom.get('size') is None:
        return result
    half = [float(x) for x in geom.get('size').split()]
    centre = [float(x) for x in geom.get('pos','0 0 0').split()]
    check(len(half)==len(centre)==3 and all(math.isfinite(x) for x in half+centre) and
          all(x>0 for x in half), 'Invalid primitive source dimensions')
    vertices = [[centre[i]+signs[i]*half[i] for i in range(3)]
                for signs in [(a,b,c) for a in (-1,1) for b in (-1,1) for c in (-1,1)]]
    return dict(result, status='source_resolved', reason='single exact local collision box; not dynamic force/COM evidence',
                source_mjcf=ref, body_name=body.get('name'), vertices_local_m=vertices,
                center_local_m=centre, half_extents_m=half,
                support_plane_local={'normal':[0,0,1],'offset_m':centre[2]+half[2]})


def _source_records(store, scene, dependencies):
    records = {}
    for entry in scene['assets']:
        record = strict_json_loads(_verified(store, entry['record'], dependencies))
        asset_record.validate(record)
        check(record['asset_id'] == entry['asset_id'], 'AssetRecord identity differs')
        records[entry['asset_id']] = (record,entry['record'])
    return records


def source_geometry(store, scene):
    """Narrow public source geometry, independent of Task/Judge/observations.

    scene is a validated SceneGraph object or its ArtifactStore reference. Only
    explicit referenced records and the existing exact primitive parser are read.
    Vertices/planes are in each node's source-root local axes, in metres; neither
    initial world pose nor dynamic/COM/force/success evidence is inferred.
    source_motion declares only unique MJCF root-body freejoint/joint topology;
    stationary is a source declaration, not measured immobility or applied setup.
    For an in-memory graph, the caller must pin its original separately; each row
    carries its canonical graph digest. A store reference is also indexed here.
    """
    dependencies = {}
    if isinstance(scene, ArtifactRef) or isinstance(scene, dict) and set(scene) == {'kind','sha256','media_type'}:
        reference = scene.to_dict() if isinstance(scene, ArtifactRef) else scene
        check(reference['kind'] == 'ir.scene-graph' and reference['media_type'] == 'application/json',
              'SceneGraph reference required')
        scene = strict_json_loads(_verified(store, reference, dependencies))
    scene_graph.validate(scene)
    private_fields(scene)
    records = _source_records(store,scene,dependencies)
    digest = sha(scene)
    geometry = {}
    for node in scene['nodes']:
        record, reference = records[node['asset_id']]
        geometry[node['node_id']] = dict(_primitive(store,record,reference,dependencies),
            node_id=node['node_id'], asset_id=node['asset_id'], units='m',
            frame_id=node['node_id'], source_root_frame_id=record['frames']['root_frame_id'],
            coordinates='source-root local axes; use measured node pose for world transform',
            source_scene_graph_sha256=digest)
    index = evidence_index(dependencies)
    verify_evidence_index(index)
    return dict(geometry=geometry,dependencies=dependencies,evidence_index=index)


def assemble_public_input(task, scene, observations, cases, *, requirement_owners,
                          initial_state, store, runtime_config, public_paths):
    """I0 composition interface; returns existing inputs/runtime_scene/dependencies.

    public_paths MUST index original task, scene, observations, initial_state and
    runtime_config JSON bytes; ownership and cases are bound by inputs/freeze.
    No keyword inference, same-task bypass or prior scene mapping is permitted.
    """
    scene_graph.validate(scene)
    validate_state(initial_state)
    finite_tree(runtime_config)
    private_fields(runtime_config)
    originals = dict(task=task, scene=scene, observations=observations,
                     initial_state=initial_state, runtime_config=runtime_config)
    check(set(originals) <= set(public_paths), 'Public input original paths missing')
    for name,value in originals.items():
        check(strict_json_loads(Path(public_paths[name]).read_bytes()) == value,
              'Public original differs: '+name)
    if 'cases' in public_paths:
        check(strict_json_loads(Path(public_paths['cases']).read_bytes()) == cases, 'Public cases original differs')
    inputs = build_input(task, scene, observations, cases, requirement_owners=requirement_owners)
    check(set(initial_state['entities']) == set(inputs['observations']['source_binding']['node_ids']),
          'Representative state scene node inventory differs')
    dependencies = {k:Path(v).resolve(strict=True) for k,v in public_paths.items()}
    sourced = source_geometry(store,scene)
    dependencies.update(sourced['dependencies'])
    geometries, contact_bodies = sourced['geometry'], {}
    # Contact candidates need record joint declarations, not a second geometry
    # implementation. Reverification also rejects a record changed since extraction.
    records = _source_records(store,scene,dependencies)
    for node in scene['nodes']:
        node_id = node['node_id']; record, ref = records[node['asset_id']]
        check(initial_state['entities'][node_id]['asset_id'] == node['asset_id'], 'Observed asset identity differs')
        # Record declared child links of gripper mimic joints. These are explicit
        # body candidates, not a claim of collision contact or bilateral grasp.
        candidates = [j['child'] for j in record['joints'] if
                      j.get('mimic',{}).get('joint') in scene['robot']['controlled_joints']]
        links = initial_state['entities'][node_id]['links']
        contact_bodies[node_id] = dict(body_candidates=[b for b in candidates if b in links],
            source_asset_record=ref, status='declared_link_mapping',
            unknown='collision-body equivalence/grasp remains measured, not attested')
    physics = runtime_config.get('runtime_physics',{})
    clock = {k:deepcopy(physics.get(k)) for k in ('physics_dt_s','control_dt_s','substeps')}
    p,c,n = (clock[k] for k in ('physics_dt_s','control_dt_s','substeps'))
    valid = type(p) in (int,float) and type(c) in (int,float) and type(n) is int and \
            math.isfinite(p) and math.isfinite(c) and p>0 and c>0 and n>0 and abs(p*n-c)<=1e-10
    clock.update(status='configured' if valid else 'unknown', source='runtime_config.runtime_physics',
                 within_cycle_order=None, sampling=initial_state['contacts']['sampling'])
    fields = list(_paths(initial_state,['state_trace']))
    missing = [f for f in observations['available_fields'] if f not in fields]
    mapping = dict(geometry=geometries, contact_bodies=contact_bodies, clocks=clock,
        roles=deepcopy(task.get('payload',task)['roles']), observation_schema_fields=fields,
        representative_state=deepcopy(initial_state), declared_fields_without_initial_leaf=missing,
        task_parameters=deepcopy(task.get('payload',task)['parameters']),
        interpretation='representative readback/schema, NOT full-trace availability or task acceptance',
        unknown=['task-specific stability thresholds require explicit basis',
                 'within-cycle order absent from cycle-end State API',
                 'config/quality/batch/host attestations remain unverified'])
    runtime = dict(scene_id=scene['scene_id'],source_graph=deepcopy(scene),
        source_scene_graph_sha256=sha(scene),host_numeric_policy={'public_input_mapping':mapping},
        geometry_trust={'policy_id':'source-public-mapping-unverified','source_episode_sha256':None},
        hard_attestation={'policy_id':'host-unexecuted','source_episode_sha256':None,
                          'hard_results':None,'executed_substep_count':0}, trusted_geometry_samples=None)
    from .protocol import validate_composition
    validate_composition(inputs,runtime)
    index = evidence_index(dependencies)
    verify_evidence_index(index)
    return dict(inputs=inputs,runtime_scene=runtime,dependencies=dependencies,evidence_index=index,
                reviewer_requirements='CURRENT full candidate + original input + cases/truth + real host reports; fresh independent execution required')
