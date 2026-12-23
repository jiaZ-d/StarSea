"""Bake the creature meshes for the game.

Run headless:
  blender --background --factory-startup \
      --python blender/beasts.py -- [mesh ...]

Builds 鹿, 狼, 灵体, 栖鸟 and 飞鸟 from round primitives with smooth shading,
skins every vertex to the two nearest bones of the game's rig (the same bone
indices the pose code drives) and writes blender/fauna/<mesh>.npz with
verts (V,14) [position, normal, colour, bone0, weight0, bone1, weight1,
finish], faces (T,3) and the rig tables. Finish tags: 0 fur, 1 eye,
2 keratin, 3 spectral glow.
"""
from pathlib import Path
from math import tau
import sys
import types

import numpy as np
import bpy
import bmesh

HERE = Path(__file__).resolve().parent
DESKTOP = HERE.parent / 'desktop'
OUT = HERE / 'fauna'

# The game venv is not visible to Blender; stub the one constant fauna reads.
stub = types.ModuleType('simulation')
stub.UNIT = 72
stub.TILE = 24
sys.modules['simulation'] = stub
sys.path.insert(0, str(DESKTOP))
import importlib
importlib.invalidate_caches()
assert (DESKTOP / 'fauna.py').exists(), f'missing {DESKTOP}'
import fauna

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

FUR, EYE, KERATIN, GLOW = 0., 1., 2., 3.


def smooth(obj, angle=50.):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()
    bpy.ops.object.shade_smooth_by_angle(angle=angle)


def tag(obj, finish):
    layer = obj.data.attributes.new('part', 'FLOAT', 'POINT')
    layer.data.foreach_set('value', np.zeros(len(obj.data.vertices)) + finish)
    return obj


def sphere(loc, rx, ry, rz, finish=FUR, seg=24, ring=14):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=ring, radius=1., location=loc)
    obj = bpy.context.active_object
    obj.scale = (rx, ry, rz)
    bpy.ops.object.transform_apply(scale=True)
    smooth(obj)
    return tag(obj, finish)


def tube(points, wide, tall, sides=24, finish=FUR, taper=.62):
    """A rounded beam along a path; each ring keeps its tall axis upright.

    The ends close over a short cone so limbs melt into the joints they meet.
    """
    path = np.asarray(points, 'f')
    k = len(path)
    wide = np.broadcast_to(np.asarray(wide, 'f'), (k,))
    tall = np.broadcast_to(np.asarray(tall, 'f'), (k,))
    tangent = np.empty_like(path)
    tangent[1:-1] = path[2:] - path[:-2]
    tangent[0] = path[1] - path[0]
    tangent[-1] = path[-1] - path[-2]
    tangent /= np.maximum(1e-9, np.linalg.norm(tangent, axis=1))[:, None]
    ref = np.array([0., 0., 1.])
    up = ref - tangent * (tangent @ ref)[:, None]
    weak = np.linalg.norm(up, axis=1) < 1e-3
    if weak.any():
        other = np.array([1., 0., 0.]) if abs(ref[0]) < .9 else np.array([0., 1., 0.])
        up[weak] = other - tangent[weak] * (tangent[weak] @ other)[:, None]
    up /= np.maximum(1e-9, np.linalg.norm(up, axis=1))[:, None]
    side = np.cross(up, tangent)
    theta = np.arange(sides) * tau / sides
    ring = path[:, None, :] + side[:, None, :] * (wide[:, None] * np.cos(theta))[..., None] \
        + up[:, None, :] * (tall[:, None] * np.sin(theta))[..., None]
    bm = bmesh.new()
    rows = []
    for i in range(k):
        rows.append([bm.verts.new(ring[i, j]) for j in range(sides)])
    bm.verts.ensure_lookup_table()
    for i in range(k - 1):
        for j in range(sides):
            a, b = rows[i][j], rows[i][(j + 1) % sides]
            c, d = rows[i + 1][(j + 1) % sides], rows[i + 1][j]
            bm.faces.new((a, b, c, d))
    for end, direction in ((0, -1.), (k - 1, 1.)):
        if max(wide[end], tall[end]) < .012:
            continue
        r = min(wide[end], tall[end]) / max(wide[end], tall[end]) * max(wide[end], tall[end])
        tip = bm.verts.new(path[end] + tangent[end] * direction * taper * r)
        for j in range(sides):
            a, b = rows[end][j], rows[end][(j + 1) % sides]
            bm.faces.new((tip, b, a) if end == 0 else (tip, a, b))
    mesh = bpy.data.meshes.new('tube')
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new('tube', mesh)
    scene.collection.objects.link(obj)
    smooth(obj)
    return tag(obj, finish)


def join(parts):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    obj = bpy.context.active_object
    obj.name = 'beast'
    return obj


# ---------------------------------------------------------------- creatures
def quad(name):
    """Deer, wolf and the spectral stag, from their shared shape description."""
    d = fauna.SHAPES[name]
    glow = GLOW if name == fauna.GHOST else KERATIN
    ivory = (1., 1., .92) if name == fauna.GHOST else (.95, .88, .70)
    dark = (.45, 1., .9) if name == fauna.GHOST else (.14, .12, .11)
    parts = []
    spine = [(x, 0, z) for x, z, _, _ in d['body']]
    parts.append(tube(spine, [w for _, _, w, _ in d['body']], [h for _, _, _, h in d['body']], sides=30))
    parts.append(sphere(spine[1], d['body'][1][2] * 1.02, d['body'][1][2] * 1.02, d['body'][1][3] * 1.02))
    parts.append(sphere(spine[-2], d['body'][-2][2] * 1.02, d['body'][-2][2] * 1.02, d['body'][-2][3] * 1.02))
    parts.append(tube(d['neck'], d['neckWide'], d['neckTall'], sides=20))
    parts.append(sphere(d['neck'][0], d['neckWide'][0] * 1.3, d['neckWide'][0] * 1.3, d['neckTall'][0] * 1.3))
    parts.append(tube(d['head'], d['headWide'], d['headTall'], sides=20))
    parts.append(sphere((d['head'][1][0], 0, d['head'][1][2]), d['headWide'][1] * 1.06, d['headWide'][1] * 1.06, d['headTall'][1] * 1.06))
    parts.append(sphere(d['nose'], .031, .042, .036, KERATIN))
    for side in (1, -1):
        parts.append(sphere((d['eye'][0], side * d['eye'][1], d['eye'][2]), .027, .027, .027, EYE))
        parts.append(tube([(x, side * y, z) for x, y, z in d['ears']], d['earWide'], d['earTall'], sides=8))
    legs = [d['front'], fauna.mirrored(d['front']), d['back'], fauna.mirrored(d['back'])]
    for leg in legs:
        hip, knee, ankle = (np.asarray(p, 'f') for p in leg)
        top = hip + (np.asarray(spine[6] if hip[0] > 0 else spine[2], 'f') - hip) * .30
        parts.append(tube([top, (top + knee) / 2, knee], [d['legWide'][0] * 1.06, d['legWide'][0] * .95, d['legWide'][0] * .8],
                          [d['legWide'][0] * 1.22, d['legWide'][0], d['legWide'][0] * .8], sides=16))
        parts.append(sphere(knee, d['legWide'][0] * .68, d['legWide'][0] * .68, d['legWide'][0] * .68))
        parts.append(tube([knee, (knee + ankle) / 2, ankle], [d['legWide'][1] * 1.15] * 3,
                          [d['legWide'][1] * 1.3, d['legWide'][1] * 1.08, d['legWide'][1]], sides=14))
        parts.append(sphere(ankle, d['legWide'][1] * .82, d['legWide'][1] * .82, d['legWide'][1] * .82))
        parts.append(tube([ankle, ankle + np.array([.012, 0, -ankle[2] * .5]), (ankle[0] + .024, ankle[1], 0.)],
                          [d['legWide'][1] * .85] * 3, [d['legWide'][1] * 1.05] * 3, sides=12, finish=glow))
    tail = d['tail']
    split = len(tail) // 2
    parts.append(tube(tail[:split + 1], d['tailWide'][:split + 1], d['tailTall'][:split + 1], sides=12))
    if len(tail) > 3:
        parts.append(tube(tail[split:], d['tailWide'][split:], d['tailTall'][split:], sides=12))
    if d['antler']:
        scale = d['antlerScale']
        for side in (1, -1):
            base = (d['antler'][0], side * .012, d['antler'][2])
            def path(points, base=base, side=side, scale=scale):
                return [(base[0] + a * scale, base[1] + side * b * scale, base[2] + c * scale) for a, b, c in points]
            parts.append(tube(path([(0, 0, 0), (-.035, .055, .11), (-.07, .105, .23), (-.09, .145, .35), (-.08, .17, .46)]),
                              (.027, .022, .017, .012, .004), (.027, .022, .017, .012, .004), sides=10, finish=glow))
            for tine in (((-.02, .03, .07), (.065, .075, .17), (.115, .09, .23)),
                         ((-.053, .08, .175), (.01, .135, .29), (.04, .155, .365)),
                         ((-.08, .125, .29), (-.045, .17, .40), (-.025, .18, .475))):
                parts.append(tube(path(tine), (.017, .01, .003), (.017, .01, .003), sides=8, finish=glow))
    if name == fauna.GHOST:
        for base, start, side in ((19, (.30, .09, d['body'][5][1] + .2), 1),
                                  (22, (.30, -.09, d['body'][5][1] + .2), -1),
                                  (25, tail[-1], 1)):
            points = fauna.ribbon(start, side)
            for level in range(3):
                a, b = np.asarray(points[level], 'f'), np.asarray(points[level + 1], 'f')
                parts.append(tube([a, (a + b) / 2, b], [.034, .026, .016], [.005, .004, .003],
                                  sides=8, finish=GLOW))
    return name, parts, ivory, dark


def crane(name):
    perched = name == '栖鸟'
    white, black = np.array((.95, .94, .90)), np.array((.12, .11, .10))
    red, bill = np.array((.82, .16, .10)), np.array((.46, .45, .38))
    z0 = .74 if perched else 0.
    parts = []
    body = [(-.52, .005, .03, .04), (-.38, .02, .085, .095), (-.18, .03, .125, .125),
            (.05, .03, .13, .13), (.25, .03, .11, .115), (.38, .04, .065, .075)]
    parts.append(tube([(x, 0, z + z0) for x, z, _, _ in body], [b[2] for b in body],
                      [b[3] for b in body], sides=24))
    parts.append(sphere((.05, 0, z0 + .03), .135, .135, .135))
    if perched:
        for side in (1, -1):
            wing = [(.16, .105, .075), (-.06, .145, .085), (-.30, .135, .06), (-.50, .085, .02)]
            parts.append(tube([(x, side * y, z + z0) for x, y, z in wing], [.095, .12, .10, .03],
                              [.022, .024, .018, .005], sides=12, finish=KERATIN))
        for side in (1, -1):
            hip = np.array((-.14, side * .055, z0 - .10))
            knee = np.array((-.09, side * .055, z0 * .55))
            ankle = np.array((-.055, side * .055, .105))
            parts.append(tube([hip, (hip + knee) / 2, knee], [.026, .022, .018], [.026, .022, .018],
                              sides=10, finish=KERATIN))
            parts.append(tube([knee, (knee + ankle) / 2, ankle], [.016, .013, .011], [.016, .013, .011],
                              sides=10, finish=KERATIN))
            for out, fwd in ((.045, .10), (-.045, .08), (0, .05)):
                tip = np.array((ankle[0] + fwd, ankle[1] + side * out, .012))
                parts.append(tube([ankle + np.array([0, 0, -.02]), (ankle + tip) / 2, tip],
                                  [.011, .008, .004], [.011, .008, .004], sides=8, finish=KERATIN))
        parts.append(tube([(.28, 0, z0 + .05), (.36, 0, z0 - .02), (.44, 0, z0 - .06), (.52, 0, z0), (.58, 0, z0 + .14)],
                          (.06, .05, .045, .042, .04), (.06, .05, .045, .042, .04), sides=16, finish=KERATIN))
        parts.append(tube([(.52, 0, z0), (.58, 0, z0 + .14), (.64, 0, z0 + .36), (.70, 0, z0 + .60), (.76, 0, z0 + .82), (.80, 0, z0 + .94)],
                          (.042, .04, .038, .038, .042, .046), (.042, .04, .038, .038, .042, .046), sides=16, finish=KERATIN))
        parts.append(sphere((.90, 0, z0 + .97), .05, .05, .06))
        parts.append(sphere((.87, 0, z0 + 1.043), .028, .042, .014))
        parts.append(tube([(.97, 0, z0 + .968), (1.17, 0, z0 + .948), (1.36, 0, z0 + .918)],
                          (.028, .017, .004), (.028, .017, .004), sides=10, finish=KERATIN))
        for side in (1, -1):
            parts.append(sphere((.925, side * .068, z0 + .987), .011, .011, .011, EYE))
        parts.append(tube([(-.46, 0, z0 + .02), (-.72, 0, z0 - .01), (-.95, 0, z0 - .05)],
                          (.075, .05, .012), (.02, .014, .004), sides=10, finish=KERATIN))
    else:
        for side, base in ((1, 1), (-1, 4)):
            inner = [(.02, .09, .05), (0, .35, .07), (-.04, .62, .075)]
            outer = [(-.04, .62, .075), (-.07, .92, .07), (-.10, 1.20, .065)]
            parts.append(tube([(x, side * y, z) for x, y, z in inner], [.27, .25, .23], [.014] * 3, sides=14))
            parts.append(tube([(x, side * y, z) for x, y, z in outer], [.23, .21, .17], [.012] * 3, sides=14))
            for f in range(8):
                a = np.array((-.13 - .028 * f, side * (1.17 + .05 * f), .062))
                b = np.array((-.74 + .026 * f, side * (1.40 + .072 * f), .05))
                parts.append(tube([a, (a + b) / 2, b], [.042, .038, .01], [.006] * 3, sides=8, finish=KERATIN))
        for side in (1, -1):
            a = np.array((-.16, side * .05, -.09))
            then = np.array((-.98, side * .05, -.125))
            parts.append(tube([a, (a[0] - .29, a[1], -.115), (then[0] - .18, then[1], -.125), then],
                              [.021, .017, .013, .011], [.021, .017, .013, .011], sides=10, finish=KERATIN))
            parts.append(tube([then, (then[0] - .15, then[1], -.135)], [.012, .05], [.006, .003], sides=8, finish=KERATIN))
        parts.append(tube([(.30, 0, .07), (.48, 0, .12), (.68, 0, .17), (.86, 0, .21), (1.00, 0, .235)],
                          (.062, .05, .045, .043, .046), (.062, .05, .045, .043, .046), sides=16, finish=KERATIN))
        parts.append(sphere((1.07, 0, .245), .05, .05, .055))
        parts.append(sphere((1.04, 0, .318), .026, .04, .014))
        parts.append(tube([(1.14, 0, .243), (1.34, 0, .238), (1.53, 0, .232)],
                          (.028, .017, .004), (.028, .017, .004), sides=10, finish=KERATIN))
        for side in (1, -1):
            parts.append(sphere((1.095, side * .068, .262), .011, .011, .011, EYE))
        parts.append(tube([(-.46, 0, .02), (-.72, 0, 0.), (-.96, 0, -.035)],
                          (.075, .05, .012), (.02, .014, .004), sides=10, finish=KERATIN))
    return name, parts, (white, black, red, bill), ()


# ------------------------------------------------------- skinning & export
def bake(name):
    name, parts, extra, dark = quad(name) if name in fauna.SHAPES else crane(name)
    obj = join(parts)
    mesh = obj.data
    bpy.context.view_layer.update()
    count = len(mesh.vertices)
    verts = np.empty((count, 3), 'f')
    mesh.vertices.foreach_get('co', verts.ravel())
    normals = np.empty((count, 3), 'f')
    mesh.vertices.foreach_get('normal', normals.ravel())
    finish = np.empty(count, 'f')
    mesh.attributes['part'].data.foreach_get('value', finish)
    mesh.calc_loop_triangles()
    faces = np.array([list(t.vertices) for t in mesh.loop_triangles], 'i4')

    pivot, axis = fauna.rig(name)
    # Two nearest bones own every vertex; the body bone anchors the torso.
    kids = {b: [c for c in range(fauna.BONES) if axis[c, 3] == b] for b in range(fauna.BONES)}
    end = pivot.copy()
    length = np.zeros(fauna.BONES, 'f')
    for b in range(fauna.BONES):
        if kids[b]:
            length[b] = max(np.linalg.norm(pivot[c] - pivot[b]) for c in kids[b])
        elif b == 0:
            length[b] = .55
        else:
            length[b] = .22
        end[b] = pivot[b] + axis[b, :3] * length[b]
    if name in fauna.SHAPES:
        length[14] = max(length[14], .42)   # the head bone reaches up its antlers
    reach = length * 1.5 + .18
    reach[0] = 1.15
    real = np.zeros(fauna.BONES, bool)
    real[0] = True
    for b in range(1, fauna.BONES):
        real[b] = np.linalg.norm(pivot[b]) > 1e-5 or np.linalg.norm(axis[b, :3]) > 1e-5
    score = np.empty((count, fauna.BONES), 'f')
    for b in range(fauna.BONES):
        if not real[b]:
            score[:, b] = 0.
            continue
        p, e = pivot[b], end[b]
        ab = e - p
        t = np.clip(((verts - p) @ ab) / max(1e-9, ab @ ab), 0, 1)
        dist = np.linalg.norm(verts - (p + t[:, None] * ab), axis=1)
        score[:, b] = np.where(dist < reach[b], 1. / np.maximum(dist, .045) ** 4, 0.)
    best = np.argsort(-score, axis=1)[:, :2]
    s0 = np.take_along_axis(score, best[:, :1], axis=1)[:, 0]
    s1 = np.take_along_axis(score, best[:, 1:], axis=1)[:, 0]
    any_bone = s0 > 0
    w1 = np.where(any_bone, s1 / np.maximum(s0 + s1, 1e-9), 0.)
    w0 = np.where(any_bone, 1. - w1, 1.)
    b0 = best[:, 0].astype('f')
    b1 = np.where(any_bone, best[:, 1], 0.).astype('f')
    b1[best[:, 1] == best[:, 0]] = 0
    w1[b1 == 0] = 0
    # Vertices past every bone's reach (antler tips, trail ends) follow the
    # nearest bone outright instead of freezing to the body.
    orphan = ~any_bone
    if orphan.any():
        score2 = np.where(real[None, :], 1. / np.maximum(np.linalg.norm(verts[:, None, :] - pivot[None, :, :], axis=2), .03), 0.)
        b0[orphan] = np.argmax(score2[orphan], axis=1)
        w0[orphan] = 1.
        w1[orphan] = 0.
        b1[orphan] = 0.

    colour = paint(name, extra, verts, normals, finish)
    table = np.concatenate((verts, normals, colour,
                            np.stack((b0, w0, b1, w1, finish), axis=1)), axis=1).astype('f4')
    OUT.mkdir(exist_ok=True)
    np.savez_compressed(OUT / f'{name}.npz', verts=table, faces=faces,
                        pivot=pivot.astype('f4'), axis=axis.astype('f4'))
    print(f'{name}: {count} verts, {len(faces)} tris -> {OUT/name}.npz', flush=True)


def paint(name, extra, verts, normals, finish):
    """Colour per vertex: the finish tags pick the non-fur tones."""
    out = np.empty((len(verts), 3), 'f')
    if name in ('栖鸟', '飞鸟'):
        white, black, red, bill = extra
        out[:] = white
        crown_at = np.array((.87, 0, .74 + 1.043)) if name == '栖鸟' else np.array((1.04, 0, .318))
        folded = np.abs(verts[:, 1])
        crown = np.linalg.norm(np.stack((verts[:, 0] - crown_at[0], folded, verts[:, 2] - crown_at[2]), axis=1), axis=1) < .04
        billish = np.zeros(len(verts), bool)
        for p in ((1.36, 0, .918), (1.53, 0, .232)):
            billish |= np.linalg.norm(verts - np.array(p), axis=1) < .18
        out[finish == KERATIN] = black
        out[billish] = bill
        out[crown] = red
        out[finish == EYE] = (.05, .05, .05)
        return out
    if name == '狼':
        back, flank, belly = (.30, .33, .39), (.52, .55, .60), (.87, .86, .83)
        ivory, dark = (.22, .20, .19), (.12, .11, .10)
    elif name == '灵体':
        back, flank, belly = (.16, .72, .60), (.46, 1., .84), (.9, 1., .94)
        ivory, dark = (.62, 1., .9), (.2, .9, .7)
    else:
        back, flank, belly = (.62, .32, .12), (.80, .46, .20), (.94, .84, .64)
        ivory, dark = (.95, .88, .70), (.14, .12, .11)
    nz = np.clip(normals[:, 2], -1, 1)
    low = np.clip((nz + .55) / .9, 0, 1)[:, None]
    high = np.clip((nz - .1) / .75, 0, 1)[:, None]
    back, flank, belly = (np.asarray(c, 'f') for c in (back, flank, belly))
    out[:] = belly + (flank - belly) * (low * low * (3 - 2 * low)) + (back - flank) * (high * high * (3 - 2 * high))
    out[finish >= KERATIN] = ivory
    out[finish == EYE] = dark
    return out


def main():
    wanted = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    for name in fauna.MESHES:
        if wanted and name not in wanted:
            continue
        bake(name)


main()
