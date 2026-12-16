"""Optional native MuJoCo regressions for migration and measured runtime."""
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from datafarm.adapters.sim import mujoco_assets
from datafarm.adapters.sim.mujoco_runtime import DT, SUBSTEPS, NativeScene, build_scene
from datafarm.entry.mujoco_migration import load_migrated, qualify, read_package
from datafarm.entry.mujoco_scene_check import settle_scene
from datafarm.kernel.io import atomic_write_json, sha256_file
from datafarm.kernel.store import ArtifactStore
from datafarm.simulation.robot_binding import discover_urdf
from datafarm.simulation.tcp_control import ControlProfile


def test_urdf_migration_keeps_mass_and_adds_drives_and_coupling(tmp_path):
    mujoco = pytest.importorskip('mujoco')
    source = tmp_path / 'robot.urdf'
    inertial = '<inertial><origin xyz="0.01 0 0"/><mass value="0.1"/><inertia ixx="0.01" ixy="0" ixz="0" iyy="0.02" iyz="0" izz="0.02"/></inertial>'
    links = ''.join(f'<link name="{name}">{inertial}<collision><geometry><box size=".03 .04 .02"/></geometry></collision></link>'
                    for name in ('base', 'tool0', 'finger'))
    source.write_text(f'''<robot name="fixture">{links}
      <joint name="slide" type="prismatic"><parent link="base"/><child link="tool0"/>
        <origin xyz="0 0 .1"/><axis xyz="1 0 0"/><limit lower="0" upper=".06" effort="10" velocity="1"/></joint>
      <joint name="follower" type="prismatic"><parent link="tool0"/><child link="finger"/>
        <origin xyz="0 0 .1"/><axis xyz="1 0 0"/><limit lower="0" upper=".03" effort="10" velocity="1"/>
        <mimic joint="slide" multiplier=".5"/></joint>
    </robot>''', encoding='utf-8')
    package = tmp_path / 'package'
    package.mkdir()
    details = mujoco_assets.convert_robot(source, tmp_path, package, {
        'actuators': {'slide': {'kp': 300, 'kv': 10}}, 'tcp_bodies': ['finger'],
    })
    asset = package / 'model.xml'
    report = qualify(mujoco.MjModel.from_xml_path(str(asset)), details)
    assert (report['joints'], report['actuators'], report['equalities']) == (2, 1, 1)
    atomic_write_json(package / 'manifest.json', {'schema': 'datafarm.mujoco-asset/1',
                                                   'files': {'model.xml': sha256_file(asset)}})
    copied = tmp_path / 'relocated'
    shutil.copytree(package, copied)
    read_package(copied)
    graph = {'nodes': [{'node_id': 'robot.fixture', 'asset_id': 'robot.fixture',
                        'semantic_tag': 'robot', 'pose': {'frame_id': 'world', 'position_m': [0, 0, 0.1],
                                                        'quaternion_xyzw': [0, 0, 0, 1]}}]}
    model = build_scene(graph, {'robot.fixture': copied})
    assert model.opt.timestep * SUBSTEPS == pytest.approx(DT)
    assert model.site('robot.fixture/tcp_finger').id >= 0
    assert model.body('robot.fixture/tool0').mass[0] == pytest.approx(0.1)
    profile = ControlProfile(DT, 80, .04, .1, 1.0, {'slide': .1}, .002, .08, 6, 240, 500, 10, 10,
                             reference_speed_fraction=.6)
    native = NativeScene(model, graph, discover_urdf(source.read_bytes()), None, profile)
    native.reset({'slide': .02}, 0)
    tolerances = SimpleNamespace(drift_tol=.005, speed_tol=.01, joint_tol_active=.02,
                                 joint_tol_passive=.005, penetration_tol=.003)
    settle, penetration, _ = settle_scene(native, 20 * DT, tolerances)
    assert settle['steps'] == 20 * SUBSTEPS
    assert settle['stable'] and penetration['ok']
    assert settle['measured_joint_state']['robot.fixture']['slide'] == pytest.approx(.02, abs=.002)
    native.reset({'slide': .02}, 20)
    target = native.observe()['tcp']
    target['position_m'][0] += .006
    result = native.move_tcp({'schema_version': 'tcp-motion-request/1', 'target_pose': target, 'mode': 'position',
                              'linear_speed_m_s': .02, 'angular_speed_rad_s': .2, 'max_control_steps': 200})
    assert result['reason_code'] == 'TARGET_REACHED'
    (copied / 'model.xml').write_text('', encoding='utf-8')
    with pytest.raises(ValueError, match='bytes changed'):
        read_package(copied)


def test_native_assembly_refuses_a_package_for_another_asset_record(tmp_path):
    mujoco = pytest.importorskip('mujoco')
    store = ArtifactStore(tmp_path / 'store')
    asset_id, key = 'asset.fixture', '1' * 64
    directory = tmp_path / 'mujoco' / key
    directory.mkdir(parents=True)
    model = directory / 'model.xml'
    model.write_text('<mujoco/>', encoding='utf-8')
    record = store.put_json('ir.asset-record', {'asset': asset_id}).to_dict()
    manifest = {'schema': 'datafarm.mujoco-asset/1', 'key': key, 'files': {'model.xml': sha256_file(model)},
                'identity': {'record': record, 'mujoco': mujoco.__version__}}
    atomic_write_json(directory / 'manifest.json', manifest)
    atomic_write_json(directory.parent / 'migration.json',
                      {'assets': {asset_id: {'status': 'ready_for_probes', 'package': key}}})
    prepared = {'assets': {asset_id: {'record': record}}}
    paths, bundle = load_migrated(tmp_path, store, prepared)
    assert paths == {asset_id: directory}
    assert bundle['kind'] == 'sim.mujoco-asset-bundle'
    prepared['assets'][asset_id]['record'] = store.put_json('ir.asset-record', {'asset': 'other'}).to_dict()
    with pytest.raises(ValueError, match='incompatible provenance'):
        load_migrated(tmp_path, store, prepared)


def test_usd_conversion_requires_friction_and_preserves_compiled_inertials(tmp_path):
    mujoco = pytest.importorskip('mujoco')
    pytest.importorskip('pxr')
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    source = tmp_path / 'asset.usda'
    stage = Usd.Stage.CreateNew(str(source))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    body = UsdGeom.Xform.Define(stage, '/Asset').GetPrim()
    stage.SetDefaultPrim(body)
    UsdPhysics.RigidBodyAPI.Apply(body)
    mass = UsdPhysics.MassAPI.Apply(body)
    mass.CreateMassAttr(0.15)
    mass.CreateCenterOfMassAttr(Gf.Vec3f(0.01, 0, 0))
    mass.CreateDiagonalInertiaAttr(Gf.Vec3f(0.001, 0.002, 0.002))
    mass.CreatePrincipalAxesAttr(Gf.Quatf(1.0))
    mesh = UsdGeom.Mesh.Define(stage, '/Asset/collider')
    mesh.CreatePointsAttr([Gf.Vec3f(*xyz) for xyz in [(0, 0, 0), (0.1, 0, 0), (0, 0.1, 0), (0, 0, 0.1)]])
    mesh.CreateFaceVertexCountsAttr([3] * 4)
    mesh.CreateFaceVertexIndicesAttr([0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3])
    UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
    UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr('convexHull')
    stage.GetRootLayer().Save()
    with pytest.raises(ValueError, match='missing finite sliding friction'):
        mujoco_assets.convert_usd(source, 'rigid', tmp_path, {})
    report = mujoco_assets.convert_usd(source, 'rigid', tmp_path, {'sliding_friction': {'Asset/collider': 0.38}})
    validated = qualify(mujoco.MjModel.from_xml_path(str(tmp_path / 'model.xml')), report)
    assert validated['inertials'][0]['mass_kg'] == pytest.approx(0.15)
    assert validated['contacts'][0]['effective'] == pytest.approx([0.38, 0, 0])


def test_articulated_usd_keeps_slide_travel_and_damping(tmp_path):
    mujoco = pytest.importorskip('mujoco')
    pytest.importorskip('pxr')
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    source = tmp_path / 'drawer.usda'
    stage = Usd.Stage.CreateNew(str(source))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    root = UsdGeom.Xform.Define(stage, '/Asset').GetPrim()
    stage.SetDefaultPrim(root)
    friction = {}
    for prefix, x_offset in (('cabinet', 0.3), ('drawer', 0.)):
        path = f'/Asset/{prefix}'
        transform = UsdGeom.Xform.Define(stage, path)
        transform.AddTranslateOp().Set(Gf.Vec3d(x_offset, 0, 0))
        body = transform.GetPrim()
        UsdPhysics.RigidBodyAPI.Apply(body)
        mass = UsdPhysics.MassAPI.Apply(body)
        mass.CreateMassAttr(0.2)
        mass.CreateCenterOfMassAttr(Gf.Vec3f(0, 0, 0))
        mass.CreateDiagonalInertiaAttr(Gf.Vec3f(0.001, 0.001, 0.001))
        mesh = UsdGeom.Mesh.Define(stage, path + '/collider')
        mesh.CreatePointsAttr([Gf.Vec3f(*xyz) for xyz in [(0, 0, 0), (.05, 0, 0), (0, .05, 0), (0, 0, .05)]])
        mesh.CreateFaceVertexCountsAttr([3] * 4)
        mesh.CreateFaceVertexIndicesAttr([0, 2, 1, 0, 1, 3, 1, 2, 3, 2, 0, 3])
        UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
        UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr('convexHull')
        friction[path[1:] + '/collider'] = 0.4
    slide = UsdPhysics.PrismaticJoint.Define(stage, '/Asset/slide')
    slide.CreateBody0Rel().SetTargets(['/Asset/cabinet'])
    slide.CreateBody1Rel().SetTargets(['/Asset/drawer'])
    slide.CreateAxisAttr('Y')
    slide.CreateLowerLimitAttr(0.)
    slide.CreateUpperLimitAttr(.12)
    drive = UsdPhysics.DriveAPI.Apply(slide.GetPrim(), 'linear')
    drive.CreateTypeAttr('force')
    drive.CreateDampingAttr(2.0)
    stage.GetRootLayer().Save()
    report = mujoco_assets.convert_usd(source, 'articulation', tmp_path, {'sliding_friction': friction})
    model = mujoco.MjModel.from_xml_path(str(tmp_path / 'model.xml'))
    assert qualify(model, report)['joint_parameters'][0]['compiled_damping'] == 2.0
    data = mujoco.MjData(model)
    for travel in (0., .06, .12):
        data.qpos[model.joint('slide').qposadr[0]] = travel
        mujoco.mj_forward(model, data)
        assert data.body('Asset/drawer').xpos[1] == pytest.approx(travel)
        assert data.ncon == 0


def test_native_motion_through_real_isolated_worker(tmp_path):
    import os
    from datafarm.adapters.sandbox import probe_available
    from datafarm.adapters.agent_harness.scene_execution import run_expert
    from datafarm.entry.scene_rollout import SceneActions
    if os.name != 'posix' or not probe_available('bwrap')[0]:
        pytest.skip('real bwrap required')
    mj=pytest.importorskip('mujoco')
    urdf=tmp_path/'robot.urdf'
    inertial='<inertial><mass value=".1"/><inertia ixx=".01" ixy="0" ixz="0" iyy=".01" iyz="0" izz=".01"/></inertial>'
    urdf.write_text('<robot name="fixture">'+''.join('<link name="'+name+'">'+inertial+'</link>' for name in ('base','tool0'))+
        '<joint name="slide" type="prismatic"><parent link="base"/><child link="tool0"/><origin xyz="0 0 .1"/>'
        '<axis xyz="1 0 0"/><limit lower="0" upper=".06" effort="10" velocity="1"/></joint></robot>')
    package=tmp_path/'package';package.mkdir()
    mujoco_assets.convert_robot(urdf,tmp_path,package,{'actuators':{'slide':{'kp':300,'kv':10}},'tcp_bodies':['tool0']})
    graph={'nodes':[{'node_id':'robot.fixture','asset_id':'robot.fixture','semantic_tag':'robot',
        'pose':{'frame_id':'world','position_m':[0,0,.1],'quaternion_xyzw':[0,0,0,1]}}]}
    profile=ControlProfile(DT,80,.04,.1,1.,{'slide':.1},.002,.08,6,240,500,10,10,reference_speed_fraction=.6)
    native=NativeScene(build_scene(graph,{'robot.fixture':package}),graph,discover_urdf(urdf.read_bytes()),None,profile)
    native.reset({'slide':.02},20)
    expert=tmp_path/'expert.py'
    expert.write_text("def run(actions):\n    observation=actions.observe()\n    pose=observation['robot']['tcp']\n    pose['position_m'][0] += .006\n    result=actions.move_tcp({'target_pose':pose,'mode':'position','linear_speed_m_s':.02,'max_control_steps':200})\n    if result['reason_code'] != 'TARGET_REACHED':\n        raise ValueError('motion failed')\n")
    actions=SceneActions(native,native,native)
    run_expert(expert,actions,timeout_s=15,max_calls=4,expected_source=expert.read_bytes())
    assert native.control_step>0 and native.healthy
    assert actions.results[0]['reason_code']=='TARGET_REACHED'


@pytest.mark.parametrize("modern", [False, True])
def test_native_plan_checks_geometry_and_additive_preparation(tmp_path, monkeypatch, modern):
    from copy import deepcopy
    from datafarm.entry import mujoco_scene_check as check_module
    base = {"ok": True, "nodes": [{"node_id": "object.block"}], "spec_sha256": "a" * 64}
    monkeypatch.setattr(check_module.planning, "run_plan", lambda *a, **k: deepcopy(base))
    prepared = tmp_path / "prepared.json"
    prepared.write_text('{"assets":{}}', encoding="utf-8")
    planned = deepcopy(base)
    if modern:
        planned["prepared_sha256"] = sha256_file(prepared)
    check_module.validate_current_plan(tmp_path, {}, {}, {}, planned, spec_sha256="a" * 64)
    assert planned["nodes"] == base["nodes"]
    bad = deepcopy(planned)
    bad["nodes"] = []
    with pytest.raises(ValueError, match="current plan"):
        check_module.validate_current_plan(tmp_path, {}, {}, {}, bad, spec_sha256="a" * 64)
    bad = deepcopy(planned)
    bad["unknown_provenance"] = True
    with pytest.raises(ValueError, match="current plan"):
        check_module.validate_current_plan(tmp_path, {}, {}, {}, bad, spec_sha256="a" * 64)
    if modern:
        for wrong_digest in ("b" * 64, None):
            bad = deepcopy(planned)
            bad["prepared_sha256"] = wrong_digest
            with pytest.raises(ValueError, match="current plan"):
                check_module.validate_current_plan(tmp_path, {}, {}, {}, bad, spec_sha256="a" * 64)
        prepared.write_text('{"assets":{"changed":true}}', encoding="utf-8")
        with pytest.raises(ValueError, match="current plan"):
            check_module.validate_current_plan(tmp_path, {}, {}, {}, planned, spec_sha256="a" * 64)
