"""Software controls, not simulated task-success cases."""
import pytest
from datafarm.judge.geometry_relations import halfspace_relation,support_plane_relation


def region():
    return [{'normal':n,'offset_m':1} for n in ([1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1])]


def test_entire_shape_not_centre():
    inside=halfspace_relation([[-.5,-.5,0],[.5,.5,.2]],region())
    edge=halfspace_relation([[-.5,-.5,0],[1.1,.5,.2]],region())
    fallen=halfspace_relation([[0,0,-2]],region())
    assert inside['contained'] and not edge['contained'] and not fallen['contained']
    assert edge['maximum_outside_distance_m']==pytest.approx(.1)


def test_support_gap_and_com_depend_on_geometry():
    plane={'normal':[0,0,1],'offset_m':0}
    patch=region()[:4]
    a=support_plane_relation([[0,0,0],[.2,.2,.1]],plane,[.1,.1,.05],patch)
    b=support_plane_relation([[0,0,-.01],[.2,.2,.1]],plane,[2,0,.05],patch)
    assert a['minimum_signed_gap_m']==0 and a['com_inside_support_patch']
    assert b['plane_penetration_m']==.01 and not b['com_inside_support_patch']
    assert a['physical_support_verified'] is None


def test_invalid_planes_rejected():
    with pytest.raises(ValueError):halfspace_relation([[0,0,0]],[{'normal':[0,0,2],'offset_m':1}])
