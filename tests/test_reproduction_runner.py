"""Deployment lifecycle tests; software fixtures, never Production evidence."""
from pathlib import Path
import sys
import pytest
from datafarm.entry.reproduction import Stages,write_new


def test_no_overwrite_and_identity_resume(tmp_path):
    out=tmp_path/'run';s=Stages(out,{'source':'a'})
    with pytest.raises(ValueError,match='fresh'):Stages(out,{'source':'a'})
    assert Stages(out,{'source':'a'},True).state==s.state
    with pytest.raises(ValueError,match='identity'):Stages(out,{'source':'b'},True)
    value=out/'input.json';write_new(value,{'x':1});before=value.read_bytes()
    write_new(value,{'x':1})
    with pytest.raises(ValueError,match='differs'):write_new(value,{'x':2})
    assert value.read_bytes()==before


def test_complete_reuse_checks_hash_and_failed_stage_not_replayed(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});target=s.output/'answer'
    argv=[sys.executable,'-c',"from pathlib import Path; Path("+repr(str(target))+").write_text('ok')"]
    s.stage('probe',argv,outputs=[target]);before=target.stat().st_mtime_ns
    s.stage('probe',argv,outputs=[target]);assert target.stat().st_mtime_ns==before
    target.write_text('changed')
    with pytest.raises(ValueError,match='drifted'):s.stage('probe',argv,outputs=[target])
    with pytest.raises(RuntimeError,match='failed'):s.stage('fault',[sys.executable,'-c','raise SystemExit(7)'])
    assert s.state['stages']['fault']['returncode']==7
    with pytest.raises(ValueError,match='retained'):s.stage('fault',[sys.executable,'-c','pass'])
    assert s.state['status']=='failed'


def test_interrupted_stage_cannot_self_certify(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});s.state['stages']['partial']={'status':'RUNNING','pid':123};s.save()
    resumed=Stages(s.output,{'a':1},True)
    with pytest.raises(ValueError,match='incomplete'):resumed.stage('partial',[sys.executable,'-c','pass'])


def test_rejected_existing_run_never_changes_evidence(tmp_path,monkeypatch):
    from datafarm.entry import reproduction as r
    out=tmp_path/'prior';out.mkdir();marker=out/'run.json';marker.write_text('{"status":"complete"}')
    before=marker.read_bytes()
    monkeypatch.setattr(r,'preflight',lambda *a,**k: (_ for _ in ()).throw(AssertionError('must reject before preflight')))
    assert r.main(['native','--restored',str(tmp_path/'missing'),'--output',str(out)])==2
    assert marker.read_bytes()==before


@pytest.fixture
def image_source(tmp_path):
    """Real tiny MP4s with synthetic IR; never a Production run."""
    import json
    from copy import deepcopy
    from test_b_image_hdf5 import source
    from test_render_isaac_plan import IDENTITY
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    # Reuse the established software fixture, then make camera motion source-consistent.
    store, reference, manifest = source.__wrapped__(tmp_path)
    spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    spec['engine'] = 'mujoco_native'; spec['lights'] = []
    for view, variant, stream in zip(spec['views'], spec['variants'], manifest['streams'], strict=True):
        camera = view.pop('camera_id')
        view.update(kind='virtual', pose=deepcopy(IDENTITY), intrinsics={'fx':12,'fy':12,'cx':8,'cy':8,'width':16,'height':16})
        stream['camera_id'] = 'view.'+view['view_id']; variant['light_set'] = []
        stream['extrinsics'] = store.put_json('camera.extrinsics', {'convention':'opencv', 'frames':[
            {'frame_index':i,'control_step':step,'T_world_camera':deepcopy(IDENTITY)} for i,step in enumerate((0,4,8))]}).to_dict()
        for row in manifest['frame_map']:
            if row['variant_id'] == stream['variant_id']:
                row['camera_id'] = stream['camera_id']; row['extrinsics'] = stream['extrinsics']
    manifest['render_spec'] = store.put_json('ir.render-spec',spec).to_dict()
    manifest['engine'] = {'name':'mujoco_native','mujoco':'3.12.0'}
    mref = store.put_json('ir.render-manifest',manifest).to_dict()
    payload = store.document(ArtifactRef.from_dict(reference)).payload
    path = tmp_path/'images.h5'
    write_episode_hdf5(payload,path,episode_ref=reference,store=store,render_manifest_ref=mref)
    return store,payload,reference,mref,path


def test_source_video_all_pixels_and_calibration_match(image_source):
    from datafarm.entry.reproduction import audit_source_images
    rows = audit_source_images(*image_source)
    assert len(rows) == 2
    assert all(row['all_decoded_pixels']=='PASS' for row in rows)


@pytest.mark.parametrize('change',['pixel','intrinsics-ref','intrinsics-value','extrinsics-ref','video-ref','pose','manifest-ref','fps','coverage'])
def test_source_image_single_variable_tamper_is_rejected(image_source, change):
    import h5py,json
    from datafarm.entry.reproduction import audit_source_images
    store,payload,reference,mref,path=image_source
    with h5py.File(path,'r+') as h:
        camera=next(iter(h['frames']));variant=next(iter(h['frames'][camera]));g=h['frames'][camera][variant]
        if change=='pixel':g['rgb'][1,0,0,0]=(int(g['rgb'][1,0,0,0])+1)%256
        elif change=='intrinsics-ref':g.attrs['intrinsics_ref']='{}'
        elif change=='intrinsics-value':g['intrinsics'].attrs['fx']=99
        elif change=='extrinsics-ref':g.attrs['extrinsics_ref']='{}'
        elif change=='video-ref':g.attrs['video_ref']='{}'
        elif change=='pose':g['T_world_camera'][0,0]=999
        elif change=='manifest-ref':h['meta'].attrs['render_manifest_ref']='{}'
        elif change=='fps':g.attrs['fps']=60
        else:del h['frames'][camera]
    with pytest.raises(ValueError):audit_source_images(store,payload,reference,mref,path)


@pytest.mark.parametrize('change',['q','dq','applied','requested','episode-ref'])
def test_complete_hdf5_state_action_tamper_is_rejected(image_source,change):
    import h5py
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    store,payload,reference,mref,path=image_source
    with h5py.File(path,'r+') as h:
        if change=='episode-ref':h['meta'].attrs['episode_ref']='{}'
        elif change in ('q','dq'):h['state/robots/robot/'+change][0,0]=9876
        else:h['action/robots/robot/'+change][0,0]=1234
    with pytest.raises(ValueError):audit_hdf5(payload,path,reference)


def test_thin_production_run_cannot_self_certify(tmp_path):
    from datafarm.entry.reproduction import audit_run_integrity
    with pytest.raises(FileNotFoundError):audit_run_integrity(tmp_path,None,{}, {})


def test_verify_missing_store_never_creates_it(tmp_path):
    from datafarm.entry.reproduction import verify_native
    with pytest.raises(ValueError,match='read-only'):verify_native(tmp_path/'absent')
    assert not (tmp_path/'absent').exists()
