"""Phase3.5 CPU geometry/protocol controls; no GL, GPU, model or visual review."""
from copy import deepcopy
from types import SimpleNamespace
import numpy as np
import pytest
from datafarm.render import native_online_capture as capture
from test_native_online_capture import camera, request


def model():
    return SimpleNamespace(vis=SimpleNamespace(map=SimpleNamespace(znear=.01, zfar=10.)),
                           stat=SimpleNamespace(extent=2.))


def test_explicit_near_clip_applied_without_mutating_physics():
    m = model(); cam = camera(); cam['near_clip_m'] = .08
    eyes = [SimpleNamespace(pos=np.zeros(3), forward=np.zeros(3), up=np.zeros(3)) for _ in range(2)]
    renderer = SimpleNamespace(scene=SimpleNamespace(camera=eyes),
                               update_scene=lambda *a, **kw: None,
                               render=lambda: np.zeros((140, 200, 3), dtype=np.uint8))
    host = SimpleNamespace(model=m, data=object(), graph={'frames': []})
    before = deepcopy(m)
    capture.render_rgb(host, cam, {'entities': {}}, renderer)
    assert all(eye.frustum_near == .08 and eye.frustum_far == 20. for eye in eyes)
    assert m == before
    # Axial depths only: housing .05 m clipped, task surface .12 m retained.
    assert .05 < eyes[0].frustum_near < .12
    assert eyes[0].frustum_width == cam['intrinsics']['width']*.08/(2*cam['intrinsics']['fx'])


@pytest.mark.parametrize('value', [0., -.01, True, '0.08', float('nan'), float('inf')])
def test_invalid_near_clip_rejected_before_output(tmp_path, value):
    r = request(tmp_path); r['cameras'][0]['near_clip_m'] = value
    with pytest.raises(ValueError, match='near'):
        capture.validate_request(r)
    assert not (tmp_path/'rgb').exists()


@pytest.mark.parametrize('cid', ['../escape', 'a/b', 'a\\b', '.', '..', '\x00'])
@pytest.mark.parametrize('calibrated', [False, True])
def test_camera_identity_path_rejected_before_output(tmp_path, cid, calibrated):
    r = request(tmp_path, cameras=[camera(cid) if calibrated else cid])
    with pytest.raises(ValueError, match='camera ID'):
        capture.validate_request(r)
    assert not (tmp_path/'rgb').exists()


def test_effective_clip_default_and_far_boundary():
    m = model(); cam = camera()
    assert capture.clipping_planes(m, cam) == {'near_clip_m': .02, 'far_clip_m': 20.,
                                              'near_origin': 'model_visual_znear_times_extent'}
    cam['near_clip_m'] = 20.
    with pytest.raises(ValueError, match='clipping'):
        capture.clipping_planes(m, cam)
