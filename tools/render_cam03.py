"""Render the CAM03 dangerous-driving script as a realistic 3D street video (Blender).

    .venv\\Scripts\\python.exe tools\\render_cam03.py                 # everything (about 1 hour)
    .venv\\Scripts\\python.exe tools\\render_cam03.py --preview 1100   # one test picture of step 1100

Steps: (1) tools/simulate_driving.py --export writes where every car is at every step of
the 150 s script, (2) Blender builds an Amman-style street (limestone buildings, trees,
lamps, rooftop water tanks), drives the cars along those paths and renders each step
from a camera on a 9.5 m pole, and also writes each car's box in every picture,
(3) the pictures become clips/cam03_render.mp4 + clips/cam03_boxes.json, which
simulate_driving.py then plays as the CAM03 live view. Already rendered pictures are
kept, so a stopped render continues where it ended.

Needs Blender 4.2+ (set BLENDER=path\\to\\blender.exe if it is not in Program Files).
The video is a RENDER of a SIMULATION - never use it as research data.
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "clips"
TRAJ, FRAMES = CLIPS / "cam03_traj.json", CLIPS / "cam03_frames"
VIDEO, BOXES = CLIPS / "cam03_render.mp4", CLIPS / "cam03_boxes.json"
WIDTH, HEIGHT = 1280, 720
CAM_LOC, CAM_TARGET, LENS = (9.0, -15.0, 9.0), (3.0, 50.0, 0.0), 30.0
SKY_STRENGTH, EXPOSURE = float(os.environ.get("SKY", 0.05)), float(os.environ.get("EXPOSURE", -0.3))
HEIGHTS = {"car": 1.45, "truck": 3.3, "bus": 3.1, "motorcycle": 1.3}


# ====================================================================== outside Blender
def find_blender():
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    found = sorted(Path(os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation").glob("*/blender.exe"))
    if not found:
        sys.exit("Blender not found - install it (winget install BlenderFoundation.Blender) or set BLENDER=")
    return str(found[-1])


def make_video():
    import cv2
    import numpy as np
    names = sorted(FRAMES.glob("*.jpg"))
    out = cv2.VideoWriter(str(VIDEO), cv2.VideoWriter_fourcc(*"mp4v"), 12.5, (WIDTH, HEIGHT))
    rng = np.random.default_rng(0)
    for n in names:
        img = cv2.imread(str(n)).astype(np.float32)
        img += rng.normal(0, 2.2, img.shape)            # a little sensor noise, like a real camera
        out.write(np.clip(img, 0, 255).astype(np.uint8))
    out.release()
    print(f"wrote {VIDEO} ({len(names)} frames)")


def outside_blender():
    import argparse
    ap = argparse.ArgumentParser(description="Render CAM03 as a 3D street video")
    ap.add_argument("--preview", type=int, help="render only this step to clips/cam03_preview.jpg")
    ap.add_argument("--samples", type=int, default=24)
    args = ap.parse_args()
    subprocess.run([sys.executable, str(ROOT / "tools" / "simulate_driving.py"), "--export", str(TRAJ)], check=True)
    cmd = [find_blender(), "-b", "--factory-startup", "--python", __file__, "--",
           "--samples", str(args.samples)] + (["--preview", str(args.preview)] if args.preview is not None else [])
    subprocess.run(cmd, check=True)
    if args.preview is None:
        make_video()


# ====================================================================== inside Blender
def in_blender():
    import bmesh
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    samples = int(argv[argv.index("--samples") + 1]) if "--samples" in argv else 24
    preview = int(argv[argv.index("--preview") + 1]) if "--preview" in argv else None
    data = json.loads(TRAJ.read_text(encoding="utf-8"))
    frames, sizes = data["frames"], data["vehicle_size"]

    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)

    # ------------------------------------------------------------------ materials
    def mat(name, color, rough=0.5, metal=0.0, coat=0.0, emit=None, strength=0.0, spec=0.5):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        p = m.node_tree.nodes["Principled BSDF"]
        p.inputs["Base Color"].default_value = (*color, 1)
        p.inputs["Roughness"].default_value = rough
        p.inputs["Metallic"].default_value = metal
        p.inputs["Coat Weight"].default_value = coat
        p.inputs["Coat Roughness"].default_value = 0.04
        p.inputs["Specular IOR Level"].default_value = spec
        if emit:
            p.inputs["Emission Color"].default_value = (*emit, 1)
            p.inputs["Emission Strength"].default_value = strength
        return m

    def node_mat(name, build):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        build(m.node_tree, m.node_tree.nodes["Principled BSDF"])
        return m

    def asphalt(nt, p):
        n = nt.nodes
        coord = n.new("ShaderNodeTexCoord")
        fine = n.new("ShaderNodeTexNoise"); fine.inputs["Scale"].default_value = 180; fine.inputs["Detail"].default_value = 8
        big = n.new("ShaderNodeTexNoise"); big.inputs["Scale"].default_value = 0.35; big.inputs["Detail"].default_value = 3
        ramp = n.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (0.028, 0.028, 0.03, 1)
        ramp.color_ramp.elements[1].color = (0.085, 0.083, 0.08, 1)
        mix = n.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 0.55
        bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.25
        for tex in (fine, big):
            nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        nt.links.new(fine.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mix.inputs["A"])
        nt.links.new(big.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], p.inputs["Base Color"])
        nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
        p.inputs["Roughness"].default_value = 0.82

    def facade(color):
        """Amman limestone: stone wall with rows of windows (pattern in meters, any face)."""
        def build(nt, p):
            n = nt.nodes
            coord = n.new("ShaderNodeTexCoord")
            sep = n.new("ShaderNodeSeparateXYZ")
            nt.links.new(coord.outputs["Object"], sep.inputs["Vector"])
            along = n.new("ShaderNodeMath"); along.operation = "ADD"
            nt.links.new(sep.outputs["X"], along.inputs[0]); nt.links.new(sep.outputs["Y"], along.inputs[1])

            def band(src, period, lo, hi):
                f = n.new("ShaderNodeMath"); f.operation = "DIVIDE"; f.inputs[1].default_value = period
                fr = n.new("ShaderNodeMath"); fr.operation = "FRACT"
                a = n.new("ShaderNodeMath"); a.operation = "GREATER_THAN"; a.inputs[1].default_value = lo
                b = n.new("ShaderNodeMath"); b.operation = "LESS_THAN"; b.inputs[1].default_value = hi
                both = n.new("ShaderNodeMath"); both.operation = "MULTIPLY"
                nt.links.new(src, f.inputs[0]); nt.links.new(f.outputs[0], fr.inputs[0])
                nt.links.new(fr.outputs[0], a.inputs[0]); nt.links.new(fr.outputs[0], b.inputs[0])
                nt.links.new(a.outputs[0], both.inputs[0]); nt.links.new(b.outputs[0], both.inputs[1])
                return both.outputs[0]
            win = n.new("ShaderNodeMath"); win.operation = "MULTIPLY"
            nt.links.new(band(along.outputs[0], 3.4, 0.22, 0.78), win.inputs[0])
            nt.links.new(band(sep.outputs["Z"], 3.2, 0.3, 0.82), win.inputs[1])
            stone = n.new("ShaderNodeTexNoise"); stone.inputs["Scale"].default_value = 3; stone.inputs["Detail"].default_value = 6
            nt.links.new(coord.outputs["Object"], stone.inputs["Vector"])
            tint = n.new("ShaderNodeMix"); tint.data_type = "RGBA"; tint.blend_type = "MULTIPLY"
            tint.inputs["Factor"].default_value = 0.25
            tint.inputs["A"].default_value = (*color, 1)
            nt.links.new(stone.outputs["Color"], tint.inputs["B"])
            col = n.new("ShaderNodeMix"); col.data_type = "RGBA"
            col.inputs["B"].default_value = (0.02, 0.025, 0.03, 1)                # window glass
            nt.links.new(win.outputs[0], col.inputs["Factor"])
            nt.links.new(tint.outputs["Result"], col.inputs["A"])
            nt.links.new(col.outputs["Result"], p.inputs["Base Color"])
            rough = n.new("ShaderNodeMapRange")
            rough.inputs["To Min"].default_value = 0.85; rough.inputs["To Max"].default_value = 0.06
            nt.links.new(win.outputs[0], rough.inputs["Value"])
            nt.links.new(rough.outputs["Result"], p.inputs["Roughness"])
        return node_mat("facade", build)

    M = {
        "asphalt": node_mat("asphalt", asphalt),
        "paint": mat("line", (0.6, 0.6, 0.57), rough=0.6),
        "curb": mat("curb", (0.36, 0.35, 0.33), rough=0.8),
        "walk": mat("walk", (0.22, 0.2, 0.17), rough=0.85),
        "ground": mat("ground", (0.32, 0.27, 0.2), rough=0.95),
        "glass": mat("glass", (0.01, 0.012, 0.015), rough=0.04, spec=1.0),
        "tire": mat("tire", (0.015, 0.015, 0.015), rough=0.7),
        "trim": mat("trim", (0.02, 0.02, 0.02), rough=0.4),
        "chrome": mat("chrome", (0.7, 0.7, 0.7), rough=0.15, metal=1.0),
        "head": mat("head", (0.9, 0.9, 0.85), rough=0.1, emit=(1, 0.95, 0.85), strength=0.6),
        "plate": mat("plate", (0.85, 0.85, 0.85), rough=0.5),
        "metal": mat("pole", (0.25, 0.26, 0.27), rough=0.45, metal=0.8),
        "bark": mat("bark", (0.09, 0.06, 0.04), rough=0.9),
        "leaf": mat("leaf", (0.05, 0.14, 0.03), rough=0.7),
        "leaf2": mat("leaf2", (0.08, 0.17, 0.04), rough=0.7),
        "tank": mat("tank", (0.03, 0.03, 0.03), rough=0.5),
        "tank2": mat("tank2", (0.7, 0.7, 0.68), rough=0.5),
        "red": mat("signred", (0.6, 0.02, 0.02), rough=0.4),
        "white": mat("signwhite", (0.85, 0.85, 0.85), rough=0.4),
        "lamp": mat("lamp", (0.8, 0.8, 0.75), rough=0.3),
    }
    PAINT = {"white": ((0.62, 0.62, 0.6), 0.1), "silver": ((0.5, 0.51, 0.53), 0.9), "black": ((0.015, 0.015, 0.017), 0.2),
             "red": ((0.42, 0.015, 0.02), 0.3), "blue": ((0.02, 0.07, 0.28), 0.5), "taxi": ((0.85, 0.55, 0.01), 0.1),
             "green": ((0.02, 0.16, 0.05), 0.5)}
    paints = {k: mat("paint_" + k, c, rough=0.3, metal=m, coat=1.0) for k, (c, m) in PAINT.items()}

    # ------------------------------------------------------------------ mesh helpers
    def obj_from(name, parts, mods=True):
        """parts = [(verts, faces, material)] -> one object with a material slot per material."""
        mesh = bpy.data.meshes.new(name)
        verts, faces, mats, slots = [], [], [], []
        for v, f, m in parts:
            if m not in slots:
                slots.append(m)
            base = len(verts)
            verts += v
            faces += [[i + base for i in face] for face in f]
            mats += [slots.index(m)] * len(f)
        mesh.from_pydata(verts, [], faces)
        for m in slots:
            mesh.materials.append(m)
        for poly, mi in zip(mesh.polygons, mats):
            poly.material_index = mi
        bm = bmesh.new(); bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh); bm.free()
        o = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(o)
        return o

    def box(x0, x1, y0, y1, z0, z1, m):
        v = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
        f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return v, f, m

    def prism(profile, x0, x1, m):
        """profile = [(y, z)] going round the outline; extruded from x0 to x1."""
        n = len(profile)
        v = [(x0, y, z) for y, z in profile] + [(x1, y, z) for y, z in profile]
        f = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
        f += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        return v, f, m

    def cylinder(cx, cy, cz, r, length, m, axis="x", seg=16):
        v = []
        for end in (-length / 2, length / 2):
            for i in range(seg):
                a = 2 * math.pi * i / seg
                p = (end, r * math.cos(a), r * math.sin(a)) if axis == "x" else (r * math.cos(a), r * math.sin(a), end + length / 2)
                v.append((cx + p[0], cy + p[1], cz + p[2]))
        f = [list(range(seg))[::-1], list(range(seg, 2 * seg))]
        f += [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]
        return v, f, m

    def smooth(o, width=0.04):
        bev = o.modifiers.new("bevel", "BEVEL")
        bev.width, bev.segments, bev.limit_method, bev.harden_normals = width, 2, "ANGLE", True
        for p in o.data.polygons:
            p.use_smooth = True

    def wheels(parts, l, w, r, axles):
        for y in axles:
            for side in (-1, 1):
                x = side * (w / 2 - 0.12)
                parts.append(cylinder(x, y, r, r, 0.24, M["tire"]))
                parts.append(cylinder(x + side * 0.125, y, r, r * 0.6, 0.01, M["chrome"]))

    # ------------------------------------------------------------------ vehicles (front = +y)
    def make_car(name, paint, taxi=False):
        l, w = sizes["car"]
        hl = l / 2
        body = [(-hl, 0.30), (hl, 0.30), (hl + 0.03, 0.62), (hl - 0.2, 0.80), (0.95, 0.92), (-1.7, 0.95),
                (-hl + 0.03, 0.92), (-hl - 0.03, 0.62)]
        glass = [(0.95, 0.92), (0.22, 1.38), (-0.95, 1.40), (-1.72, 0.95)]
        roof = [(0.25, 1.36), (-0.92, 1.38), (-0.92, 1.45), (0.18, 1.44)]
        parts = [prism(body, -w / 2, w / 2, paint), prism(glass, -w / 2 + 0.1, w / 2 - 0.1, M["glass"]),
                 prism(roof, -w / 2 + 0.12, w / 2 - 0.12, paint),
                 box(-w / 2 + 0.12, -w / 2 + 0.35, hl - 0.05, hl + 0.04, 0.62, 0.72, M["head"]),
                 box(w / 2 - 0.35, w / 2 - 0.12, hl - 0.05, hl + 0.04, 0.62, 0.72, M["head"]),
                 box(-0.35, 0.35, hl, hl + 0.06, 0.38, 0.5, M["trim"]),
                 box(-0.26, 0.26, -hl - 0.06, -hl, 0.45, 0.57, M["plate"]),
                 box(-w / 2 + 0.1, -w / 2 + 0.42, -hl - 0.05, -hl + 0.02, 0.70, 0.82, "TAIL"),
                 box(w / 2 - 0.42, w / 2 - 0.1, -hl - 0.05, -hl + 0.02, 0.70, 0.82, "TAIL")]
        if taxi:
            parts.append(box(-0.25, 0.25, -0.45, -0.25, 1.45, 1.62, M["white"]))
        wheels(parts, l, w, 0.32, (1.35, -1.35))
        return parts

    def make_truck(name, paint):
        l, w = sizes["truck"]
        hl = l / 2
        cab = [(hl - 2.0, 0.6), (hl, 0.6), (hl, 1.9), (hl - 0.35, 2.9), (hl - 2.0, 2.9)]
        wind = [(hl - 0.02, 1.95), (hl - 0.36, 2.8), (hl - 0.5, 2.8), (hl - 0.16, 1.95)]
        parts = [prism(cab, -w / 2, w / 2, paint), prism(wind, -w / 2 + 0.1, w / 2 - 0.1, M["glass"]),
                 box(-w / 2, w / 2, -hl, hl - 2.15, 1.0, HEIGHTS["truck"], M["white"]),
                 box(-w / 2 + 0.2, w / 2 - 0.2, -hl + 0.2, hl - 0.2, 0.45, 1.0, M["trim"]),
                 box(-w / 2 + 0.1, -w / 2 + 0.4, hl, hl + 0.04, 0.8, 0.95, M["head"]),
                 box(w / 2 - 0.4, w / 2 - 0.1, hl, hl + 0.04, 0.8, 0.95, M["head"]),
                 box(-w / 2 + 0.1, -w / 2 + 0.35, -hl - 0.04, -hl, 0.7, 0.9, "TAIL"),
                 box(w / 2 - 0.35, w / 2 - 0.1, -hl - 0.04, -hl, 0.7, 0.9, "TAIL")]
        wheels(parts, l, w, 0.5, (hl - 1.3, -hl + 2.2, -hl + 1.1))
        return parts

    def make_bus(name, paint):
        l, w = sizes["bus"]
        hl = l / 2
        parts = [box(-w / 2, w / 2, -hl, hl, 0.35, HEIGHTS["bus"], paint),
                 box(-w / 2 - 0.01, w / 2 + 0.01, -hl + 0.6, hl - 1.0, 1.35, 2.5, M["glass"]),
                 box(-w / 2 + 0.1, w / 2 - 0.1, hl - 0.01, hl + 0.01, 1.1, 2.8, M["glass"]),
                 box(-w / 2 + 0.1, -w / 2 + 0.45, hl, hl + 0.04, 0.55, 0.7, M["head"]),
                 box(w / 2 - 0.45, w / 2 - 0.1, hl, hl + 0.04, 0.55, 0.7, M["head"]),
                 box(-w / 2 + 0.1, -w / 2 + 0.35, -hl - 0.04, -hl, 0.6, 1.0, "TAIL"),
                 box(w / 2 - 0.35, w / 2 - 0.1, -hl - 0.04, -hl, 0.6, 1.0, "TAIL")]
        wheels(parts, l, w, 0.5, (hl - 2.5, -hl + 3.0))
        return parts

    cars, tails = {}, {}
    seen = {}
    for f in frames:
        for cid, cls, color, *_ in f:
            seen.setdefault(cid, (cls, color))
    for cid, (cls, color) in seen.items():
        tail = mat(f"tail{cid}", (0.3, 0.0, 0.0), rough=0.2, emit=(1, 0.02, 0.0), strength=0.5)
        maker = {"truck": make_truck, "bus": make_bus}.get(cls, make_car)
        parts = maker(f"veh{cid}", paints[color], taxi=(color == "taxi")) if maker is make_car \
            else maker(f"veh{cid}", paints[color])
        parts = [(v, fc, tail if m == "TAIL" else m) for v, fc, m in parts]
        o = obj_from(f"veh{cid}", parts)
        smooth(o, 0.03)
        o.hide_render = True
        cars[cid], tails[cid] = o, tail

    # ------------------------------------------------------------------ the street
    Y0, Y1 = -60, 420
    obj_from("ground", [box(-80, 90, Y0, Y1 + 200, -0.2, -0.02, M["ground"])])
    obj_from("road", [box(-0.5, 7.5, Y0, Y1, -0.05, 0.0, M["asphalt"])])
    lines = [box(0.08, 0.22, Y0, Y1, 0.0, 0.004, M["paint"]), box(6.78, 6.92, Y0, Y1, 0.0, 0.004, M["paint"])]
    lines += [box(3.43, 3.57, y, y + 3, 0.0, 0.004, M["paint"]) for y in range(Y0, Y1, 12)]
    obj_from("lines", lines)
    obj_from("curbs", [box(-0.7, -0.5, Y0, Y1, -0.05, 0.16, M["curb"]), box(7.5, 7.7, Y0, Y1, -0.05, 0.16, M["curb"])])
    obj_from("walks", [box(-7.9, -0.7, Y0, Y1, -0.05, 0.15, M["walk"]), box(7.7, 15.5, Y0, Y1, -0.05, 0.15, M["walk"])])

    import random
    rng = random.Random(7)
    stones = [(0.46, 0.38, 0.26), (0.52, 0.45, 0.33), (0.4, 0.33, 0.22), (0.56, 0.5, 0.4), (0.44, 0.39, 0.31)]
    facades = [facade(c) for c in stones]
    for side, (x0, x1) in ((-1, (-20.0, -8.0)), (1, (15.6, 27.6))):
        y = Y0
        while y < Y1:
            wdt, floors = rng.uniform(12, 24), rng.randint(3, 6)
            h = floors * 3.2 + 0.8
            fm = rng.choice(facades)
            parts = [box(x0, x1, y, y + wdt, 0, h, fm),
                     box(x0 - 0.05, x1 + 0.05, y - 0.05, y + wdt + 0.05, h, h + 0.6, M["curb"])]
            for _ in range(rng.randint(2, 5)):                    # the black/white rooftop water tanks
                tx, ty = rng.uniform(x0 + 1.5, x1 - 1.5), rng.uniform(y + 1.5, y + wdt - 1.5)
                parts.append(cylinder(tx, ty, h, 0.55, 1.3, rng.choice([M["tank"], M["tank2"]]), axis="z", seg=12))
            o = obj_from("building", parts)
            smooth(o, 0.02)
            y += wdt + rng.uniform(0.0, 3.0)

    # trees and street lamps on the pavements
    leaf_parts = []
    def tree(x, y, s):
        parts = [cylinder(x, y, 0, 0.13 * s, 2.6 * s, M["bark"], axis="z", seg=8)]
        bm = bmesh.new()
        for i in range(3):
            c = (x + rng.uniform(-0.6, 0.6) * s, y + rng.uniform(-0.6, 0.6) * s, (2.9 + rng.uniform(0, 1.0)) * s)
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.3 * s * rng.uniform(0.8, 1.1),
                                       matrix=__import__("mathutils").Matrix.Translation(c))
        for v in bm.verts:
            v.co += v.normal * rng.uniform(-0.22, 0.22) * s
        mesh = bpy.data.meshes.new("leaves"); bm.to_mesh(mesh); bm.free()
        mesh.materials.append(rng.choice([M["leaf"], M["leaf2"]]))
        o = bpy.data.objects.new("leaves", mesh); scene.collection.objects.link(o)
        for p in mesh.polygons:
            p.use_smooth = True
        obj_from("trunk", parts)
    for y in range(-30, 260, 15):
        tree(-2.8, y + rng.uniform(-2, 2), rng.uniform(0.85, 1.15))
        if y % 30 == 0 and y > 6:
            tree(10.2, y + 7 + rng.uniform(-2, 2), rng.uniform(0.85, 1.15))
    for y in range(-20, 300, 32):
        obj_from("lamp", [cylinder(-1.2, y, 0, 0.09, 8.5, M["metal"], axis="z", seg=10),
                          box(-1.25, 1.2, y - 0.05, y + 0.05, 8.3, 8.42, M["metal"]),
                          box(0.6, 1.5, y - 0.18, y + 0.18, 8.15, 8.32, M["lamp"])])

    # speed limit sign "60" facing the camera
    sx, sy = 8.4, 24.0
    obj_from("signpole", [cylinder(sx, sy, 0, 0.04, 2.4, M["metal"], axis="z", seg=8)])
    disc = obj_from("sign", [cylinder(sx, sy, 2.75, 0.4, 0.03, M["red"], axis="x", seg=24),
                             cylinder(sx, sy - 0.02, 2.75, 0.31, 0.03, M["white"], axis="x", seg=24)])
    disc.rotation_euler = (0, 0, 0)
    for o in (disc,):
        o.data.transform(__import__("mathutils").Matrix.Translation((-sx, -sy, -2.75)))
        o.data.transform(__import__("mathutils").Matrix.Rotation(math.pi / 2, 4, "Z"))
        o.location = (sx, sy, 2.75)
    txt = bpy.data.curves.new("sixty", "FONT"); txt.body = "60"; txt.align_x = txt.align_y = "CENTER"
    txt.size, txt.extrude = 0.36, 0.005
    t = bpy.data.objects.new("sixty", txt); t.data.materials.append(M["trim"])
    t.location, t.rotation_euler = (sx, sy - 0.05, 2.72), (math.pi / 2, 0, 0)
    scene.collection.objects.link(t)

    # ------------------------------------------------------------------ sky, sun, camera, render
    world = bpy.data.worlds.new("sky"); scene.world = world; world.use_nodes = True
    sky = world.node_tree.nodes.new("ShaderNodeTexSky")
    sky_types = sky.bl_rna.properties["sky_type"].enum_items.keys()
    sky.sky_type = "MULTIPLE_SCATTERING" if "MULTIPLE_SCATTERING" in sky_types else "NISHITA"   # 5.x / 4.x name
    sky.sun_disc = False
    sky.sun_elevation, sky.sun_rotation = math.radians(38), math.radians(130)
    for prop, value in (("air_density", 1.0), ("dust_density", 2.5), ("aerosol_density", 2.5)):
        if hasattr(sky, prop):                # the haze setting was renamed in Blender 5
            setattr(sky, prop, value)
    bg = world.node_tree.nodes["Background"]; bg.inputs["Strength"].default_value = SKY_STRENGTH
    world.node_tree.links.new(sky.outputs["Color"], bg.inputs["Color"])
    sun = bpy.data.lights.new("sun", "SUN"); sun.energy, sun.angle = 5.0, math.radians(1.0)
    sun.color = (1.0, 0.95, 0.88)
    so = bpy.data.objects.new("sun", sun); scene.collection.objects.link(so)
    so.rotation_euler = (math.radians(90 - 38), 0, math.radians(130 + 90))

    cam_data = bpy.data.cameras.new("cam"); cam_data.lens = LENS; cam_data.sensor_width = 36
    cam = bpy.data.objects.new("cam", cam_data); scene.collection.objects.link(cam); scene.camera = cam
    cam.location = Vector(CAM_LOC)
    cam.rotation_euler = (Vector(CAM_TARGET) - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()      # else cam.matrix_world is still the default and every box lands mid-picture
    obj_from("campole", [cylinder(CAM_LOC[0] + 0.3, CAM_LOC[1] + 0.3, 0, 0.14, CAM_LOC[2] - 0.4, M["metal"], axis="z")])

    engines = scene.render.bl_rna.properties["engine"].enum_items.keys()
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = WIDTH, HEIGHT, 100
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = True
    scene.eevee.use_shadows = True
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass                                  # look names differ between Blender versions
    scene.view_settings.exposure = EXPOSURE
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 92

    # ------------------------------------------------------------------ drive, box, render
    def corners(cls, x, y, yaw):
        l, w = sizes.get(cls, sizes["car"])
        h = HEIGHTS.get(cls, 1.5)
        c, s = math.cos(yaw), math.sin(yaw)
        out = []
        for dx in (-w / 2, w / 2):
            for dy in (-l / 2, l / 2):
                for z in (0.0, h):
                    out.append(Vector((x + dx * c - dy * s, y + dx * s + dy * c, z)))
        return out

    def project(pts):
        uv = [world_to_camera_view(scene, cam, p) for p in pts]
        if any(p.z <= 0.5 for p in uv):
            return None
        xs = [p.x * WIDTH for p in uv]
        ys = [(1 - p.y) * HEIGHT for p in uv]
        x1, y1 = max(0.0, min(xs)), max(0.0, min(ys))
        x2, y2 = min(WIDTH - 1.0, max(xs)), min(HEIGHT - 1.0, max(ys))
        if x2 - x1 < 3 or y2 - y1 < 3:
            return None
        return [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)]

    road = []
    for x, y in ((0, 6), (7, 6), (7, 130), (0, 130)):
        p = world_to_camera_view(scene, cam, Vector((x, y, 0)))
        road.append([int(p.x * WIDTH), int((1 - p.y) * HEIGHT)])

    FRAMES.mkdir(exist_ok=True)
    yaw, prev_v, boxes = {}, {}, []
    dt = data["dt"]
    todo = [preview] if preview is not None else range(len(frames))
    for k, f in enumerate(frames):
        present = set()
        frame_boxes = {}
        for cid, cls, color, x, y, v, crashed in f:
            o = cars[cid]
            present.add(cid)
            if cid in yaw and o.get("px") is not None:
                dx, dy = x - o["px"], y - o["py"]
                if math.hypot(dx, dy) > 1e-3:
                    yaw[cid] = math.atan2(-dx, dy)
            else:
                yaw.setdefault(cid, 0.0 if v >= 0 else math.pi)
            o["px"], o["py"] = x, y
            a = yaw[cid] + ((0.09 if cid % 2 else -0.06) if crashed else 0.0)   # crashed cars end up skewed
            braking = v < prev_v.get(cid, v) - 0.02 or abs(v) < 0.3
            prev_v[cid] = v
            blink = crashed and int(k * dt * 3) % 2 == 0                         # hazard lights
            tails[cid].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = \
                12.0 if (braking and not crashed) or blink else 0.5
            o.location, o.rotation_euler = (x, y, 0.0), (0, 0, a)
            o.hide_render = False
            box_ = project(corners(cls, x, y, a))
            if box_:
                frame_boxes[str(cid)] = box_
        for cid, o in cars.items():
            if cid not in present:
                o.hide_render = True
                o["px"] = None
        boxes.append(frame_boxes)
        if k in todo:
            path = (CLIPS / "cam03_preview.jpg") if preview is not None else FRAMES / f"{k:05d}.jpg"
            if preview is not None or not path.exists():
                scene.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                print(f"RENDERED {k}/{len(frames)}", flush=True)
        if preview is not None and k >= preview:
            break
    if preview is None:
        BOXES.write_text(json.dumps({"width": WIDTH, "height": HEIGHT, "road": road, "frames": boxes}),
                         encoding="utf-8")
        print(f"wrote {BOXES}")


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
    except ImportError:
        outside_blender()
    else:
        in_blender()
