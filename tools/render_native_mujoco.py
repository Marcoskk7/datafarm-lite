#!/usr/bin/env python3
"""Render source-bound physical and virtual views from a sealed native MuJoCo Episode."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import numpy as np

from datafarm.adapters.render.isaac.video import Encoder
from datafarm.adapters.sim.mujoco_runtime import build_scene, measured_frame_pose, wxyz, xyzw
from datafarm.entry.mujoco_migration import read_package
from datafarm.entry.episode_export import export_episode
from datafarm.ir import render_spec, scene_graph
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import atomic_write_json
from datafarm.kernel.store import ArtifactStore
from datafarm.render import plan
from datafarm.render import terminal_capture as terminal
from datafarm.render.episode_binding import episode_ref as parse_episode_ref


CV_TO_GL = np.diag([1., -1., -1., 1.])


def load_packages(work, store, graph):
    bundle = store.load(ArtifactRef.from_dict(graph['asset_bundle']))['assets']
    assets = {entry['asset_id']: entry['record'] for entry in graph['assets']}
    if set(bundle) != set(assets):
        raise ValueError('asset bundle coverage differs from the Episode scene')
    packages = {}
    for asset, reference in bundle.items():
        expected = store.load(ArtifactRef.from_dict(reference))
        directory = work / 'mujoco' / expected['key']
        if expected['identity']['record'] != assets[asset] or read_package(directory) != expected:
            raise ValueError(f'{asset}: package differs from the sealed native scene')
        packages[asset] = directory.resolve()
    return packages


def robot_root_aliases(store, graph, model):
    """Recover merged URDF root names only from the SceneGraph's bound source bytes."""
    import xml.etree.ElementTree as ET

    records = {entry['asset_id']: entry['record'] for entry in graph['assets']}
    aliases = {}
    for node in graph['nodes']:
        merged = node['node_id'] + '/asset_robot_root'
        if node['semantic_tag'] != 'robot' or not any(model.body(i).name == merged for i in range(1, model.nbody)):
            continue
        record = store.load(ArtifactRef.from_dict(records[node['asset_id']]))
        sources = [row['artifact'] for row in record['files'] if row['format'] == 'urdf']
        if len(sources) != 1:
            raise ValueError('merged native robot root requires one bound URDF')
        source = store.load_bytes(ArtifactRef.from_dict(sources[0]))
        if len(source) > 10_000_000 or b'<!DOCTYPE' in source.upper() or b'<!ENTITY' in source.upper():
            raise ValueError('unsupported bound URDF XML')
        robot = ET.fromstring(source)
        links = [link.get('name') for link in robot.findall('link')]
        children = {child.get('link') for child in robot.findall('joint/child')}
        roots = set(links) - children
        if robot.tag != 'robot' or len(set(links)) != len(links) or len(roots) != 1 or not all(links):
            raise ValueError('bound URDF requires one named kinematic root')
        aliases[node['node_id']] = roots.pop()
    return aliases


class Playback:
    TOLERANCE = 1e-5

    def __init__(self, model, graph, *, root_link_aliases=None, require_links=False):
        import mujoco

        self.graph = graph
        self.mj, self.model, self.data = mujoco, model, mujoco.MjData(model)
        self.roots, self.joints, self.links = {}, {}, {}
        self.require_links = require_links
        aliases = root_link_aliases or {}
        if set(aliases) - {node['node_id'] for node in graph['nodes'] if node['semantic_tag'] == 'robot'}:
            raise ValueError('root aliases must belong to scene robots')
        for node in graph['nodes']:
            name = node['node_id']
            prefix = name + '/'
            roots = [model.body(i) for i in range(1, model.nbody) if model.body(i).name.startswith(prefix)
                     and model.body_parentid[i] == 0]
            if len(roots) != 1:
                raise ValueError(f'{name}: expected exactly one native entity root')
            body, = roots
            self.roots[name] = body
            links = {model.body(i).name.removeprefix(prefix): model.body(i) for i in range(1, model.nbody)
                     if model.body(i).name.startswith(prefix)}
            if name in aliases:
                original = aliases[name]
                if body.name != prefix + 'asset_robot_root' or (original in links and original != 'asset_robot_root'):
                    raise ValueError(f'{name}: bound URDF root alias differs from compiled model')
                links[original] = links.pop('asset_robot_root')
            self.links[name] = links
            self.joints[name] = {model.joint(i).name.removeprefix(prefix): i for i in range(model.njnt)
                                 if model.joint(i).name.startswith(prefix) and int(model.jnt_type[i]) in (2, 3)}
        self.worst = {'position_m': 0., 'angle_rad': 0., 'joint': 0.}

    def restore(self, state):
        model, data = self.model, self.data
        self.mj.mj_resetData(model, data)
        data.time = state['time_s']
        data.qvel[:] = 0
        for node, body in self.roots.items():
            source = state['entities'][node]
            joint_id = int(model.body_jntadr[body.id])
            if joint_id >= 0 and int(model.jnt_type[joint_id]) == int(self.mj.mjtJoint.mjJNT_FREE):
                address = int(model.jnt_qposadr[joint_id])
                data.qpos[address:address + 7] = source['position_m'] + wxyz(source['quaternion_xyzw'])
            expected = {row['name']: row['q'] for row in source['joints']}
            if len(expected) != len(source['joints']) or expected.keys() != self.joints[node].keys():
                raise ValueError(f'{node}: recorded and compiled joint names differ')
            for name, index in self.joints[node].items():
                address = int(model.jnt_qposadr[index])
                data.qpos[address] = expected[name]
        self.mj.mj_forward(model, data)
        for node, body in self.roots.items():
            source = state['entities'][node]
            self._check_body_pose(body, source)
            if 'links' in source or self.require_links:
                links = source.get('links', {})
                if links.keys() != self.links[node].keys():
                    raise ValueError(f'{node}: recorded and compiled link coverage differs')
                for name, link_body in self.links[node].items():
                    self._check_body_pose(link_body, links[name])
            for row in source['joints']:
                actual = data.qpos[model.jnt_qposadr[self.joints[node][row['name']]]]
                self.worst['joint'] = max(self.worst['joint'], abs(actual - row['q']))
        tcp = self.graph.get('robot', {}).get('tcp', {})
        if tcp.get('T_link_tcp') is not None and (self.require_links or 'tcp' in state.get('robot', {})):
            from datafarm.simulation.robot_semantics import compose
            robots = [node['node_id'] for node in self.graph['nodes'] if node['semantic_tag'] == 'robot']
            robot, = robots
            body = self.links[robot][tcp['link']]
            actual = {'position_m': data.xpos[body.id].tolist(), 'quaternion_xyzw': xyzw(data.xquat[body.id])}
            self._check_pose(compose(actual, tcp['T_link_tcp']), state['robot']['tcp'])
        if not all(math.isfinite(value) for value in self.worst.values()) or max(self.worst.values()) > self.TOLERANCE:
            raise ValueError(f'recorded-state readback failed: {self.worst}')

    def _check_body_pose(self, body, source):
        self._check_pose({'position_m': self.data.xpos[body.id].tolist(),
                          'quaternion_xyzw': xyzw(self.data.xquat[body.id])}, source)

    def _check_pose(self, actual, source):
        position = math.dist(actual['position_m'], source['position_m'])
        quaternions = (actual['quaternion_xyzw'], source['quaternion_xyzw'])
        if any(not np.isfinite(q).all() or math.hypot(*q) == 0 for q in quaternions):
            raise ValueError('nonfinite or zero body rotation readback')
        angle = plan.quat_angle(*quaternions)
        if not math.isfinite(position) or not math.isfinite(angle):
            raise ValueError('nonfinite body pose readback')
        self.worst['position_m'] = max(self.worst['position_m'], position)
        self.worst['angle_rad'] = max(self.worst['angle_rad'], angle)

    def place_camera(self, camera, state):
        mount, link = camera['mount'], camera.get('link')
        if camera.get('virtual_pose') is not None:
            world = plan.pose_matrix(camera['virtual_pose']) @ CV_TO_GL
            return self._write_camera(camera, world)
        if link is not None:
            entity = state['entities'][mount]
            mount_pose = entity['links'][link]
            self._check_body_pose(self.links[mount][link], mount_pose)
            if max(self.worst.values()) > self.TOLERANCE:
                raise ValueError(f'recorded camera mount readback failed: {self.worst}')
        else:
            mount_pose = measured_frame_pose(self.graph, mount, state)
        world = plan.pose_matrix(mount_pose) @ plan.optical_offset(camera) @ CV_TO_GL
        return self._write_camera(camera, world)

    def _write_camera(self, camera, world):
        index = self.model.camera(camera['camera_id']).id
        self.model.cam_pos[index] = world[:3, 3]
        self.mj.mju_mat2Quat(self.model.cam_quat[index], np.ascontiguousarray(world[:3, :3]).reshape(9))
        self.mj.mj_camlight(self.model, self.data)
        observed = np.eye(4)
        observed[:3, 3] = self.data.cam_xpos[index]
        observed[:3, :3] = self.data.cam_xmat[index].reshape(3, 3)
        if not np.allclose(observed, world, atol=1e-8, rtol=0):
            raise ValueError(f"{camera['camera_id']}: camera transform readback differs")
        optical = observed @ CV_TO_GL
        return {'frame_id': 'world', 'position_m': optical[:3, 3].tolist(),
                'quaternion_xyzw': plan.matrix_to_quat(optical[:3, :3])}


def _render(work, episode_document, output, *, spec_document=None, allow_legacy_terminal=False,
           depth=False, encode_timeout_s=120):
    import mujoco

    store = ArtifactStore(work / 'store')
    ref = parse_episode_ref(json.loads(episode_document.read_bytes()))
    episode = store.document(ArtifactRef.from_dict(ref)).payload
    scene_ref = episode['setup']['scene_ref']
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    if graph['backend'] != scene_graph.NATIVE_MUJOCO_BACKEND:
        raise ValueError('native MuJoCo Episode required')
    from datafarm.render.episode_binding import check_resolved
    check_resolved(episode, {'scene_ref': scene_ref, 'graph': graph,
                            'asset_refs': [row['record'] for row in graph['assets']]})
    runtime = store.load(ArtifactRef.from_dict(episode['setup']['runtime_ref']))
    if graph['runtime_profile'] != episode['setup']['runtime_ref'] or runtime['version'] != mujoco.__version__:
        raise ValueError('runtime does not match the sealed Episode')
    cameras = [camera for camera in graph['cameras'] if camera['kind'] == 'physical']
    if not cameras and spec_document is None:
        raise ValueError('at least one camera required')


    from datafarm.expert.episode import validate_episode
    validate_episode(episode)
    event, event_origin = terminal.source_event(episode, allow_legacy=allow_legacy_terminal)
    if not event['trace_complete']:
        output.mkdir(parents=True)
        atomic_write_json(output / 'capture-failure.json', {
            'mode': terminal.MODE, 'episode': ref, 'event': event, 'status': 'failed',
            'reason': 'TERMINAL_STATE_UNAVAILABLE', 'image_completeness': 'failed'})
        raise ValueError('TERMINAL_STATE_UNAVAILABLE; no full tail export')
    states = episode['state_trace']
    states_by_step = {state['control_step']: state for state in states}
    if len(states_by_step) != len(states):
        raise ValueError('duplicate recorded control step')
    spec = {'schema': render_spec.SCHEMA, 'episode': ref, 'scene_graph': scene_ref, 'engine': render_spec.MUJOCO_ENGINE,
            'views': [{'view_id': c['camera_id'], 'kind': 'physical', 'camera_id': c['camera_id'], 'fps': c['fps']} for c in cameras],
            'materials': [], 'lights': [],
            'variants': [{'variant_id': c['camera_id'], 'view': c['camera_id'], 'material_set': [], 'light_set': []} for c in cameras],
            'output': {'format': 'mp4', 'codec': 'h264', 'crf': 18}}
    if spec_document is not None:
        spec = spec_document
        if spec['episode'] != ref or spec['scene_graph'] != scene_ref or spec['engine'] != render_spec.MUJOCO_ENGINE:
            raise ValueError('native RenderSpec source binding differs')
        render_spec.validate(spec, graph)
        if any(v['material_set'] or v['light_set'] for v in spec['variants']):
            raise ValueError('native replay requires asset appearance')
        by_camera = {c['camera_id']: c for c in cameras}
        cameras = [{**(by_camera[v['camera_id']] if v['kind'] == 'physical' else {
                    'camera_id': 'view.' + v['view_id'], 'intrinsics': v['intrinsics'],
                    'mount': 'world', 'offset': v['pose'], 'virtual_pose': v['pose']}),
                    'fps': v['fps'], 'view_id': v['view_id'],
                    'variant_id': variant['variant_id']}
                   for variant in spec['variants']
                   for v in spec['views'] if v['view_id'] == variant['view']]
    # Never mutate an input spec or source Episode; persist a new capture-bound spec.
    from copy import deepcopy
    spec = deepcopy(spec)
    spec['capture'] = {'schema': 'datafarm.capture-policy/1', 'terminal_required': True}
    for view in spec['views']:
        view['modalities'] = ['rgb', 'depth'] if depth else view.get('modalities', ['rgb'])
    render_spec.validate(spec, graph)
    if any(c.get('distortion', {}).get('model', 'none') != 'none' for c in cameras):
        raise ValueError('native replay requires undistorted selected cameras')
    unique_cameras = {c['camera_id']: c for c in cameras}
    model = build_scene(graph, load_packages(work, store, graph), solver=runtime['solver'],
                        replay_cameras=list(unique_cameras.values()))
    player = Playback(model, graph, root_link_aliases=robot_root_aliases(store, graph, model), require_links=True)
    # Admission covers every source state, not just the video sampling grid.
    # This does not advance physics or rewrite the recorded Episode.
    for state in states:
        player.restore(state)
    output.mkdir(parents=True)
    spec_ref = store.put_json('ir.render-spec', spec).to_dict()
    streams, frame_map, terminal_views = [], {}, []
    for camera in cameras:
        name, calibration = camera.get('variant_id', camera['camera_id']), camera['intrinsics']
        camera_id = camera['camera_id']
        height, width = calibration['height'], calibration['width']
        steps = render_spec.frame_steps([s['control_step'] for s in states], camera['fps'])
        encoder = Encoder(output / f'{name}.mp4', width=width, height=height, fps=camera['fps'], crf=spec['output']['crf'])
        frames, poses, depth_frames = [], [], []
        intrinsics_ref = store.put_json('camera.intrinsics', calibration).to_dict()
        view = next(v for v in spec['views'] if v['view_id'] == camera.get('view_id', camera_id))
        modalities = view.get('modalities', ['rgb'])
        try:
            with mujoco.Renderer(model, height, width) as renderer:
                for index, step in enumerate(steps):
                    player.restore(states_by_step[step])
                    camera_pose = player.place_camera(camera, states_by_step[step])
                    renderer.update_scene(player.data, camera=camera_id)
                    encoder.write(renderer.render())
                    if 'depth' in modalities:
                        renderer.enable_depth_rendering()
                        try:
                            data, media, kind = terminal.image_bytes(renderer.render().copy(), 'depth')
                            depth_frames.append(store.put_bytes(kind, data, media_type=media).to_dict())
                        finally:
                            renderer.disable_depth_rendering()
                    frames.append(dict(frame_index=index, control_step=step, status='ok'))
                    poses.append(dict(frame_index=index, control_step=step, T_world_camera=camera_pose))
                    if index % 300 == 0:
                        print(f'{name}: {index}/{len(steps)}', flush=True)
                def render_terminal():
                    # Fresh restore and render even if the periodic grid hit this step.
                    player.restore(states_by_step[event['control_step']])
                    transform = player.place_camera(camera, states_by_step[event['control_step']])
                    renderer.update_scene(player.data, camera=camera_id)
                    pixels = {'rgb': renderer.render().copy()}
                    if 'depth' in modalities:
                        renderer.enable_depth_rendering()
                        try:
                            pixels['depth'] = renderer.render().copy()
                        finally:
                            renderer.disable_depth_rendering()
                    return pixels, transform
                terminal_views.append(terminal.capture_view(
                    event, camera_id, name, intrinsics_ref, calibration, modalities, render_terminal, store))
            video = terminal.flush_encoder(encoder, encode_timeout_s)
        except BaseException as exc:
            atomic_write_json(output / 'capture-failure.json', {
                'mode': terminal.MODE, 'episode': ref, 'event': event, 'views': terminal_views,
                'failed_variant': name, 'status': 'failed',
                'reason': f'{type(exc).__name__}: {exc}', 'image_completeness': 'failed'})
            if encoder.process.poll() is None:
                encoder.process.kill()
            encoder.process.wait()
            raise
        frame_map[name] = frames
        streams.append({'camera_id': camera_id, 'view_id': camera.get('view_id', camera_id), 'variant_id': name, 'frame_count': len(steps),
                        'video': store.put_bytes('render.video', video, media_type='video/mp4').to_dict(),
                        'intrinsics': intrinsics_ref,
                        'extrinsics': store.put_json('camera.extrinsics', {'convention': 'opencv', 'frames': poses}).to_dict(),
                        **({'depth_frames': depth_frames} if 'depth' in modalities else {})})
    if max(player.worst.values()) > player.TOLERANCE:
        raise ValueError(f'recorded-state readback failed: {player.worst}')
    capture = terminal.receipt(event=event, origin=event_origin, episode_ref=ref, scene_ref=scene_ref,
                               spec_ref=spec_ref, views=terminal_views, encode_complete=True, write_complete=True)
    manifest = plan.manifest(terminal_capture=capture, spec_ref=spec_ref, spec=spec, engine={'mujoco': mujoco.__version__}, streams=streams,
                             frames=frame_map, playback={'status': 'verified', 'max_position_error_m': player.worst['position_m'],
                                 'max_joint_error': player.worst['joint'], 'max_rotation_error_rad': player.worst['angle_rad'],
                                 'tolerance_m': player.TOLERANCE, 'notes': 'Native measured-state playback with complete root/joint/link readback and zero physics steps; clock restored from each source state'})
    manifest_ref = store.put_json('ir.render-manifest', manifest).to_dict()
    atomic_write_json(output / 'manifest.json', {'render_manifest': manifest_ref})
    atomic_write_json(output / 'capture.json', capture)
    if capture['status'] != 'complete':
        raise ValueError('TERMINAL_CAPTURE_INCOMPLETE; manifest retained, no full tail export')
    return ref, manifest_ref



def render(work, episode_document, output, **options):
    """Fresh capture only; preserve a source-bound failure sidecar at every stage."""
    if output.exists():
        raise FileExistsError('capture output must be fresh; old attempts are never overwritten')
    try:
        return _render(work, episode_document, output, **options)
    except Exception as exc:
        output.mkdir(parents=True, exist_ok=True)
        # This is a diagnostic receipt, never a complete RenderManifest.
        source = parse_episode_ref(json.loads(episode_document.read_bytes()))
        atomic_write_json(output / 'capture-error.json', {
            'mode': terminal.MODE, 'episode': source, 'status': 'failed',
            'stage': 'native_capture', 'reason': f'{type(exc).__name__}: {exc}',
            'image_completeness': 'failed'})
        raise

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work', 'episode-ref', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--hdf5', type=Path)
    parser.add_argument('--spec', type=Path, help='capture-bound native RenderSpec JSON or reference')
    parser.add_argument('--allow-legacy-terminal-replay', action='store_true',
                        help='explicitly derive terminal event for old sealed Episodes; not online capture')
    parser.add_argument('--depth', action='store_true', help='capture periodic and terminal metric depth')
    parser.add_argument('--encode-timeout-s', type=float, default=120)
    args = parser.parse_args(argv)
    if not math.isfinite(args.encode_timeout_s) or args.encode_timeout_s <= 0:
        parser.error('encode timeout must be finite and positive')
    spec = None
    if args.spec:
        spec = json.loads(args.spec.read_text(encoding='utf-8'))
        if 'render_spec' in spec:
            spec = ArtifactStore(args.work / 'store').load(ArtifactRef.from_dict(spec['render_spec']))
        elif 'sha256' in spec:
            spec = ArtifactStore(args.work / 'store').load(ArtifactRef.from_dict(spec))
    ref, manifest_ref = render(args.work, args.episode_ref, args.output, spec_document=spec,
                              allow_legacy_terminal=args.allow_legacy_terminal_replay,
                              depth=args.depth, encode_timeout_s=args.encode_timeout_s)
    if args.hdf5:
        result = export_episode(ArtifactStore(args.work / 'store'), ref, args.hdf5, render_manifest_ref=manifest_ref)
        atomic_write_json(args.output / 'hdf5.json', result)


if __name__ == '__main__':
    main()
