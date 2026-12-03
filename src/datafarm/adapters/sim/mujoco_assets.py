"""Portable MuJoCo asset conversion. Import USD only at asset preparation time."""
from __future__ import annotations

import math
from pathlib import Path
from shutil import copyfile
import xml.etree.ElementTree as ET
from importlib.metadata import PackageNotFoundError, version

from datafarm.kernel.io import sha256_file


def values(items):
    return ' '.join(f'{float(value):.15g}' for value in items)


def member(root, path):
    candidate = (root / path).resolve(strict=True)
    if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
        raise ValueError(f'asset dependency escapes its bundle: {path}')
    return candidate


def write_model(xml, work):
    ET.indent(xml)
    ET.ElementTree(xml).write(work / 'model.xml', encoding='utf-8')


def robot_meshes(source, package):
    root = ET.parse(source).getroot()
    files = set(member(package, source.parent / mesh.attrib['filename']) for mesh in root.findall('.//mesh'))
    return {path.relative_to(package.resolve()).as_posix(): sha256_file(path) for path in sorted(files)}


def package_mjcf(root, entry, inventory, work):
    """Copy an authored MJCF with its inventoried local dependencies."""
    for name in inventory:
        source = member(root, name)
        local = Path(name)
        if local.is_absolute() or '..' in local.parts or local.name == 'manifest.json':
            raise ValueError(f'non-portable MJCF member: {name}')
        target = work / local
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(source, target)
        if source.suffix.lower() == '.xml':
            document = ET.parse(source).getroot()
            for element in document.iter():
                for key in ('file', 'meshdir', 'texturedir', 'assetdir'):
                    value = element.get(key)
                    if value and (Path(value).is_absolute() or ':' in value or '..' in Path(value).parts):
                        raise ValueError(f'{name}: MJCF dependency path is not portable')
    if entry != 'model.xml':
        if Path(entry).parent != Path('.') or (work / 'model.xml').exists():
            raise ValueError('native MJCF entry must be unambiguous and at the asset root')
        (work / entry).rename(work / 'model.xml')
    return {'route': 'mjcf', 'source_label': 'authored'}


def usd_import_probe(path):
    import mujoco

    try:
        version('mujoco-usd')
    except PackageNotFoundError:
        return {'status': 'unavailable', 'reason': 'mujoco-usd decoder is not installed'}
    model = ET.Element('mujoco')
    ET.SubElement(ET.SubElement(model, 'asset'), 'model', name='source', file=path.resolve().as_posix(),
                  content_type='text/usd')
    ET.SubElement(ET.SubElement(model, 'worldbody'), 'attach', model='source', prefix='source_')
    try:
        result = mujoco.MjModel.from_xml_string(ET.tostring(model, encoding='unicode'))
    except ValueError as error:
        return {'status': 'failed', 'reason': str(error)}
    return {'status': 'compiled', 'geoms': result.ngeom, 'joints': result.njnt}


def convert_robot(source, package, work, recipe):
    import mujoco
    from datafarm.simulation.robot_binding import discover_urdf
    from datafarm.simulation.robot_semantics import file_mesh_resolver

    descriptor = discover_urdf(source.read_bytes(), mesh_resolver=file_mesh_resolver(source, package))
    root = ET.parse(source).getroot()
    settings = root.find('mujoco')
    if settings is None:
        settings = ET.SubElement(root, 'mujoco')
    compiler = settings.find('compiler')
    if compiler is None:
        compiler = ET.SubElement(settings, 'compiler')
    if compiler.get('meshdir'):
        raise ValueError('URDF meshdir needs explicit dependency normalization')
    for mesh in root.findall('.//mesh'):
        path = member(package, source.parent / mesh.attrib['filename'])
        relative = f"mesh-{sha256_file(path)}{path.suffix.lower()}"
        copyfile(path, work / relative)
        mesh.set('filename', relative)
    compiler.attrib.update(fusestatic='false', discardvisual='false', strippath='false', balanceinertia='false')
    urdf = work / 'input.urdf'
    ET.ElementTree(root).write(urdf, encoding='utf-8')
    visual_fallback = None
    try:
        spec = mujoco.MjSpec.from_file(str(urdf))
        source_model = spec.compile()
    except ValueError as error:
        # Some shipped visual meshes are zero-volume. Preserve authored inertials
        # and collision meshes; report that the resulting package is physics-only.
        visual_fallback = str(error)
        compiler.set('discardvisual', 'true')
        ET.ElementTree(root).write(urdf, encoding='utf-8')
        spec = mujoco.MjSpec.from_file(str(urdf))
        source_model = spec.compile()
    xml = ET.fromstring(spec.to_xml())
    urdf.unlink()
    world = xml.find('worldbody')
    if not any(body.get('name') == descriptor['root_link'] for body in world.findall('body')):
        # MuJoCo merges a URDF root called world into its own world body.
        # Keep a separately named fixed root so scene composition can place it.
        children = list(world)
        for child in children:
            world.remove(child)
        ET.SubElement(world, 'body', name='asset_robot_root').extend(children)
    if recipe.get('exclude_body_pairs'):
        contact = ET.SubElement(xml, 'contact')
        names = {body.get('name') for body in xml.iter('body')}
        for first, second in recipe['exclude_body_pairs']:
            if first == second or first not in names or second not in names:
                raise ValueError('contact exclusion requires two distinct known robot links')
            ET.SubElement(contact, 'exclude', body1=first, body2=second)
    for name in recipe.get('visual_only_links', []):
        body = next((body for body in xml.iter('body') if body.get('name') == name), None)
        if body is None:
            raise ValueError(f'unknown visual-only link: {name}')
        for geom in body.findall('geom'):
            geom.attrib.update(contype='0', conaffinity='0')
    for name, friction in recipe.get('link_sliding_friction', {}).items():
        body = next((body for body in xml.iter('body') if body.get('name') == name), None)
        if body is None or not math.isfinite(friction) or friction < 0:
            raise ValueError(f'{name}: invalid robot link sliding friction recipe')
        colliders = [geom for geom in body.findall('geom') if geom.get('contype', '1') != '0']
        if not colliders:
            raise ValueError(f'{name}: no robot collision geometries for friction recipe')
        for geom in colliders:
            geom.set('friction', values([friction, 0, 0]))
    actuators = ET.SubElement(xml, 'actuator')
    equality = ET.SubElement(xml, 'equality')
    for joint in descriptor['joints']:
        name, mimic, limits = joint['name'], joint['mimic'], joint['limits']
        if limits is None:
            continue
        if mimic:
            ET.SubElement(equality, 'joint', name=f'couple_{name}', joint1=name, joint2=mimic['joint'],
                          polycoef=values([mimic['offset'], mimic['multiplier'], 0, 0, 0]),
                          **{key: values(value) for key, value in recipe.get('mimic_solver', {}).items()
                             if key in ('solref', 'solimp')})
            continue
        gains = recipe.get('actuators', {}).get(name)
        if gains is None:
            continue
        if limits['position'] is None:
            raise ValueError(f'{name}: bounded position drive requires position limits')
        effort = limits['effort']
        if effort <= 0 or not 0 < float(gains['kp']) or not 0 <= float(gains['kv']):
            raise ValueError(f'{name}: invalid position drive or URDF effort limit')
        ET.SubElement(actuators, 'position', name=f'drive_{name}', joint=name,
                      kp=str(gains['kp']), kv=str(gains['kv']),
                      ctrllimited='true', ctrlrange=values(limits['position']),
                      forcelimited='true', forcerange=values([-effort, effort]))
    for name in recipe.get('tcp_bodies', []):
        body = next((body for body in xml.iter('body') if body.get('name') == name), None)
        if body is None:
            raise ValueError(f'TCP body absent from imported robot: {name}')
        ET.SubElement(body, 'site', name=f'tcp_{name}', size='.001')
    write_model(xml, work)
    return {'route': 'urdf', 'source_label': 'authored', 'reference_model': source_model,
            'visual_fallback_reason': visual_fallback,
            'mimic_count': len(equality), 'driven_joints': list(recipe.get('actuators', {}))}


def derive_inertia(prim, props, prisms, cache, scale, schemas):
    """Integrate a single closed collider with a known total mass."""
    import numpy as np
    import trimesh
    from datafarm.adapters.sim import usd_assets as source

    UsdGeom, UsdPhysics = schemas
    eligible = [p for p in prisms if p.IsA(UsdGeom.Mesh) and p.HasAPI(UsdPhysics.CollisionAPI)
                and UsdPhysics.CollisionAPI(p).GetCollisionEnabledAttr().Get()
                and source._rigid_body_of(p, UsdPhysics) == prim]
    if len(eligible) != 1:
        return props
    collider = eligible[0]
    points, faces = source._triangles(UsdGeom.Mesh(collider))
    to_body = cache.GetLocalToWorldTransform(collider) * cache.GetLocalToWorldTransform(prim).GetInverse()
    points = source._apply(np.asarray(source._matrix(to_body)), points) * scale
    mesh = trimesh.Trimesh(vertices=points, faces=faces, process=True)
    if not mesh.is_volume:
        return props
    center = mesh.center_mass / scale
    if props['center_of_mass_m'] is not None and not np.allclose(props['center_of_mass_m'], center, atol=1e-6):
        return props
    tensor = mesh.moment_inertia * props['mass_kg'] / mesh.volume
    diagonal, axes = np.linalg.eigh(tensor)
    if np.linalg.det(axes) < 0:
        axes[:, -1] *= -1
    return {**props, 'center_of_mass_m': center.tolist(), 'diagonal_inertia_kg_m2': (diagonal / scale ** 2).tolist(),
            'principal_axes_xyzw': source.matrix_quat(axes), 'properties_source': 'uniform_single_closed_collider'}


def convert_usd(wrapper, body_kind, work, recipe):
    import numpy as np
    from datafarm.adapters.sim import usd_assets as source

    _, _, Usd, UsdGeom, UsdPhysics, UsdShade = source._pxr()
    stage = Usd.Stage.Open(str(wrapper))
    if not stage or not stage.GetDefaultPrim():
        raise ValueError('USD has no default prim')
    root = stage.GetDefaultPrim()
    if UsdGeom.GetStageUpAxis(stage) != UsdGeom.Tokens.z:
        raise ValueError('USD conversion currently requires Z-up source')
    cache = UsdGeom.XformCache()
    origin = cache.GetLocalToWorldTransform(root).GetInverse()
    scale = UsdGeom.GetStageMetersPerUnit(stage)
    kilograms = UsdPhysics.GetStageKilogramsPerUnit(stage)
    if not np.isfinite([scale, kilograms]).all() or min(scale, kilograms) <= 0:
        raise ValueError('invalid USD stage units')
    prims = list(Usd.PrimRange(root, Usd.TraverseInstanceProxies()))
    xml = ET.Element('mujoco')
    ET.SubElement(xml, 'compiler', angle='radian', fusestatic='false', inertiafromgeom='false')
    meshes = ET.SubElement(xml, 'asset')
    world = ET.SubElement(xml, 'worldbody')
    base = ET.SubElement(world, 'body', name='asset_root')
    if body_kind == 'rigid':
        ET.SubElement(base, 'freejoint', name='asset_free')
    bodies = [p for p in prims if p.HasAPI(UsdPhysics.RigidBodyAPI)]
    if body_kind == 'rigid' and len(bodies) != 1:
        raise ValueError('free rigid USD requires exactly one rigid body')
    transforms = {source.prim_ref(p.GetPath()): np.asarray(source._matrix(cache.GetLocalToWorldTransform(p) * origin))
                  for p in bodies}
    origins = {name: matrix[3, :3] * scale for name, matrix in transforms.items()}
    joints = []
    for prim in prims:
        if not prim.IsA(UsdPhysics.Joint):
            continue
        joint = source._joint(prim, stage, cache, origin, scale)
        for endpoint in ('parent', 'child'):
            name = joint[endpoint]
            if name is not None and name not in origins:
                target = stage.GetPrimAtPath('/' + name)
                if not target:
                    raise ValueError(f"{joint['name']}: unknown USD joint endpoint {name}")
                body = source._rigid_body_of(target, UsdPhysics)
                joint[endpoint] = source.prim_ref(body.GetPath()) if body else None
                if endpoint == 'child' and joint[endpoint] is None:
                    raise ValueError(f"{joint['name']}: joint child has no rigid body")
        if joint['type'] in ('prismatic', 'revolute'):
            linear = joint['type'] == 'prismatic'
            drive = UsdPhysics.DriveAPI.Get(prim, 'linear' if linear else 'angular')
            if drive:
                if drive.GetTypeAttr().Get() != 'force' or drive.GetStiffnessAttr().Get():
                    raise ValueError(f"{joint['name']}: driven USD joint needs a defined MuJoCo drive conversion")
                joint['damping'] = float(drive.GetDampingAttr().Get()) * kilograms * (1 if linear else scale ** 2 * 180 / np.pi)
        joints.append(joint)
    if body_kind == 'articulation' and (not joints or any(j['type'] not in ('fixed', 'prismatic', 'revolute') for j in joints)):
        raise ValueError('articulation needs supported fixed, slide or hinge joints')
    if body_kind != 'articulation' and any(j['type'] != 'fixed' for j in joints):
        raise ValueError('moving USD joints require an articulation')
    parents = {j['child']: j for j in joints if j['child'] is not None}
    if len(parents) != sum(j['child'] is not None for j in joints):
        raise ValueError('multiple joints drive one USD body')
    mapped = {}
    pending = list(origins) if body_kind == 'articulation' else []
    while pending:
        ready = [name for name in pending if parents.get(name, {}).get('parent') in (None, *mapped)]
        if not ready:
            raise ValueError('USD articulation has an unresolved joint topology')
        for name in ready:
            joint = parents.get(name, {})
            parent = joint.get('parent')
            node = ET.SubElement(mapped.get(parent, base), 'body', name=name,
                                 pos=values(origins[name] - origins.get(parent, np.zeros(3))))
            mapped[name] = node
            if joint.get('type') in ('prismatic', 'revolute'):
                limits = [joint['limits'][bound] for bound in ('lower', 'upper')]
                if not np.isfinite(limits).all() or limits[0] >= limits[1]:
                    raise ValueError(f"{joint['name']}: invalid joint limits")
                joint_recipe = recipe.get('joints', {}).get(joint['name'], {})
                damping = joint_recipe.get('damping', joint.get('damping', 0))
                if not np.isfinite(damping) or damping < 0:
                    raise ValueError(f"{joint['name']}: invalid damping")
                ET.SubElement(node, 'joint', name=joint['name'], type='slide' if joint['type'] == 'prismatic' else 'hinge',
                              pos=values(np.asarray(joint['anchor_m']) - origins[name]), axis=values(joint['axis']),
                              range=values(limits), damping=str(damping))
                joint['compiled_damping'] = float(damping)
            pending.remove(name)

    physical = []
    for prim in bodies:
        name = source.prim_ref(prim.GetPath())
        dynamic = body_kind == 'rigid' or mapped.get(name) is not None and mapped[name].find('joint') is not None
        if not dynamic and name not in mapped and len(bodies) != 1:
            continue
        node = mapped.get(name, base)
        props = source._mass_properties(prim, UsdPhysics)
        override = recipe.get('inertials', {}).get(name)
        if override is not None:
            props.update(mass_kg=override['mass_kg'] / kilograms,
                         center_of_mass_m=(np.asarray(override['center_of_mass_m']) / scale).tolist(),
                         diagonal_inertia_kg_m2=(np.asarray(override['diagonal_inertia_kg_m2']) / (kilograms * scale ** 2)).tolist(),
                         principal_axes_xyzw=override['principal_axes_xyzw'], properties_source='migration_recipe')
        if props['mass_kg'] and props['diagonal_inertia_kg_m2'] is None and recipe.get('derive_inertia') is True:
            props = derive_inertia(prim, props, prims, cache, scale, (UsdGeom, UsdPhysics))
        mass, diagonal = props['mass_kg'], props['diagonal_inertia_kg_m2']
        if not mass or mass <= 0 or diagonal is None or props['center_of_mass_m'] is None:
            if dynamic or override is not None:
                raise ValueError(f'{name}: body missing mass, inertia or center of mass')
            continue
        mass *= kilograms
        diagonal = np.asarray(diagonal) * kilograms * scale ** 2
        if not np.isfinite(mass) or np.min(diagonal) <= 0:
            raise ValueError(f'{name}: invalid dynamic mass or inertia')
        source.check_diagonal_inertia(diagonal, name)
        matrix = transforms[name]
        rotation = matrix[:3, :3].T
        if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5) or np.linalg.det(rotation) <= 0:
            raise ValueError(f'{name}: scaled or mirrored inertial frame needs an explicit conversion')
        local_axes = props['principal_axes_xyzw']
        if local_axes == [0., 0., 0., 0.] and override is None:
            if not UsdPhysics.MassAPI(prim).GetPrincipalAxesAttr().HasAuthoredValueOpinion():
                local_axes = None  # USD's unset principal-axes sentinel.
        axes = rotation @ source.quat_matrix(local_axes or [0, 0, 0, 1])
        center = rotation @ (np.asarray(props['center_of_mass_m']) * scale)
        if name not in mapped:
            center += origins[name]
        quat = source.matrix_quat(axes)
        ET.SubElement(node, 'inertial', mass=str(mass), pos=values(center),
                      quat=values([quat[3], *quat[:3]]), diaginertia=values(diagonal))
        physical.append({'body': node.get('name'), 'source': props['properties_source'], 'mass_kg': mass,
                         'center_of_mass_m': center.tolist(), 'inertia_diagonal': diagonal.tolist(),
                         'principal_axes_xyzw': quat})

    contacts, visual_count = [], 0
    for prim in prims:
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        collision = prim.HasAPI(UsdPhysics.CollisionAPI) and UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get()
        visual = mesh.ComputePurpose() not in ('guide', 'proxy') and mesh.ComputeVisibility() != 'invisible'
        if not collision and not visual:
            continue
        body = source._rigid_body_of(prim, UsdPhysics)
        key = source.prim_ref(body.GetPath()) if body else None
        node = mapped.get(key, base)
        points, faces = source._triangles(mesh)
        matrix = np.asarray(source._matrix(cache.GetLocalToWorldTransform(prim) * origin))
        vertices = source._apply(matrix, points) * scale - (origins[key] if key in mapped else 0)
        if (vertices.max(0) - vertices.min(0)).min() <= 1e-8:
            raise ValueError(f'{prim.GetPath()}: planar mesh needs explicit conversion')
        name = f'mesh_{len(meshes)}'
        ET.SubElement(meshes, 'mesh', name=name, vertex=values(vertices.flatten()),
                      face=' '.join(str(int(index)) for index in np.asarray(faces).flatten()))
        if visual:
            ET.SubElement(node, 'geom', type='mesh', mesh=name, contype='0', conaffinity='0', group='2')
            visual_count += 1
        if collision:
            approximation = UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr().Get()
            if approximation != 'convexHull':
                raise ValueError(f'{prim.GetPath()}: prepare a convex collision wrapper before conversion')
            path = source.prim_ref(prim.GetPath())
            material = source._material(prim, UsdShade, UsdPhysics) or {}
            mu = recipe.get('sliding_friction', {}).get(path, material.get('dynamic_friction'))
            if mu is None or not np.isfinite(mu) or mu < 0:
                raise ValueError(f'{path}: missing finite sliding friction candidate')
            contact = ET.SubElement(node, 'geom', name=f'collision_{name}', type='mesh', mesh=name,
                                    rgba='0 0 0 0', friction=values([mu, 0, 0]), condim='3')
            contacts.append({'geom': contact.get('name'), 'source': material, 'sliding_friction': float(mu)})
    if not contacts:
        raise ValueError('USD conversion produced no collision geometry')
    write_model(xml, work)
    return {'route': 'usd_convex', 'inertials': physical, 'contacts': contacts, 'visual_geoms': visual_count,
            'joint_parameters': [joint for joint in joints if 'compiled_damping' in joint]}
