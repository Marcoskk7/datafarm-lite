"""Current transform descriptor consumers; CPU fixtures, not physical acceptance."""
from copy import deepcopy
import numpy as np
import pytest
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel import episode_measurements as measurements
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactIntegrityError
from datafarm.judge import episode_input
from test_binary_measurement_callers import fixture as mesh_fixture
from test_b_judge_episode import contract


def fixture(tmp_path):
    store, ep, raw = mesh_fixture(tmp_path, producer=True)
    rows = raw["geometry_transforms"]
    for i, row in enumerate(rows):
        for shape in row["shapes"]:
            shape["body_pose"][0][3] = i + .25
    raw["geometry_transforms"] = codec.publish_binary_transform_stream(
        store, raw["geometry_catalog"], rows, action_count=1, substeps=2, control_dt_s=.1)
    offset = 0
    for row, sample in zip(raw["hard_substeps"], raw["geometry_transforms"]["samples"]):
        for source in codec.BINARY_GEOMETRY_SOURCES:
            row[source]["shapes"] = []
        for j, index in enumerate(sample["geometry_indices"]):
            gid = raw["geometry_transforms"]["geometry_ids"][index]
            e = raw["geometry_catalog"]["entries"][gid]
            row[e["geometry_source"]]["shapes"].append({"availability":"available",
                "geometry_id":gid,"source_mapping":deepcopy(e["source_identity"]),
                "transform_record_index":offset+j})
        offset += len(sample["geometry_indices"])
    return store, ep, raw


def test_bind_verifies_static_and_dynamic_artifacts_without_mutation(tmp_path, monkeypatch):
    store, ep, raw = fixture(tmp_path); before = deepcopy(raw)
    opened=[]; original=store.open_verified_file
    def read(ref, **kw):
        opened.append(ref); return original(ref, **kw)
    monkeypatch.setattr(store,"open_verified_file",read)
    bound=measurements.bind_measurements(ep,raw,store=store)
    assert raw==before and bound["geometry_transforms"]==raw["geometry_transforms"]
    assert len(opened)==7  # six static arrays + one dynamic matrix artifact
    monkeypatch.setattr(store,"open_verified_file",lambda *a,**k:pytest.fail("metadata read"))
    assert measurements.assert_measurements_valid(bound,ep) is None
    assert ep["termination"]["reason_code"]=="LOCAL_IK_NONCONVERGENCE"


@pytest.mark.parametrize("mutation",["tail","clock","shape_missing","source_mapping","record_index","duplicate_matrix"])
def test_channel_clock_descriptor_rejection(tmp_path,mutation):
    store, ep, raw = fixture(tmp_path)
    stream=raw["geometry_transforms"]
    source=sorted(codec.BINARY_GEOMETRY_SOURCES)[0]
    shape=raw["hard_substeps"][0][source]["shapes"][0]
    if mutation=="tail": stream["samples"].pop()
    elif mutation=="clock": raw["hard_substeps"][0]["time_s"]+=.001
    elif mutation=="shape_missing": raw["hard_substeps"][0][source]["shapes"].clear()
    elif mutation=="source_mapping": shape["source_mapping"]={"wrong":1}
    elif mutation=="record_index": shape["transform_record_index"]=True
    else: shape["body_pose"]=np.eye(4).tolist()
    stream["stream_hash"]=codec._binary_json_digest({k:v for k,v in stream.items() if k!="stream_hash"})
    with pytest.raises(ValueError): measurements.bind_measurements(ep,raw,store=store)


def test_binary_matrix_tamper_rejected_at_bind(tmp_path):
    store,ep,raw=fixture(tmp_path)
    ref=ArtifactRef.from_dict(raw["geometry_transforms"]["matrices"]["ref"])
    with store._path(ref.sha256,ref.media_type).open("r+b") as f:
        f.seek(-1,2);f.write(b"x")
    with pytest.raises(ArtifactIntegrityError): measurements.bind_measurements(ep,raw,store=store)


def test_rehashed_invalid_matrix_rejected_at_bind(tmp_path):
    store,ep,raw=fixture(tmp_path);stream=raw["geometry_transforms"]
    ref=ArtifactRef.from_dict(stream["matrices"]["ref"])
    with store.open_verified_file(ref,max_bytes=stream["matrices"]["file_bytes"]) as f: a=np.load(f)
    a[-1,0,3,0]=1.
    p=tmp_path/"invalid.npy";np.save(p,a,allow_pickle=False)
    stream["matrices"]["ref"]=store.put_file(ref.kind,p,media_type=ref.media_type).to_dict()
    stream["stream_hash"]=codec._binary_json_digest({k:v for k,v in stream.items() if k!="stream_hash"})
    with pytest.raises(codec.BinaryGeometryError,match="INVALID_DYNAMIC_AFFINE"):
        measurements.bind_measurements(ep,raw,store=store)


def test_judge_descriptor_paths_and_requested_last_substep(tmp_path):
    store,ep,raw=fixture(tmp_path)
    ep["episode_measurements"]=measurements.bind_measurements(ep,raw,store=store)
    projected=episode_input.project_episode(ep)
    assert episode_input.validate_input(projected,contract(ep)) is projected
    assert episode_input.path_exists(projected,episode_input.evidence_path([
        "episode_measurements","geometry_transforms","matrices","ref","sha256"]))
    for field in ("body_pose","shape_transform","vertices_world_m"):
        assert not episode_input.path_exists(projected,episode_input.evidence_path([
            "episode_measurements","geometry_transforms",field]))
    gid=raw["geometry_transforms"]["geometry_ids"][0]
    request={"geometry_id":gid,"control_step":0,"substep_index":1}
    evidence=episode_input.resolve_requested_geometry(store,projected,[request],limits=None)[0]
    assert evidence["time_s"]==.1 and evidence["vertices_world_m"][0,0]==1.25
    receipt=episode_input.geometry_receipt(store,projected,[request])
    assert episode_input.validate_geometry_receipt(receipt,projected) is receipt
    with pytest.raises(ValueError):
        episode_input.resolve_requested_geometry(store,projected,[{**request,"substep_index":2}],limits=None)


def test_old_list_is_not_current_descriptor(tmp_path):
    store,ep,raw=fixture(tmp_path);raw["geometry_transforms"]=[]
    with pytest.raises(ValueError,match="binary transform stream"):
        measurements.bind_measurements(ep,raw,store=store)


def test_partial_shape_gap_keeps_explicit_diagnostic(tmp_path):
    store,ep,raw=fixture(tmp_path)
    stream=raw["geometry_transforms"]
    samples=[codec.resolve_binary_transform_sample(store,raw["geometry_catalog"],stream,
        control_step=0,substep_index=i,action_count=1,substeps=2,control_dt_s=.1) for i in range(2)]
    removed=samples[1]["shapes"].pop()
    source=raw["geometry_catalog"]["entries"][removed["geometry_id"]]["geometry_source"]
    raw.update(coverage="partial",unavailable_reason="MISSING_SHAPE")
    raw["geometry_transforms"]=codec.publish_binary_transform_stream(store,raw["geometry_catalog"],samples,
        action_count=1,substeps=2,control_dt_s=.1,coverage="partial",unavailable_reason="MISSING_SHAPE")
    row=raw["hard_substeps"][1]
    diagnostic={"availability":"unavailable","geometry_source":source,
        "geometry_id":removed["geometry_id"],"source_mapping":removed["source_mapping"],"reason_code":"MISSING_SHAPE"}
    row[source].update(coverage="partial",shapes=[diagnostic])
    clock={k:row[k] for k in ("control_step","substep_index","time_s")}
    raw["geometry_unavailable"]=[{**clock,**diagnostic},{**clock,"availability":"unavailable",
        "geometry_source":source,"source_mapping":{},"reason_code":"SOURCE_PARTIAL"}]
    # Compact record indices follow only available shapes.
    offset=0
    for row,sample in zip(raw["hard_substeps"],raw["geometry_transforms"]["samples"]):
        for j,index in enumerate(sample["geometry_indices"]):
            gid=raw["geometry_transforms"]["geometry_ids"][index]
            for source in codec.BINARY_GEOMETRY_SOURCES:
                for shape in row[source]["shapes"]:
                    if shape.get("availability")=="available" and shape["geometry_id"]==gid:
                        shape["transform_record_index"]=offset+j
        offset+=len(sample["geometry_indices"])
    bound=measurements.bind_measurements(ep,raw,store=store)
    assert bound["coverage"]=="partial" and bound["geometry_unavailable"]==raw["geometry_unavailable"]
    raw["geometry_unavailable"].pop(0)
    with pytest.raises(ValueError,match="per-shape"):
        measurements.bind_measurements(ep,raw,store=store)


def test_current_descriptor_real_worker_preserves_failure_semantics(tmp_path):
    from datafarm.judge.execution import run_source
    store,ep,raw=fixture(tmp_path)
    ep["episode_measurements"]=measurements.bind_measurements(ep,raw,store=store)
    projected=episode_input.project_episode(ep)
    source="def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'fixture')"
    result=run_source(source,projected,contract(ep),{},diagnose_execution=True)
    assert result["reason_code"]=="EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE"
    assert result["outcome"]!="success"


def test_descriptor_metadata_validation_does_not_open_matrix_artifact(tmp_path,monkeypatch):
    store,ep,raw=fixture(tmp_path)
    ep["episode_measurements"]=measurements.bind_measurements(ep,raw,store=store)
    projected=episode_input.project_episode(ep)
    monkeypatch.setattr(codec,"_read_binary_array",lambda *a,**k:pytest.fail("metadata attempted binary read"))
    result=episode_input.validate_binary_measurement_metadata(projected)
    assert result["binary_verified"] is False and result["dynamic_samples"]==2
    assert result["world_expanded"] is False


@pytest.mark.parametrize("actions", [0, 1])
def test_empty_catalog_partial_still_verifies_dynamic_artifact(tmp_path, actions, monkeypatch):
    store,ep,raw=mesh_fixture(tmp_path,producer=True)
    raw["geometry_catalog"]["entries"].clear()
    if actions==0:
        ep["actions"]=[];ep["state_trace"]=ep["state_trace"][:1]
        raw["hard_substeps"]=[]
    samples=[]
    for row in raw["hard_substeps"]:
        samples.append({k:row[k] for k in ("control_step","substep_index","time_s")} | {"shapes":[]})
        for source in codec.BINARY_GEOMETRY_SOURCES:
            row[source]={"availability":"unavailable","coverage":"partial","shapes":[]}
            raw["geometry_unavailable"].append({k:row[k] for k in ("control_step","substep_index","time_s")} |
                {"geometry_source":source,"source_mapping":{},"availability":"unavailable","reason_code":"MISSING"})
    raw.update(coverage="partial",unavailable_reason="MISSING")
    raw["geometry_transforms"]=codec.publish_binary_transform_stream(store,raw["geometry_catalog"],samples,
        action_count=actions,substeps=2,control_dt_s=.1,coverage="partial",unavailable_reason="MISSING")
    bound=measurements.bind_measurements(ep,raw,store=store)
    assert bound["coverage"]=="partial"
    ref=ArtifactRef.from_dict(raw["geometry_transforms"]["matrices"]["ref"])
    with store._path(ref.sha256,ref.media_type).open("r+b") as f: f.seek(-1,2);f.write(b"x")
    with pytest.raises(ArtifactIntegrityError): measurements.bind_measurements(ep,raw,store=store)
