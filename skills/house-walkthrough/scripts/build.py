"""layout.json -> website folder: a furnished 3D house with ray-traced light, plus the web viewer.

    blender -b -t 8 --factory-startup --python-exit-code 1 -P build.py -- layout.json site_dir [--bake full|draft|none]

Run fetch_assets.py once first. "none" skips the slow light bake, "draft" is a quick low-quality one.
"""
import json
import math
import os
import shutil
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector, noise

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fetch_assets import ASSETS  # noqa: E402
from layout import OUTDOOR, frame, on_line, stair_point, stair_rect, to_plan  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
if len(args) < 2:
    sys.exit(__doc__)
LAYOUT_FILE, SITE = args[0], os.path.abspath(args[1])
BAKE = args[args.index("--bake") + 1] if "--bake" in args else "full"
assert BAKE in ("full", "draft", "none"), "--bake must be full, draft or none"
with open(LAYOUT_FILE, encoding="utf-8") as fh:
    L = json.load(fh)
OUT = os.path.join(SITE, "assets")
os.makedirs(OUT, exist_ok=True)

H, SLAB = L["H"], L["slab"]
PW, PD = L["plot"]["width"], L["plot"]["depth"]
CX, CY = PW / 2, PD / 2
YARD = -0.45
log = lambda *a: print("HOUSE", *a, flush=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def P(x, y, z=0.0):
    """plan metres (y towards the street) to Blender"""
    return Vector((x - CX, CY - y, z))


# ---------------------------------------------------------------- materials
def image(asset, name, tint=(1.0, 1.0, 1.0), value=1.0, sat=1.0):
    path = os.path.join(ASSETS, asset, name)
    if not os.path.exists(path):
        sys.exit(f"missing {path}: run fetch_assets.py first")
    img = bpy.data.images.load(path)
    if name != "diffuse.jpg":
        img.colorspace_settings.name = "Non-Color"
        return img
    if (tint, value, sat) == ((1.0, 1.0, 1.0), 1.0, 1.0):
        return img
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    rgb = px.reshape(-1, 4)[:, :3]
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    rgb[:] = lum[:, None] + (rgb - lum[:, None]) * sat
    rgb *= (np.array(tint, np.float32) * value) ** (1 / 2.2)
    np.clip(rgb, 0, 1, out=rgb)
    out = bpy.data.images.new(f"{asset}_{len(bpy.data.images)}", w, h, alpha=False)
    out.pixels.foreach_set(px)
    out.file_format = "JPEG"
    out.pack()
    return out


REPEAT = {}


def mat(name, rgb=(0.8, 0.8, 0.8), rough=0.6, metal=0.0, emit=None, glass=False, tex=None, repeat=1.0, **tint):
    m = bpy.data.materials.new("w_" + name)
    m.use_nodes = True
    N, links = m.node_tree.nodes, m.node_tree.links
    b = N["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*emit[0], 1)
        b.inputs["Emission Strength"].default_value = emit[1]
        m["unbaked"] = 1
    if glass:
        b.inputs["Alpha"].default_value = 0.14
        m.surface_render_method = "BLENDED"
        m["unbaked"] = 1
    if tex:
        t = N.new("ShaderNodeTexImage")
        t.image = image(tex, "diffuse.jpg", **tint)
        links.new(t.outputs["Color"], b.inputs["Base Color"])
        n, nm = N.new("ShaderNodeTexImage"), N.new("ShaderNodeNormalMap")
        n.image = image(tex, "normal.jpg")
        nm.inputs["Strength"].default_value = 0.6
        links.new(n.outputs["Color"], nm.inputs["Color"])
        links.new(nm.outputs["Normal"], b.inputs["Normal"])
        REPEAT[m.name] = repeat
    return m


M = {
    "wall": mat("wall", (0.77, 0.69, 0.56), 0.85),
    "accent": mat("accent", (0.3, 0.37, 0.24), 0.85),
    "ceiling": mat("ceiling", (0.85, 0.83, 0.78), 0.9),
    "outer": mat("outer", (0.72, 0.64, 0.52), 0.9),
    "floor": mat("floor", tex="marble_01", repeat=1.6, rough=0.22, value=1.18, sat=0.35, tint=(1.0, 0.9, 0.76)),
    "bathfloor": mat("bathfloor", tex="granite_tile", repeat=0.9, rough=0.5),
    "tile": mat("tile", tex="long_white_tiles", repeat=2.4, rough=0.12, sat=0.15, value=1.05),
    "paving": mat("paving", tex="interlocking_concrete_pavers", repeat=1.5, rough=0.8),
    "grass": mat("grass", tex="leafy_grass", repeat=2.0, rough=0.95),
    "oak": mat("oak", tex="oak_veneer_01", repeat=1.2, rough=0.4),
    "walnut": mat("walnut", tex="black_walnut_veneer_01", repeat=1.2, rough=0.35),
    "boucle": mat("boucle", tex="rough_linen", repeat=0.4, rough=0.95, value=1.5, sat=0.25, tint=(1.0, 0.92, 0.8)),
    "linen": mat("linen", tex="rough_linen", repeat=0.6, rough=0.95, value=1.4, sat=0.3, tint=(1.0, 0.94, 0.84)),
    "taupe": mat("taupe", (0.3, 0.2, 0.12), 0.95),
    "teal": mat("teal", (0.03, 0.11, 0.12), 0.9),
    "rust": mat("rust", (0.32, 0.09, 0.035), 0.9),
    "rug": mat("rug", (0.4, 0.3, 0.21), 1.0),
    "cream": mat("cream", (0.72, 0.63, 0.5), 0.45),
    "drape": mat("drape", (0.74, 0.65, 0.5), 0.95),
    "granite": mat("granite", tex="granite_tile", repeat=1.0, rough=0.15, value=0.45),
    "tread": mat("tread", tex="marble_01", repeat=1.2, rough=0.2, value=0.85, sat=0.3, tint=(0.95, 0.85, 0.7)),
    "porcelain": mat("porcelain", (0.86, 0.87, 0.86), 0.08),
    "inside": mat("inside", (0.42, 0.45, 0.46), 0.12),
    "chrome": mat("chrome", (0.75, 0.76, 0.78), 0.12, 1.0),
    "steel": mat("steel", (0.55, 0.56, 0.58), 0.3, 1.0),
    "brass": mat("brass", (0.72, 0.5, 0.2), 0.25, 1.0),
    "black": mat("black", (0.012, 0.011, 0.01), 0.3),
    "frame": mat("frame", (0.03, 0.028, 0.026), 0.4, 0.4),
    "blue": mat("blue", (0.05, 0.16, 0.45), 0.35),
    "mirror": mat("mirror", (0.8, 0.82, 0.83), 0.03, 1.0),
    "glass": mat("glass", (0.8, 0.9, 0.92), 0.02, glass=True),
    "shade": mat("shade", (0.9, 0.8, 0.62), 0.8, emit=((1.0, 0.66, 0.36), 2.2)),
    "downlight": mat("downlight", (1.0, 0.9, 0.75), 0.5, emit=((1.0, 0.85, 0.65), 4.0)),
}
assert M["mirror"].name == "w_mirror"  # the viewer finds mirrors by this name

# ---------------------------------------------------------------- geometry
LEVEL = 0  # floor being built; sets height and light map
BASE = 0.0


def set_level(level):
    global LEVEL, BASE
    LEVEL, BASE = level, level * (H + SLAB)


def obj(name, bm, material, group="rooms"):
    """finish a mesh: UVs from its size in metres, link it, and say which light map it belongs to"""
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    uv = bm.loops.layers.uv.new("UVMap")
    scale = REPEAT.get(material.name)
    if scale:
        for f in bm.faces:
            n = f.normal
            axis = max(range(3), key=lambda i: abs(n[i]))
            a, b = [(1, 2), (0, 2), (0, 1)][axis]
            for loop in f.loops:
                loop[uv].uv = (loop.vert.co[a] / scale, loop.vert.co[b] / scale)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    if group and not material.get("unbaked"):
        o["group"] = group + ("2" if LEVEL and group != "outside" else "")
    return o


def solid(name, adds, material, cuts=(), group="shell"):
    """boxes (x0, x1, y0, y1, z0, z1) merged into one clean mesh without hidden or doubled faces"""
    boxes = [[round(v, 4) for v in b] for b in adds]
    holes = [[round(v, 4) for v in b] for b in cuts]
    if not boxes:
        return None
    axes = [sorted({b[2 * k + i] for b in boxes + holes for i in (0, 1)}) for k in range(3)]
    index = [{v: i for i, v in enumerate(a)} for a in axes]
    full = set()
    for group_, keep in ((boxes, True), (holes, False)):
        for b in group_:
            spans = [range(index[k][b[2 * k]], index[k][b[2 * k + 1]]) for k in range(3)]
            for i in spans[0]:
                for j in spans[1]:
                    for k in spans[2]:
                        full.add((i, j, k)) if keep else full.discard((i, j, k))
    bm = bmesh.new()
    verts = {}

    def vert(i, j, k):
        if (i, j, k) not in verts:
            verts[(i, j, k)] = bm.verts.new(P(axes[0][i], axes[1][j], axes[2][k]))
        return verts[(i, j, k)]

    for cell in full:
        for axis in range(3):
            for side in (0, 1):
                n = list(cell)
                n[axis] += 1 if side else -1
                if tuple(n) in full:
                    continue
                a, b = [k for k in range(3) if k != axis]
                corners = []
                for da, db in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    c = list(cell)
                    c[axis] += side
                    c[a] += da
                    c[b] += db
                    corners.append(vert(*c))
                face = bm.faces.new(corners)
                face.normal_update()
                out = [0.0, 0.0, 0.0]
                out[axis] = 1.0 if side else -1.0
                if axis == 1:
                    out[1] = -out[1]  # plan y points the other way in Blender
                if face.normal.dot(Vector(out)) < 0:
                    face.normal_flip()
    return obj(name, bm, material, group)


def box(name, x0, x1, y0, y1, z0, z1, material, bevel=0.0, group="rooms"):
    """plan rectangle, heights above this floor"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    size = Vector((abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)))
    centre = P((x0 + x1) / 2, (y0 + y1) / 2, BASE + (z0 + z1) / 2)
    for v in bm.verts:
        v.co = Vector([v.co[i] * size[i] for i in range(3)]) + centre
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.45), segments=2, affect="EDGES", profile=0.5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return obj(name, bm, material, group)


def pad(name, x0, x1, y0, y1, z0, z1, material, r=0.05, puff=0.02, crease=0.005, cuts=14):
    """an upholstered block: rounded edges, a swollen face and shallow creases"""
    half = Vector((abs(x1 - x0) / 2, abs(y1 - y0) / 2, (z1 - z0) / 2))
    centre = P((x0 + x1) / 2, (y0 + y1) / 2, BASE + (z0 + z1) / 2)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
    rr = min(r, min(half) * 0.95)
    for v in bm.verts:
        u = [math.copysign(1 - (1 - abs(c)) ** 1.6, c) for c in v.co]  # crowd the grid towards the edges
        p = Vector([u[i] * half[i] for i in range(3)])
        q = Vector([max(-h + rr, min(h - rr, c)) for c, h in zip(p, half)])
        n = p - q
        if n.length > 1e-9:
            n.normalize()
            p = q + n * rr
        else:
            n = Vector((0, 0, 1))
        fx, fy, fz = [1 - (p[i] / half[i]) ** 2 for i in range(3)]
        swell = puff * max(0.0, fx * fy * abs(n.z) + fy * fz * abs(n.x) + fx * fz * abs(n.y))
        wrinkle = noise.noise((p + centre) * 9.0) * crease
        v.co = p + n * (swell + wrinkle) + centre
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = obj(name, bm, material)
    for f in o.data.polygons:
        f.use_smooth = True
    return o


def cyl(name, x, y, z0, z1, r0, material, r1=None, sx=1.0, sy=1.0, verts=32, group="rooms"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r0, radius2=r0 if r1 is None else r1, depth=z1 - z0)
    centre = P(x, y, BASE + (z0 + z1) / 2)
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z)) + centre
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return obj(name, bm, material, group)


def ring(name, x, y, z, rx, ry, tube, material):
    bm = bmesh.new()
    n, m = 32, 8
    centre = P(x, y, BASE + z)
    rings = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c = Vector((math.cos(a) * rx, math.sin(a) * ry, 0))
        out = Vector((math.cos(a) / rx, math.sin(a) / ry, 0)).normalized()
        rings.append([bm.verts.new(centre + c + out * math.cos(t) * tube + Vector((0, 0, math.sin(t) * tube * 0.6)))
                      for t in (2 * math.pi * j / m for j in range(m))])
    for i in range(n):
        for j in range(m):
            bm.faces.new((rings[i][j], rings[(i + 1) % n][j], rings[(i + 1) % n][(j + 1) % m], rings[i][(j + 1) % m]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = obj(name, bm, material)
    for f in o.data.polygons:
        f.use_smooth = True
    return o


# ---------------------------------------------------------------- downloaded models, imported once and instanced
MODEL = {}


def model(asset, x, y, z=0.0, height=None, width=None, turn=0.0):
    if asset not in MODEL:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=os.path.join(ASSETS, asset, "model.gltf"))
        parts = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
        bpy.context.view_layer.update()
        meshes = []
        for o in parts:
            me = o.data.copy()
            me.transform(o.matrix_world)
            me.calc_loop_triangles()
            limit = 8000
            if len(me.loop_triangles) > limit:  # thin heavy meshes so phones keep up
                temp = bpy.data.objects.new("thin", me)
                scene.collection.objects.link(temp)
                mod = temp.modifiers.new("d", "DECIMATE")
                mod.ratio = limit / len(me.loop_triangles)
                deps = bpy.context.evaluated_depsgraph_get()
                me = bpy.data.meshes.new_from_object(temp.evaluated_get(deps))
                bpy.data.objects.remove(temp)
            meshes.append(me)
        for o in set(bpy.data.objects) - before:
            bpy.data.objects.remove(o)
        pts = [v.co for me in meshes for v in me.vertices]
        lo = Vector([min(p[i] for p in pts) for i in range(3)])
        hi = Vector([max(p[i] for p in pts) for i in range(3)])
        for me in meshes:
            me.transform(__import__("mathutils").Matrix.Translation((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)))
        MODEL[asset] = (meshes, hi - lo)
    meshes, size = MODEL[asset]
    k = height / size.z if height else width / max(size.x, size.y)
    for me in meshes:
        o = bpy.data.objects.new(asset, me)
        scene.collection.objects.link(o)
        o.location = P(x, y, BASE + z)
        o.scale = (k, k, k)
        o.rotation_euler.z = turn


# ---------------------------------------------------------------- the shell
rooms = L["rooms"]
ROOM = {(r["level"], r["id"]): r for r in rooms}
S = L["stair"]


def rect3(r, z0, z1):
    return (r[0], r[2], r[1], r[3], z0, z1)


def wall_boxes(level):
    base = level * (H + SLAB)
    full, low = [], []
    for w in L["walls"]:
        if w["level"] != level:
            continue
        h = w["t"] / 2
        r = on_line(w["axis"], w["pos"], w["a"] - h, w["b"] + h, h)
        if w["kind"] == "parapet":
            low.append(rect3(r, base, base + 1.0))
            continue
        full.append(rect3(r, base, base + H + SLAB))
        only = len(w["rooms"]) == 1 and level == L["levels"] - 1
        if only:  # the parapet round the roof
            low.append(rect3(on_line(w["axis"], w["pos"], w["a"] - h, w["b"] + h, h * 0.6), base + H + SLAB, base + H + SLAB + 0.6))
    cuts = [rect3(on_line(o["axis"], o["pos"], o["a"], o["b"], 0.15), base + o["sill"], base + o["head"])
            for o in L["openings"] if o["level"] == level]
    return full, low, cuts


def joinery(o):
    """door leaf and frame, or window frame, mullion and glass"""
    axis, pos, a, b, sill, head = o["axis"], o["pos"], o["a"], o["b"], o["sill"], o["head"]
    part = lambda name, u0, u1, z0, z1, m, half: box(name, *[on_line(axis, pos, u0, u1, half)[i] for i in (0, 2, 1, 3)],
                                                      z0, z1, m, group="shell")
    f = 0.05
    for u0, u1 in ((a, a + f), (b - f, b)):
        part("jamb", u0, u1, sill, head, M["frame"] if o["kind"] == "window" else M["walnut"], 0.11)
    part("head", a + f, b - f, head - f, head, M["frame"] if o["kind"] == "window" else M["walnut"], 0.11)
    if o["kind"] == "window":
        part("sill", a + f, b - f, sill, sill + f, M["frame"], 0.11)
        if b - a > 0.9:
            part("mullion", (a + b) / 2 - 0.02, (a + b) / 2 + 0.02, sill + f, head - f, M["frame"], 0.03)
        part("pane", a + f, b - f, sill + f, head - f, M["glass"], 0.004)
        return
    # the door stands open, flat against the wall face inside the first room it belongs to
    r = ROOM[(o["level"], o["rooms"][0])]
    towards = 1 if ((r["y0"] + r["y1"]) / 2 if axis == "x" else (r["x0"] + r["x1"]) / 2) > pos else -1
    width = min(b - a, 0.9)
    # hinge at the far end of the opening; the leaf swings back over the wall if there is wall to take it
    lo, hi = (r["x0"], r["x1"]) if axis == "x" else (r["y0"], r["y1"])
    start = b if hi - b >= width else a - width
    if start < lo - 0.01 or start + width > hi + 0.01:
        return  # nowhere to fold it: leave the opening clear
    face = pos + towards * 0.12
    u = (start, start + width)
    v = (face, face + towards * 0.035)
    r2 = [u[0], min(v), u[1], max(v)] if axis == "x" else [min(v), u[0], max(v), u[1]]
    box("leaf", r2[0], r2[2], r2[1], r2[3], 0.01, head - 0.02, M["walnut"], bevel=0.005)


def shell():
    for level in range(L["levels"]):
        set_level(level)
        mine = [r for r in rooms if r["level"] == level]
        full, low, cuts = wall_boxes(level)
        solid("walls", full, M["wall"], cuts)
        solid("parapet", low, M["outer"])
        floors = {"floor": [], "bathfloor": [], "paving": []}
        ceilings = []
        for r in mine:
            kind = "bathfloor" if r["type"] == "bathroom" else "paving" if r["type"] in OUTDOOR else "floor"
            area = [r["x0"], r["y0"], r["x1"], r["y1"]]
            clear = L["clear"][f"{level}:{r['id']}"]
            roof = clear
            if r["type"] == "stairs" and level > 0:
                area = stair_rect(S, -0.1, -0.1, S["start"], S["width"] + 0.1)  # the rest is the stair well
            if r["type"] == "stairs" and level < L["levels"] - 1:
                roof = stair_rect(S, 0, 0, S["start"], S["width"])
            if level == 0:
                floors[kind].append(rect3(area, YARD, 0.0))
            else:
                floors[kind].append(rect3(area, BASE - SLAB / 2, BASE))
            if r["type"] != "terrace":
                top = BASE + H + (SLAB / 2 if level < L["levels"] - 1 else SLAB)
                ceilings.append(rect3(roof, BASE + H, top))
        for kind, boxes in floors.items():
            solid("floor", boxes, M[kind])
        solid("ceiling", ceilings, M["ceiling"])
        for o in L["openings"]:
            if o["level"] == level:
                joinery(o)
        for r in mine:
            details(r)
    set_level(0)


def wall_of(r, side):
    """openings on one side of a room, as (u0, u1, sill, head) along that wall"""
    clear = L["clear"][f"{r['level']}:{r['id']}"]
    (ox, oy), U, _, length, _ = frame(clear, side)
    k = 0 if side in ("back", "front") else 1
    pos = {"back": r["y0"], "front": r["y1"], "left": r["x0"], "right": r["x1"]}[side]
    out = []
    for o in L["openings"]:
        if o["level"] == r["level"] and r["id"] in o["rooms"] and o["axis"] == ("x" if k == 0 else "y") and abs(o["pos"] - pos) < 0.02:
            u = sorted(((o["a"] - (ox, oy)[k]) * U[k], (o["b"] - (ox, oy)[k]) * U[k]))
            out.append((u[0], u[1], o["sill"], o["head"], o["kind"]))
    return out, length


def details(r):
    """what belongs to a room itself: wall tiles, pillars, curtains, lights, fan"""
    clear = L["clear"][f"{r['level']}:{r['id']}"]
    x0, y0, x1, y1 = clear
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    if r["type"] == "bathroom":  # tiles to 2.1 m on every wall, leaving the openings free
        boxes, holes = [], []
        for side in ("back", "front", "left", "right"):
            found, length = wall_of(r, side)
            q = to_plan(clear, side, 0, 0, length, 0.012)
            boxes.append(rect3(q, BASE, BASE + 2.1))
            for u0, u1, sill, head, _ in found:
                holes.append(rect3(to_plan(clear, side, u0, -0.05, u1, 0.06), BASE + sill, BASE + head))
        solid("tiles", boxes, M["tile"], holes, group="rooms")
    if r["type"] == "verandah":
        n = max(2, round((r["x1"] - r["x0"]) / 2.2) + 1)
        for i in range(n):
            px = r["x0"] + 0.12 + (r["x1"] - r["x0"] - 0.24) * i / (n - 1)
            box("pillar", px - 0.1, px + 0.1, r["y1"] - 0.22, r["y1"] - 0.02, 0, H, M["outer"], bevel=0.01, group="outside")
    if r["type"] in ("bedroom", "living", "dining"):
        for side in ("back", "front", "left", "right"):
            for u0, u1, sill, head, kind in wall_of(r, side)[0]:
                if kind == "window":
                    for a, b in ((u0 - 0.24, u0 + 0.02), (u1 - 0.02, u1 + 0.24)):
                        curtain(clear, side, max(0.02, a), min(frame(clear, side)[3] - 0.02, b), head + 0.25)
    if r["type"] in ("bedroom", "living") and min(x1 - x0, y1 - y0) > 2.4:
        model("ceiling_fan", mx, my, z=H - 0.42, width=1.2)
    if r["type"] not in OUTDOOR and r["type"] != "stairs":
        nx, ny = 2 if x1 - x0 > 2.2 else 1, 2 if y1 - y0 > 2.2 else 1
        for i in range(nx):
            for j in range(ny):
                px, py = x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny
                if not (nx == 1 and ny == 1) or r["type"] != "bedroom":
                    cyl("downlight", px, py, H - 0.012, H - 0.002, 0.06, M["downlight"], verts=16)


def curtain(clear, side, u0, u1, top):
    if u1 - u0 < 0.1:
        return
    bm = bmesh.new()
    n = 24
    rows = [[], []]
    for i in range(n + 1):
        u = u0 + (u1 - u0) * i / n
        v = 0.08 + 0.035 * math.sin(i * math.pi / 2)
        q = to_plan(clear, side, u, v, u, v)
        for k, z in enumerate((0.03, min(top, H - 0.05))):
            rows[k].append(bm.verts.new(P(q[0], q[1], BASE + z)))
    for i in range(n):
        bm.faces.new((rows[0][i], rows[0][i + 1], rows[1][i + 1], rows[1][i]))
    o = obj("curtain", bm, M["drape"])
    for f in o.data.polygons:
        f.use_smooth = True


def stairs():
    if not S:
        return
    w, mid, go, rise = S["width"], S["width"] / 2, S["go"], S["rise"]
    half = S["steps"] * rise
    def at(name, u0, v0, u1, v1, z0, z1, m, bevel=0.008):
        q = stair_rect(S, u0, v0, u1, v1)
        box(name, q[0], q[2], q[1], q[3], z0, z1, m, bevel=bevel, group="shell")
    set_level(0)
    for i in range(S["steps"] - 1):
        u, h = S["start"] + i * go, (i + 1) * rise
        at("step", u, 0.0, u + go + 0.03, mid - 0.03, max(0, h - rise - 0.12), h, M["tread"])
    at("landing", S["landing"], 0.0, S["length"], w, half - 0.16, half, M["tread"])
    for i in range(S["steps"] - 1):
        u, h = S["landing"] - (i + 1) * go, half + (i + 1) * rise
        at("step", u - 0.03, mid + 0.03, u + go, w, h - rise - 0.12, h, M["tread"])
    # glass guard between the two flights, following each slope
    for v, za, zb in ((mid - 0.02, rise, half), (mid + 0.02, 2 * half, half)):
        for name, lo, hi, thick, m in (("glassrail", 0.1, 0.85, 0.012, M["glass"]), ("handrail", 0.85, 0.92, 0.05, M["walnut"])):
            bm = bmesh.new()
            vs = []
            for t in (-thick / 2, thick / 2):
                for u, z in ((S["start"], za + lo), (S["landing"], zb + lo), (S["landing"], zb + hi), (S["start"], za + hi)):
                    q = stair_point(S, u, v + t)
                    vs.append(bm.verts.new(P(q[0], q[1], z)))
            for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
                bm.faces.new([vs[i] for i in f])
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            obj(name, bm, m, "rooms")
    set_level(1)
    at("guard", S["start"], 0.0, S["start"] + 0.02, mid, 0.05, 0.9, M["glass"], bevel=0)
    at("guardrail", S["start"] - 0.01, 0.0, S["start"] + 0.04, mid, 0.9, 0.96, M["walnut"])
    set_level(0)


# ---------------------------------------------------------------- furniture, built in the frame of its wall
class Local:
    """u along the wall, v out from it, z up"""

    def __init__(self, item):
        self.i = item
        self.clear = L["clear"][f"{item['level']}:{item['room']}"]
        self.u0, self.v0, self.w, self.d = item["u0"], item["v0"], item["w"], item["d"]

    def rect(self, u0, u1, v0, v1):
        return to_plan(self.clear, self.i["side"], self.u0 + u0, self.v0 + v0, self.u0 + u1, self.v0 + v1)

    def at(self, u, v):
        q = self.rect(u, u, v, v)
        return q[0], q[1]

    def box(self, name, u0, u1, v0, v1, z0, z1, m, bevel=0.008, group="rooms"):
        q = self.rect(u0, u1, v0, v1)
        return box(name, q[0], q[2], q[1], q[3], z0, z1, m, bevel=bevel, group=group)

    def pad(self, name, u0, u1, v0, v1, z0, z1, m, **kw):
        q = self.rect(u0, u1, v0, v1)
        return pad(name, q[0], q[2], q[1], q[3], z0, z1, m, **kw)

    def cyl(self, name, u, v, z0, z1, r, m, sx=1.0, sy=1.0, **kw):
        """sx stretches along the wall, sy out from it"""
        x, y = self.at(u, v)
        if self.i["side"] in ("left", "right"):
            sx, sy = sy, sx
        return cyl(name, x, y, z0, z1, r, m, sx=sx, sy=sy, **kw)

    def ring(self, name, u, v, z, ru, rv, tube, m):
        x, y = self.at(u, v)
        if self.i["side"] in ("left", "right"):
            ru, rv = rv, ru
        return ring(name, x, y, z, ru, rv, tube, m)


def legs(f, spots, top, m=None):
    for u, v in spots:
        f.cyl("leg", u, v, 0.0, top, 0.018, m or M["walnut"], r1=0.026, verts=12)


def lamp(f, u, v, z):
    f.cyl("lamp_foot", u, v, z, z + 0.02, 0.07, M["brass"])
    f.cyl("lamp_stem", u, v, z + 0.02, z + 0.26, 0.015, M["brass"])
    f.cyl("lamp_shade", u, v, z + 0.22, z + 0.42, 0.12, M["shade"], r1=0.085)
    light = bpy.data.lights.new("lamp", "POINT")
    light.energy, light.color, light.shadow_soft_size = 7, (1.0, 0.68, 0.4), 0.08
    o = bpy.data.objects.new("lamp", light)
    scene.collection.objects.link(o)
    x, y = f.at(u, v)
    o.location = P(x, y, BASE + z + 0.32)


def bed(f):
    w, d = f.w, f.d
    tables = 2 if w >= 2.1 else 1 if w >= 1.5 else 0
    bw = w - 0.5 * tables - (0.04 if tables else 0)
    u0 = (w - bw) / 2 if tables != 1 else 0.02
    u1 = u0 + bw
    f.box("accent", 0.0, w, 0.0, 0.012, 0.0, H, M["accent"], bevel=0, group="shell")
    f.pad("headboard", u0 - 0.04, u1 + 0.04, 0.012, 0.13, 0.25, 1.15, M["taupe"], r=0.05, puff=0.02)
    f.pad("frame", u0, u1, 0.12, d, 0.1, 0.3, M["oak"], r=0.015, puff=0.0, crease=0.0, cuts=4)
    legs(f, [(u, v) for u in (u0 + 0.07, u1 - 0.07) for v in (0.2, d - 0.08)], 0.1)
    f.pad("mattress", u0 + 0.02, u1 - 0.02, 0.13, d - 0.03, 0.3, 0.47, M["linen"], r=0.06, puff=0.006)
    f.pad("duvet", u0 - 0.03, u1 + 0.03, 0.65, d + 0.01, 0.33, 0.54, M["linen"], r=0.07, puff=0.02, cuts=22)
    f.pad("fold", u0 - 0.04, u1 + 0.04, 0.62, 0.86, 0.5, 0.57, M["boucle"], r=0.03, puff=0.01)
    f.pad("runner", u0 - 0.045, u1 + 0.045, d - 0.55, d - 0.2, 0.53, 0.565, M["taupe"], r=0.014, puff=0.004)
    n = 2 if bw >= 1.2 else 1
    for k in range(n):
        a = u0 + 0.08 + k * (bw - 0.16) / n
        f.pad("pillow", a + 0.03, a + (bw - 0.16) / n - 0.03, 0.14, 0.52, 0.46, 0.68, M["linen"], r=0.08, puff=0.05)
    for u in ([0.22, w - 0.22] if tables == 2 else [w - 0.22] if tables else []):
        f.box("night", u - 0.21, u + 0.21, 0.02, 0.4, 0.1, 0.5, M["oak"], bevel=0.012)
        f.box("drawer", u - 0.18, u + 0.18, 0.4, 0.41, 0.16, 0.45, M["cream"])
        legs(f, [(u - 0.17, 0.06), (u + 0.17, 0.06), (u - 0.17, 0.36), (u + 0.17, 0.36)], 0.1)
        lamp(f, u, 0.2, 0.5)


def wardrobe(f):
    w, d, h = f.w, f.d, min(2.4, H - 0.3)
    f.box("robe", 0.0, w, 0.0, d - 0.03, 0.0, h, M["cream"])
    n = max(2, round(w / 0.45))
    for k in range(n):
        a, b = k * w / n, (k + 1) * w / n
        f.box("robe_door", a + 0.006, b - 0.006, d - 0.03, d - 0.008, 0.06, h - 0.01, M["cream"])
        u = b - 0.06 if k % 2 == 0 else a + 0.045
        f.box("robe_handle", u, u + 0.015, d - 0.008, d + 0.02, 0.9, 1.45, M["black"], bevel=0.003)
    f.box("robe_loft", 0.0, w, 0.0, d - 0.06, h, H, M["oak"], bevel=0)


def rug(f):
    f.box("rug", 0.0, f.w, 0.0, f.d, 0.0, 0.012, M["rug"], bevel=0.004)


def sofa(f):
    w, d = f.w, f.d
    f.pad("sofa_base", 0.0, w, 0.0, d, 0.14, 0.3, M["boucle"], r=0.04, puff=0.004)
    f.pad("sofa_back", 0.0, w, 0.0, 0.2, 0.3, 0.74, M["boucle"], r=0.08, puff=0.015)
    for a in (0.0, w - 0.14):
        f.pad("sofa_arm", a, a + 0.14, 0.2, d, 0.3, 0.56, M["boucle"], r=0.06, puff=0.008)
    n = 3 if w >= 2.1 else 2
    step = (w - 0.28) / n
    for k in range(n):
        a = 0.14 + k * step
        f.pad("sofa_seat", a + 0.008, a + step - 0.008, 0.2, d - 0.01, 0.3, 0.44, M["boucle"], r=0.055, puff=0.022)
        f.pad("sofa_cushion", a + 0.03, a + step - 0.03, 0.17, 0.4, 0.43, 0.82, M["boucle"], r=0.09, puff=0.035)
    for u, m in ((0.2, M["teal"]), (w - 0.6, M["rust"])):
        f.pad("throw", u, u + 0.4, 0.38, 0.52, 0.44, 0.78, m, r=0.07, puff=0.05)
    legs(f, [(u, v) for u in (0.08, w - 0.08) for v in (0.08, d - 0.08)], 0.14)


def coffee_table(f):
    u, v = f.w / 2, f.d / 2
    f.cyl("top", u, v, 0.37, 0.4, min(u, v) * 0.95, M["oak"], verts=48)
    f.cyl("stem", u, v, 0.02, 0.37, 0.05, M["chrome"])
    f.cyl("foot", u, v, 0.0, 0.02, 0.22, M["chrome"])


def tv_wall(f):
    w, d = f.w, f.d
    windows = [o for o in wall_of(ROOM[(f.i["level"], f.i["room"])], f.i["side"])[0]]
    if not any(min(b, f.u0 + w) - max(a, f.u0) > 0.02 for a, b, *_ in windows):
        f.box("tv_panel", 0.0, w, 0.0, 0.03, 0.0, H - 0.3, M["walnut"], bevel=0, group="shell")
    f.box("tv_unit", 0.1, w - 0.1, 0.03, d, 0.18, 0.48, M["oak"], bevel=0.012)
    tw = min(1.4, w - 0.3)
    f.box("tv", (w - tw) / 2, (w + tw) / 2, 0.035, 0.07, 0.85, 0.85 + tw * 0.56, M["black"])
    model("ceramic_vase_01", *f.at(0.35, 0.2), z=0.48, height=0.24)


def plant(f):
    model("potted_plant_02", *f.at(f.w / 2, f.d / 2), height=0.95)


def counter(f):
    w, d = f.w, f.d
    f.box("base", 0.0, w, 0.0, d - 0.02, 0.0, 0.86, M["cream"])
    f.box("worktop", 0.0, w, 0.0, d + 0.02, 0.86, 0.9, M["granite"])
    n = max(1, round(w / 0.6))
    for k in range(n):
        a = k * w / n
        f.box("cab_door", a + 0.006, a + w / n - 0.006, d - 0.02, d - 0.005, 0.08, 0.83, M["cream"])
        f.box("cab_pull", a + w / n / 2 - 0.08, a + w / n / 2 + 0.08, d - 0.005, d + 0.015, 0.74, 0.76, M["brass"], bevel=0.002)
    f.box("sink", w * 0.2 - 0.28, w * 0.2 + 0.28, 0.1, 0.5, 0.9, 0.912, M["steel"])
    f.cyl("tap", w * 0.2, 0.08, 0.9, 1.22, 0.014, M["chrome"])
    f.box("spout", w * 0.2 - 0.012, w * 0.2 + 0.012, 0.08, 0.26, 1.2, 1.224, M["chrome"])
    hob = min(w - 0.35, w * 0.7)
    f.box("hob", hob - 0.3, hob + 0.3, 0.1, 0.5, 0.9, 0.915, M["black"])
    openings, _ = wall_of(ROOM[(f.i["level"], f.i["room"])], f.i["side"])
    glazed = lambda a, b: any(min(y, f.u0 + b) - max(x, f.u0 + a) > 0.02 for x, y, *_ in openings)
    if not glazed(hob - 0.35, hob + 0.35):
        f.box("hood", hob - 0.3, hob + 0.3, 0.0, 0.42, 1.65, 1.8, M["steel"])
    a = 0.0
    while a < w - 0.3:
        b = min(w, a + 0.6)
        if not glazed(a, b) and not (a < hob + 0.32 and b > hob - 0.32):
            f.box("upper", a + 0.004, b - 0.004, 0.0, 0.33, 1.5, 2.2, M["oak"])
        a += 0.6


def fridge(f):
    f.box("fridge", 0.01, f.w - 0.01, 0.02, f.d - 0.03, 0.0, f.i["height"], M["steel"], bevel=0.02)
    f.box("fridge_gap", 0.02, f.w - 0.02, f.d - 0.035, f.d - 0.028, 1.15, 1.16, M["black"], bevel=0)
    for z0, z1 in ((0.5, 1.05), (1.25, 1.6)):
        f.box("fridge_pull", 0.06, 0.08, f.d - 0.03, f.d, z0, z1, M["black"], bevel=0.003)


def chair(f, u, v, back):
    """back = direction the backrest faces, +1 or -1 in v"""
    f.pad("seat", u - 0.21, u + 0.21, v - 0.21, v + 0.21, 0.43, 0.49, M["boucle"], r=0.025, puff=0.012, cuts=8)
    edge = v + back * 0.19
    f.box("chair_back", u - 0.2, u + 0.2, edge - 0.02, edge + 0.02, 0.6, 0.92, M["walnut"], bevel=0.012)
    for du in (-0.17, 0.17):
        f.box("chair_post", u + du - 0.015, u + du + 0.015, edge - 0.015, edge + 0.015, 0.45, 0.65, M["walnut"])
    legs(f, [(u + du, v + dv) for du in (-0.18, 0.18) for dv in (-0.18, 0.18)], 0.43)


def dining_table(f):
    w, d = f.w, f.d
    tw, td = max(0.9, w - 0.3), min(0.95, d - 0.75)
    u, v = w / 2, d / 2
    f.box("table_top", u - tw / 2, u + tw / 2, v - td / 2, v + td / 2, 0.72, 0.76, M["oak"], bevel=0.012)
    legs(f, [(u + a * (tw / 2 - 0.08), v + b * (td / 2 - 0.08)) for a in (-1, 1) for b in (-1, 1)], 0.72, M["black"])
    n = 3 if tw >= 1.7 else 2
    for k in range(n):
        cu = u - tw / 2 + tw * (k + 0.5) / n
        chair(f, cu, v - td / 2 - 0.12, -1)
        chair(f, cu, v + td / 2 + 0.12, 1)
    model("ceramic_vase_01", *f.at(u, v), z=0.76, height=0.3)


def seat(f):
    sofa(f)


def planter(f):
    plant(f)


def patio_set(f):
    u, v = f.w / 2, f.d / 2
    f.cyl("patio_top", u, v, 0.7, 0.73, 0.36, M["walnut"])
    f.cyl("patio_stem", u, v, 0.02, 0.7, 0.03, M["frame"])
    f.cyl("patio_foot", u, v, 0.0, 0.02, 0.22, M["frame"])
    for du in (-0.55, 0.55):
        chair(f, u + du, v, 0 if not du else 1)


def shelves(f):
    for z in (0.02, 0.5, 1.0, 1.45, 1.88):
        f.box("shelf", 0.0, f.w, 0.0, f.d, z, z + 0.025, M["oak"])
    for u in (0.0, f.w - 0.025):
        f.box("shelf_side", u, u + 0.025, 0.0, f.d, 0.0, 1.9, M["oak"])


def shower(f):
    w, d = f.w, f.d  # w: across the room, d: depth of the wet area from the end wall
    f.box("screen", w * 0.45, w, d - 0.015, d, 0.03, 2.0, M["glass"], bevel=0)
    f.box("screen_rail", 0.0, w, d - 0.025, d + 0.01, 2.0, 2.03, M["chrome"])
    f.box("screen_post", w * 0.45 - 0.02, w * 0.45, d - 0.025, d + 0.01, 0.0, 2.0, M["chrome"])
    f.cyl("riser", w / 2, 0.04, 1.0, 2.12, 0.012, M["chrome"])
    f.box("arm", w / 2 - 0.012, w / 2 + 0.012, 0.03, 0.3, 2.1, 2.125, M["chrome"])
    f.cyl("rose", w / 2, 0.3, 2.07, 2.1, 0.09, M["chrome"])
    f.cyl("mixer", w / 2, 0.05, 1.0, 1.06, 0.045, M["chrome"])
    f.cyl("drain", w / 2, d / 2, 0.0, 0.006, 0.07, M["chrome"])
    bu, bv = min(0.24, w / 5), min(0.3, d / 2)
    f.cyl("bucket", bu, bv, 0.0, 0.3, 0.11, M["blue"], r1=0.15)
    f.ring("bucket_rim", bu, bv, 0.3, 0.15, 0.15, 0.008, M["blue"])
    f.cyl("mug", bu + 0.24, bv, 0.0, 0.13, 0.05, M["blue"], r1=0.065)


def toilet(f):
    u, d = f.w / 2, f.d
    if f.i["style"] == "english":
        f.box("cistern", u - 0.2, u + 0.2, 0.012, 0.19, 0.5, 0.88, M["porcelain"], bevel=0.03)
        f.box("flush", u - 0.04, u + 0.04, 0.08, 0.13, 0.88, 0.9, M["chrome"])
        f.cyl("wc_foot", u, 0.3, 0.0, 0.24, 0.12, M["porcelain"], r1=0.1, sy=1.5)
        f.box("wc_neck", u - 0.11, u + 0.11, 0.15, 0.36, 0.18, 0.4, M["porcelain"], bevel=0.03)
        f.cyl("wc_bowl", u, 0.43, 0.22, 0.4, 0.11, M["porcelain"], r1=0.18, sy=1.3)
        f.ring("wc_seat", u, 0.45, 0.415, 0.155, 0.205, 0.032, M["porcelain"])
        f.cyl("wc_water", u, 0.45, 0.401, 0.403, 0.135, M["inside"], sy=1.3)
        f.box("wc_lid", u - 0.17, u + 0.17, 0.19, 0.22, 0.43, 0.84, M["porcelain"], bevel=0.012)
    else:
        top = 0.1
        f.box("pan_step", u - 0.36, u + 0.36, 0.012, min(d, 0.9), 0.0, top, M["bathfloor"])
        f.cyl("pan_bowl", u, 0.48, top + 0.001, top + 0.004, 0.13, M["inside"], sy=1.9)
        f.ring("pan_rim", u, 0.48, top + 0.012, 0.15, 0.27, 0.026, M["porcelain"])
        f.cyl("pan_hole", u, 0.3, top + 0.005, top + 0.008, 0.055, M["black"], sy=1.2)
        f.cyl("pan_hood", u, 0.72, top, top + 0.06, 0.1, M["porcelain"], r1=0.06)
        for side in (-1, 1):
            a = u + side * 0.21
            f.box("footrest", a - 0.065, a + 0.065, 0.27, 0.7, top, top + 0.035, M["porcelain"], bevel=0.012)
            for k in range(5):
                f.box("grip", a - 0.05, a + 0.05, 0.3 + k * 0.08, 0.325 + k * 0.08, top + 0.035, top + 0.047, M["porcelain"], bevel=0.002)
        f.box("tank", u - 0.22, u + 0.22, 0.012, 0.17, 1.7, 2.02, M["porcelain"], bevel=0.025)
        f.cyl("pipe", u, 0.05, top, 1.7, 0.018, M["chrome"])
    tap = max(0.05, u - 0.34)
    f.cyl("jet_tap", tap, 0.05, 0.5, 0.58, 0.022, M["chrome"])
    f.box("jet_spout", tap - 0.012, tap + 0.012, 0.012, 0.13, 0.56, 0.585, M["chrome"])


def basin(f):
    u = f.w / 2
    rv = min(0.19, f.d / 2 - 0.02)
    f.cyl("pedestal", u, 0.14, 0.0, 0.74, 0.085, M["porcelain"], r1=0.06)
    f.cyl("basin", u, rv + 0.02, 0.74, 0.86, 0.13, M["porcelain"], r1=0.2, sx=1.15, sy=rv / 0.2)
    f.ring("basin_rim", u, rv + 0.02, 0.86, 0.22, rv, 0.016, M["porcelain"])
    f.cyl("basin_water", u, rv + 0.02, 0.861, 0.864, rv - 0.01, M["inside"], sx=1.15)
    f.cyl("basin_tap", u, 0.05, 0.84, 0.98, 0.016, M["chrome"])
    f.box("basin_spout", u - 0.012, u + 0.012, 0.05, 0.16, 0.96, 0.985, M["chrome"])
    openings, _ = wall_of(ROOM[(f.i["level"], f.i["room"])], f.i["side"])
    if not any(min(b, f.u0 + u + 0.28) - max(a, f.u0 + u - 0.28) > 0.02 and sill < 1.8 for a, b, sill, *_ in openings):
        f.box("mirror", u - 0.27, u + 0.27, 0.012, 0.035, 1.1, 1.85, M["mirror"], bevel=0, group=None)


BUILD = {fn.__name__: fn for fn in (bed, wardrobe, rug, sofa, seat, coffee_table, tv_wall, plant, planter, counter, fridge,
                                    dining_table, patio_set, shelves, shower, toilet, basin)}


def furniture():
    for item in L["items"]:
        set_level(item["level"])
        BUILD[item["type"]](Local(item))
    set_level(0)


# ---------------------------------------------------------------- outside
def outside():
    gx = L["gate"]
    box("ground", -14, PW + 14, -14, PD + 14, YARD - 0.1, YARD - 0.02, M["grass"], group=None)
    box("street", -14, PW + 14, PD + 0.2, PD + 4.5, YARD - 0.05, YARD, M["paving"], group=None)
    box("ground_path", gx[0] - 0.1, gx[1] + 0.1, L["house"][3], PD + 0.2, YARD - 0.02, YARD + 0.01, M["paving"], group=None)
    for name, a, b, c, d in (("w", -0.15, 0.0, 0.0, PD), ("e", PW, PW + 0.15, 0.0, PD), ("n", -0.15, PW + 0.15, -0.15, 0.0),
                             ("s1", -0.15, gx[0], PD, PD + 0.15), ("s2", gx[1], PW + 0.15, PD, PD + 0.15)):
        if b - a > 0.01 and d - c > 0.01:
            box("compound", a, b, c, d, YARD, 0.75, M["outer"], bevel=0.01, group="outside")
    for x in (gx[0] - 0.1, gx[1] + 0.1):
        box("gatepost", x - 0.12, x + 0.12, PD - 0.04, PD + 0.19, YARD, 1.05, M["walnut"], bevel=0.015, group="outside")
    for x, y in ((0.5, PD - 0.5), (PW - 0.5, PD - 0.5)):
        model("potted_plant_02", x, y, z=YARD, height=1.0)


# ---------------------------------------------------------------- light
def area(name, x, y, z, sx, sy, energy, colour, rotate=None):
    light = bpy.data.lights.new(name, "AREA")
    light.shape, light.size, light.size_y = "RECTANGLE", sx, sy
    light.energy, light.color = energy, colour
    o = bpy.data.objects.new(name, light)
    scene.collection.objects.link(o)
    o.location = P(x, y, z)
    if rotate is not None:
        o.rotation_euler = rotate
    o.visible_camera = False


def lights():
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.62, 0.75, 1.0, 1)
    bg.inputs["Strength"].default_value = 0.9
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.color, sun.angle = 3.5, (1.0, 0.94, 0.84), math.radians(1.5)
    o = bpy.data.objects.new("sun", sun)
    scene.collection.objects.link(o)
    o.rotation_euler = (math.radians(48), 0, math.radians(-30))
    for w in L["openings"]:
        if w["kind"] != "window":
            continue
        r = ROOM[(w["level"], w["rooms"][0])]
        axis, pos, mid = w["axis"], w["pos"], (w["a"] + w["b"]) / 2
        inward = 1 if ((r["y0"] + r["y1"]) / 2 if axis == "x" else (r["x0"] + r["x1"]) / 2) > pos else -1
        x, y = (mid, pos + inward * 0.18) if axis == "x" else (pos + inward * 0.18, mid)
        direction = Vector((0, -inward, 0)) if axis == "x" else Vector((inward, 0, 0))
        width, height = w["b"] - w["a"], w["head"] - w["sill"]
        area("window", x, y, w["level"] * (H + SLAB) + (w["head"] + w["sill"]) / 2, width, height, 28 * width * height,
             (0.93, 0.96, 1.0), direction.to_track_quat("-Z", "Y").to_euler())
    for r in rooms:
        if r["type"] in OUTDOOR:
            continue
        x0, y0, x1, y1 = L["clear"][f"{r['level']}:{r['id']}"]
        w, d, base = x1 - x0, y1 - y0, r["level"] * (H + SLAB)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        area("panel", mx, my, base + H - 0.34, w * 0.4, d * 0.4, 4.5 * w * d, (1.0, 0.94, 0.87))
        area("uplight", mx, my, base + H - 0.62, w * 0.7, d * 0.7, 2.6 * w * d, (1.0, 0.97, 0.94), (math.pi, 0, 0))


# ---------------------------------------------------------------- bake and export
def select(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def join_groups():
    groups = {}
    for o in scene.objects:
        if o.type == "MESH" and o.get("group"):
            groups.setdefault(o["group"], []).append(o)
    joined = {}
    for k, objs in groups.items():
        select(objs)
        if len(objs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name, o["lm"] = "baked_" + k, k
        del o["group"]
        o.data.uv_layers.active = o.data.uv_layers.new(name="Light")
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.0008, area_weight=0.0)
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(margin=0.0012, rotate=True)
        bpy.ops.object.mode_set(mode="OBJECT")
        joined[k] = o
        log("unwrapped", k, len(o.data.polygons), "faces")
    return joined


def bake(joined):
    draft = BAKE == "draft"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12 if draft else 48
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.max_bounces = 8
    scene.render.bake.margin = 6
    if os.environ.get("HOUSE_GPU") in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = os.environ["HOUSE_GPU"]
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == os.environ["HOUSE_GPU"]
        if not any(d.use for d in prefs.devices):
            sys.exit(f"no {os.environ['HOUSE_GPU']} graphics card found")
        scene.cycles.device = "GPU"
    for k, o in joined.items():
        size = 3072 if k.startswith("shell") else 2048
        if draft:
            size //= 4
        t0 = time.time()
        img = bpy.data.images.new("bake_" + k, size, size, alpha=False, float_buffer=True)
        nodes = []
        for m in o.data.materials:
            n = m.node_tree.nodes.new("ShaderNodeTexImage")
            n.image = img
            m.node_tree.nodes.active = n
            nodes.append((m, n))
        select([o])
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, uv_layer="Light")
        for m, n in nodes:
            m.node_tree.nodes.remove(n)
        save_lightmap(k, img, size)
        log("baked", k, f"{time.time() - t0:.0f} s")


def save_lightmap(k, img, size):
    """denoise, then store light/4 in an sRGB jpg"""
    tmp = bpy.data.scenes.new("denoise")
    tmp.use_nodes = True
    N, links = tmp.node_tree.nodes, tmp.node_tree.links
    N.clear()
    src, dn, out = N.new("CompositorNodeImage"), N.new("CompositorNodeDenoise"), N.new("CompositorNodeComposite")
    src.image = img
    links.new(src.outputs["Image"], dn.inputs["Image"])
    links.new(dn.outputs["Image"], out.inputs["Image"])
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    tmp.collection.objects.link(cam)
    tmp.camera = cam
    tmp.render.resolution_x = tmp.render.resolution_y = size
    tmp.render.image_settings.file_format = "OPEN_EXR"
    exr = os.path.join(OUT, f"_{k}.exr")
    tmp.render.filepath = exr
    bpy.ops.render.render(write_still=True, scene=tmp.name)
    den = bpy.data.images.load(exr)
    px = np.empty(size * size * 4, np.float32)
    den.pixels.foreach_get(px)
    rgb = np.clip(px / 4.0, 0, 1).reshape(-1, 4)
    rgb[:, :3] = np.where(rgb[:, :3] <= 0.0031308, rgb[:, :3] * 12.92, 1.055 * rgb[:, :3] ** (1 / 2.4) - 0.055)
    rgb[:, 3] = 1
    res = bpy.data.images.new("lm_" + k, size, size, alpha=False)
    res.pixels.foreach_set(rgb.ravel())
    res.filepath_raw, res.file_format = os.path.join(OUT, f"lm_{k}.jpg"), "JPEG"
    res.save(quality=92)
    os.remove(exr)
    bpy.data.images.remove(den)
    bpy.data.scenes.remove(tmp)


# ---------------------------------------------------------------- what the viewer needs
def rect_web(r):
    """[x0, y0, x1, y1] in plan metres -> [x0, x1, z0, z1] around the plot centre"""
    return [round(v, 3) for v in (r[0] - CX, r[2] - CX, r[1] - CY, r[3] - CY)]


def point(p):
    return [round(p[0] - CX, 3), round(p[1] - CY, 3)]


def scene_json(baked):
    floor_y = lambda level: level * (H + SLAB)

    def rooms_of(level):
        out = []
        for r in rooms:
            if r["level"] == level:
                c = L["clear"][f"{level}:{r['id']}"]
                out.append(dict(zip(("x0", "x1", "z0", "z1"), rect_web(c)), name=r["name"]))
        return out

    spots = []
    for s in L["spots"]:
        x, z = point(s["at"])
        lx, lz = point(s["look"])
        inside = L["house"][0] < s["at"][0] < L["house"][2] and L["house"][1] < s["at"][1] < L["house"][3]
        spots.append({"name": s["name"], "x": x, "z": z, "lx": lx, "lz": lz, "pitch": s.get("pitch", -0.08),
                      "y": floor_y(s["level"]) if inside else YARD})
    route = []
    for step in L["route"]:
        step = dict(step)
        if "start" in step:
            step["start"] = point(step["start"])
        for key in ("walk", "look"):
            if key in step:
                step[key] = [point(p) for p in step[key]]
        route.append(step)
    data = {"title": L["title"], "baked": baked, "house": rect_web(L["house"]), "yard": YARD, "rooms": rooms_of(0),
            "blocks": [rect_web(b) for b in L["blocks"][0]], "spots": spots, "route": route}
    if S:
        up = [r for r in rooms if r["level"] == 1]
        bounds = [min(r["x0"] for r in up), min(r["y0"] for r in up), max(r["x1"] for r in up), max(r["y1"] for r in up)]
        data["upper"] = {"y": floor_y(1), "area": rect_web(bounds), "rooms": rooms_of(1), "blocks": [rect_web(b) for b in L["blocks"][1]]}
        data["stair"] = {"origin": point(S["origin"]), "u": S["u"], "v": S["v"], "split": S["width"] / 2, "start": S["start"],
                         "landing": S["landing"], "go": S["go"], "rise": S["rise"], "steps": S["steps"],
                         "area": rect_web(stair_rect(S, S["start"], 0, S["length"], S["width"])),
                         "blocks": [rect_web(b) for b in L["stair_blocks"]]}
    with open(os.path.join(OUT, "scene.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def main():
    shell()
    stairs()
    furniture()
    outside()
    lights()
    bpy.context.view_layer.update()
    joined = join_groups()
    if BAKE != "none":
        bake(joined)
    for img in bpy.data.images:
        if img.size[0] > 1024 and not img.name.startswith(("lm_", "bake_")):
            img.scale(1024, max(1, round(1024 * img.size[1] / img.size[0])))
    select([o for o in scene.objects if o.type == "MESH"])
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "house.glb"), use_selection=True, export_format="GLB", export_extras=True,
                              export_image_format="AUTO", export_jpeg_quality=85, export_cameras=False, export_lights=False,
                              export_animations=False)
    scene_json(sorted(joined) if BAKE != "none" else [])
    viewer = os.path.join(HERE, "..", "viewer")
    shutil.copytree(viewer, SITE, dirs_exist_ok=True)
    log("glb", round(os.path.getsize(os.path.join(OUT, "house.glb")) / 1e6, 1), "MB; website in", SITE)


main()
