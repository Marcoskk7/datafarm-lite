"""Geometry relations over recorded complete vertices and explicit task-owned planes.

Convex receptacle regions are intersections of halfspaces n.x <= offset.
This never infers a cavity from the solid cabinet's AABB or a root position.
"""
import math


def halfspace_relation(vertices, planes):
    if not isinstance(vertices,list) or not vertices or not isinstance(planes,list) or not planes:
        raise ValueError('nonempty complete boundary vertices and region planes required')
    for vertex in vertices:
        if len(vertex)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in vertex):
            raise ValueError('finite 3D boundary vertices required')
    margins=[]
    for plane in planes:
        normal,offset=plane['normal'],plane['offset_m']
        if len(normal)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in normal):
            raise ValueError('finite plane normal required')
        norm=math.sqrt(sum(x*x for x in normal))
        if abs(norm-1)>1e-8 or type(offset) not in (int,float) or not math.isfinite(offset):
            raise ValueError('unit plane normals and finite metre offsets required')
        margins.append(min(offset-sum(n*x for n,x in zip(normal,v)) for v in vertices))
    return {'contained':all(m>=0 for m in margins),'minimum_boundary_clearance_m':min(margins),
            'maximum_outside_distance_m':max(0,-min(margins)),
            'plane_clearances_m':margins,'vertex_count':len(vertices),
            'semantics':'entire recorded vertex boundary in convex halfspace region'}


def support_plane_relation(vertices, plane, centre_of_mass, support_region_planes):
    """Signed full-boundary gap, plus COM projection inside a finite support patch.

    Geometric support is not proof of a force-bearing/stable physical contact.
    Contact and velocity evidence must be judged separately.
    """
    halfspace_relation(vertices,[plane])  # shared finite/unit validation
    halfspace_relation([centre_of_mass],support_region_planes)
    n,offset=plane['normal'],plane['offset_m']
    signed=[sum(a*b for a,b in zip(n,v))-offset for v in vertices]
    distance=sum(a*b for a,b in zip(n,centre_of_mass))-offset
    projected=[c-distance*a for c,a in zip(centre_of_mass,n)]
    return {'minimum_signed_gap_m':min(signed),'maximum_signed_gap_m':max(signed),
            'plane_penetration_m':max(0,-min(signed)),
            'com_projection_m':projected,
            'com_inside_support_patch':halfspace_relation([projected],support_region_planes)['contained'],
            'physical_support_verified':None}
