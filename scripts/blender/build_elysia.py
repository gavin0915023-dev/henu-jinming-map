"""
Blender 4.5 game-character builder for Elysia (Herrscher of Human: Ego).
v2 artist-refined sculpt:
  - Soft heart-oval anime head, delicate V-chin, subtle button nose, ellipsoid smooth normals
  - Lush overlapping S-curved sakura-pink hair waves, soft curved bangs, asymmetric crystal-wing headpiece
  - Seamless sculpted shoulders, softly bent graceful A-pose arms, refined hands & crystal heels
  - Haute-couture sweetheart corset (zero poke-through!), seamlessly gathered bell-flared pleated
    tulle underskirt, overlapping sculpted petal overskirt, curved swallowtail gossamer train & veil
  - Explicitly outward-wound normals + clean separate back-face-only colored ink outlines (no self-shadow!)
  - Blink & Smile Shape Keys + 60-bone humanoid & flowing cloth/hair Armature -> assets/avatar/elysia.glb
"""
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import elysia_textures as et

OUT_GLB = os.path.join(REPO, 'assets', 'avatar', 'elysia.glb')
RENDER_DIR = os.environ.get('ELYSIA_RENDER_DIR', '')


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(hex_str, alpha=1.0):
    h = hex_str.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha)


def make_bpy_image(name, arr_rgba):
    h, w, _ = arr_rgba.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=True)
    img.colorspace_settings.name = 'sRGB'
    img.pixels.foreach_set(arr_rgba.astype('float32').ravel())
    img.pack()
    return img


def make_material(name, base_hex='#ffffff', image=None, roughness=0.72, metallic=0.0,
                  alpha_blend=False, double_sided=False, unlit=False, is_outline=False):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')

    if is_outline:
        # True inverted-hull anime ink outline:
        # Back-facing shell (after Solidify flip) renders crisp colored ink; front-facing side is culled.
        # Using Emission + Backface Culling exports cleanly as KHR_materials_unlit in glTF 2.0!
        emit = nt.nodes.new('ShaderNodeEmission')
        emit.inputs['Color'].default_value = hex_rgba(base_hex)
        emit.inputs['Strength'].default_value = 1.0
        nt.links.new(emit.outputs['Emission'], out.inputs['Surface'])
        mat.use_backface_culling = True
        if hasattr(mat, 'shadow_method'):
            mat.shadow_method = 'NONE'
        return mat

    if unlit:
        emit = nt.nodes.new('ShaderNodeEmission')
        emit.inputs['Strength'].default_value = 1.0
        if image is not None:
            tex = nt.nodes.new('ShaderNodeTexImage')
            tex.image = image
            nt.links.new(tex.outputs['Color'], emit.inputs['Color'])
        else:
            emit.inputs['Color'].default_value = hex_rgba(base_hex)
        nt.links.new(emit.outputs['Emission'], out.inputs['Surface'])
        return mat

    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['Metallic'].default_value = metallic
    if 'Specular IOR Level' in bsdf.inputs:
        bsdf.inputs['Specular IOR Level'].default_value = 0.22
    if image is not None:
        tex = nt.nodes.new('ShaderNodeTexImage')
        tex.image = image
        nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        if alpha_blend:
            nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
            if hasattr(mat, 'blend_method'):
                mat.blend_method = 'BLEND'
            if hasattr(mat, 'shadow_method'):
                mat.shadow_method = 'NONE'
    else:
        bsdf.inputs['Base Color'].default_value = hex_rgba(base_hex)
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    return mat


def ensure_outward_normals(bm, axis_fn=None):
    """
    Guarantee every face normal points strictly OUTWARD from axis_fn(face_center).
    Prevents bmesh.recalc_face_normals from flipping open cloth/skirt surfaces inward!
    """
    bm.normal_update()
    if axis_fn is None:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return
    flipped = []
    for f in bm.faces:
        c = f.calc_center_median()
        ref = axis_fn(c)
        if f.normal.dot(c - ref) < 0.0:
            flipped.append(f)
    if flipped:
        bmesh.ops.reverse_faces(bm, faces=flipped)
    bm.normal_update()


def create_mesh_obj(name, bm, mat=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        mesh.polygons.foreach_set('use_smooth', [True] * len(mesh.polygons))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def add_inverted_outline(obj, outline_mat, thickness=0.0020):
    """
    Create a separate clean inverted-hull outline mesh (visible_shadow=False so it NEVER
    casts dark shadow acne onto the character's face or dress!). Returns the outline object.
    """
    out_mesh = obj.data.copy()
    out_mesh.materials.clear()
    out_mesh.materials.append(outline_mat)
    out_obj = bpy.data.objects.new(obj.name + '_Outline', out_mesh)
    bpy.context.collection.objects.link(out_obj)
    out_obj.visible_shadow = False

    # Push vertices outward along smooth vertex normals & flip polygon winding so only silhouette shows!
    bm = bmesh.new()
    bm.from_mesh(out_mesh)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thickness
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(out_mesh)
    bm.free()
    out_mesh.polygons.foreach_set('use_smooth', [True] * len(out_mesh.polygons))
    return out_obj


def build_loft_tube(rings, closed_u=True, cap_start=False, cap_end=False,
                    uv_v_range=(0.0, 1.0), uv_u_scale=1.0, axis_fn=None):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new('UVMap')
    n_rings = len(rings)
    m = len(rings[0])
    v_grid = [[bm.verts.new(p) for p in r] for r in rings]

    v0, v1 = uv_v_range
    for ri in range(n_rings - 1):
        va = v0 + (v1 - v0) * (ri / max(1, n_rings - 1))
        vb = v0 + (v1 - v0) * ((ri + 1) / max(1, n_rings - 1))
        u_count = m if closed_u else (m - 1)
        for ci in range(u_count):
            cn = (ci + 1) % m
            ua = (ci / u_count) * uv_u_scale
            ub = ((ci + 1) / u_count) * uv_u_scale
            try:
                f = bm.faces.new([v_grid[ri][ci], v_grid[ri][cn], v_grid[ri + 1][cn], v_grid[ri + 1][ci]])
                f.loops[0][uv_layer].uv = (ua, va)
                f.loops[1][uv_layer].uv = (ub, va)
                f.loops[2][uv_layer].uv = (ub, vb)
                f.loops[3][uv_layer].uv = (ua, vb)
            except ValueError:
                pass

    if cap_start and closed_u:
        vc = bm.verts.new(sum(rings[0], Vector()) / m)
        for ci in range(m):
            cn = (ci + 1) % m
            try:
                f = bm.faces.new([vc, v_grid[0][cn], v_grid[0][ci]])
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5, v0)
            except ValueError:
                pass
    if cap_end and closed_u:
        vc = bm.verts.new(sum(rings[-1], Vector()) / m)
        for ci in range(m):
            cn = (ci + 1) % m
            try:
                f = bm.faces.new([vc, v_grid[-1][ci], v_grid[-1][cn]])
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5, v1)
            except ValueError:
                pass

    ensure_outward_normals(bm, axis_fn)
    return bm


def merge_bmesh(target_bm, sub_bm):
    tmp = bpy.data.meshes.new('_tmp_merge')
    sub_bm.to_mesh(tmp)
    sub_bm.free()
    target_bm.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)


def eval_cubic(pts, t):
    u = 1.0 - t
    return (u ** 3) * pts[0] + 3 * (u ** 2) * t * pts[1] + 3 * u * (t ** 2) * pts[2] + (t ** 3) * pts[3]


def build_ribbon_strand(ctrl_pts, width_fn, thick_fn, steps=20, profile='diamond',
                        roll_fn=None, uv_v_dir=(1.0, 0.0), ref_center=None):
    pts = [Vector(p) for p in ctrl_pts]
    ts = [i / steps for i in range(steps + 1)]
    centers = [eval_cubic(pts, t) for t in ts]
    tangents = []
    for i in range(steps + 1):
        d = (centers[1] - centers[0]) if i == 0 else ((centers[-1] - centers[-2]) if i == steps else (centers[i + 1] - centers[i - 1]))
        tangents.append(d.normalized() if d.length > 1e-6 else Vector((0, 0, -1)))

    rc = Vector(ref_center) if ref_center is not None else Vector((0.0, 0.0, 1.54))
    rings = []
    for c, tg, t in zip(centers, tangents, ts):
        out = c - rc
        if out.length < 1e-4:
            out = Vector((0.0, -1.0, 0.0))
        out = out - tg * out.dot(tg)
        if out.length < 1e-4:
            out = Vector((0.0, -1.0, 0.0)).cross(tg)
        out.normalize()
        side = tg.cross(out).normalized()
        if roll_fn is not None:
            ang = roll_fn(t)
            ca, sa = math.cos(ang), math.sin(ang)
            side, out = side * ca + out * sa, -side * sa + out * ca

        w = max(0.0008, width_fn(t))
        th = max(0.0006, thick_fn(t))
        if profile == 'diamond':
            # Lush softly curved anime hair lock cross-section (smooth pillowy manga locks!)
            prof = [
                (0.0, th * 1.05),
                (w * 0.55, th * 0.78),
                (w * 0.96, th * 0.12),
                (w * 0.70, -th * 0.45),
                (0.0, -th * 0.62),
                (-w * 0.70, -th * 0.45),
                (-w * 0.96, th * 0.12),
                (-w * 0.55, th * 0.78),
            ]
        else:
            prof = [
                (-w, 0.0),
                (-w * 0.5, th * 0.55),
                (0.0, th * 0.80),
                (w * 0.5, th * 0.55),
                (w, 0.0),
                (w * 0.5, -th * 0.35),
                (0.0, -th * 0.45),
                (-w * 0.5, -th * 0.35),
            ]
        rings.append([c + side * px + out * py for (px, py) in prof])

    return build_loft_tube(rings, closed_u=True, cap_start=True, cap_end=True, uv_v_range=uv_v_dir)


# ==============================================================================
# 1. SOFT HEART-OVAL ANIME HEAD + SUBTLE BUTTON NOSE + ELLIPSOID NORMALS + EARS
# ==============================================================================
def build_anime_head(mats):
    n_lat, n_lon = 48, 60
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new('UVMap')
    hc = Vector((0.0, 0.004, 1.490))  # Natural anime collarbone-to-chin ratio (~7cm neck!)
    verts_grid = []

    for i in range(n_lat + 1):
        phi = math.pi * (i / n_lat)  # 0 chin/bottom -> pi crown/top
        sp, cp = math.sin(phi), math.cos(phi)
        row = []
        for j in range(n_lon):
            theta = 2.0 * math.pi * (j / n_lon)  # 0 front (-Y), +pi/2 left (+X)
            st, ct = math.sin(theta), math.cos(theta)

            # Classic Honkai 3rd anime head proportions: sleek 0.087m half-width, cute heart-oval!
            x = sp * st * 0.087
            y = -sp * ct * 0.095
            z = -cp * 0.098

            # Graceful anime cheek-to-chin V-taper (eliminates chubby round egg bottom!)
            if z < 0.002:
                t_low = min(1.0, (0.002 - z) / 0.100)
                front_b = max(0.0, ct)
                # Smoothly narrow lower jaw starting right below cheekbones -> delicate softly rounded V-chin!
                jaw_narrow = 1.0 - 0.34 * (t_low ** 1.25) - 0.14 * front_b * (t_low ** 1.55)
                x *= max(0.30, jaw_narrow)
                # Keep front chin gracefully projecting forward & lift under-chin cleanly (no double-chin shelf!)
                if ct > 0:
                    y -= 0.009 * (t_low ** 1.35) * (ct ** 1.8)
                    z += 0.006 * (t_low ** 2.2) * (1.0 - ct)
                else:
                    y *= (1.0 - 0.28 * (t_low ** 1.2))
                    z += 0.016 * (t_low ** 1.6) * (-ct)

            # Full soft anime cranium dome above brow line
            if z > 0.008:
                t_up = min(1.0, (z - 0.008) / 0.092)
                x *= (1.0 + 0.045 * math.sin(t_up * math.pi))
                if ct < 0:
                    y += 0.016 * t_up * (-ct)
                z += 0.008 * (t_up ** 1.3)

            # Subtle, clean anime facial relief (soft cheeks, tiny cute nose, delicate lips)
            if ct > 0.22:
                face_zone = (ct - 0.22) / 0.78
                y += 0.005 * (face_zone ** 1.8) * math.exp(-((z + 0.008) / 0.058) ** 2)

                for side in (-1.0, 1.0):
                    dc = math.hypot((x - side * 0.040) / 0.026, (z + 0.024) / 0.022)
                    if dc < 1.3:
                        y -= 0.0034 * math.exp(-dc * dc * 1.8)

                # Subtle delicate button nose tip aligned with nose ink line (z_rel = -0.028)
                dnx = abs(x) / 0.008
                dnz = (z + 0.028) / 0.011
                if dnx < 1.8 and -1.4 < dnz < 1.8:
                    y -= 0.0044 * math.exp(-(dnx ** 2) * 1.6) * math.exp(-(dnz ** 2) * 2.0)

                # Soft subtle lip cushion aligned with smile line (z_rel = -0.054)
                dlx = abs(x) / 0.017
                if dlx < 1.6:
                    lx = math.exp(-(dlx ** 2) * 1.8)
                    y -= 0.0020 * lx * math.exp(-((z + 0.052) / 0.0065) ** 2)
                    y -= 0.0023 * lx * math.exp(-((z + 0.059) / 0.007) ** 2)

            row.append(bm.verts.new(hc + Vector((x, y, z))))
        verts_grid.append(row)

    def face_uv(co):
        rel = co - hc
        if rel.y < 0.012:
            # Classic anime facial mapping: eyes at z_rel=-0.004, nose at -0.032, mouth at -0.056, chin at -0.095!
            u = 0.5 + rel.x / 0.168
            v = 0.520 + rel.z / 0.190
            return (max(0.02, min(0.98, u)), max(0.02, min(0.98, v)))
        return (0.05, 0.90)

    for i in range(n_lat):
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            try:
                f = bm.faces.new([verts_grid[i][j], verts_grid[i][jn], verts_grid[i + 1][jn], verts_grid[i + 1][j]])
                for lp in f.loops:
                    lp[uv_layer].uv = face_uv(lp.vert.co)
            except ValueError:
                pass

    ensure_outward_normals(bm, lambda c: hc)
    head_obj = create_mesh_obj('Elysia_Head', bm, mats['Mat_Face'], smooth=True)

    # Transfer smooth studio-ellipsoid custom split normals (slightly lower center keeps chin luminous!)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=36, ring_count=28, radius=1.0, location=(0.0, 0.012, 1.476))
    proxy = bpy.context.active_object
    proxy.scale = (0.095, 0.105, 0.108)
    bpy.ops.object.transform_apply(scale=True)
    proxy.data.polygons.foreach_set('use_smooth', [True] * len(proxy.data.polygons))

    dt = head_obj.modifiers.new('AnimeNormals', 'DATA_TRANSFER')
    dt.object = proxy
    dt.use_loop_data = True
    dt.data_types_loops = {'CUSTOM_NORMAL'}
    dt.loop_mapping = 'NEAREST_POLYNOR'
    bpy.context.view_layer.objects.active = head_obj
    head_obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=dt.name)
    head_obj.select_set(False)
    bpy.data.objects.remove(proxy, do_unlink=True)

    # Separate ultra-thin soft rose-plum face contour outline (zero shadow casting!)
    head_out = add_inverted_outline(head_obj, mats['Mat_Outline_Skin'], thickness=0.0014)

    # Blink & Smile Shape Keys on Head
    head_obj.shape_key_add(name='Basis')
    sk_blink = head_obj.shape_key_add(name='Blink')
    sk_smile = head_obj.shape_key_add(name='Smile')
    for idx, v in enumerate(head_obj.data.vertices):
        rel = v.co - hc
        if rel.y < -0.02:
            for side in (-1.0, 1.0):
                dx = (rel.x - side * 0.028) / 0.021
                dz = (rel.z - 0.002) / 0.013
                if dx * dx + dz * dz < 1.2 and rel.z > -0.012:
                    w = math.exp(-(dx * dx + dz * dz) * 1.4)
                    sk_blink.data[idx].co.z -= 0.006 * w
            if abs(rel.x) < 0.036 and -0.068 < rel.z < -0.034:
                w = math.exp(-((abs(rel.x) - 0.014) / 0.015) ** 2) * math.exp(-((rel.z + 0.052) / 0.014) ** 2)
                sk_smile.data[idx].co.z += 0.0026 * w

    # Iconic delicate pointed elf ears peeking warmly from her pink hair
    bm_ears = bmesh.new()
    for side in (-1.0, 1.0):
        pts = [
            Vector((side * 0.084, 0.006, 1.466)),
            Vector((side * 0.102, 0.014, 1.472)),
            Vector((side * 0.120, 0.024, 1.481)),
            Vector((side * 0.136, 0.036, 1.490)),
        ]
        merge_bmesh(bm_ears, build_ribbon_strand(
            pts,
            width_fn=lambda t: 0.014 * (1.0 - t) ** 0.72 + 0.0012,
            thick_fn=lambda t: 0.006 * (1.0 - t) ** 0.75 + 0.0010,
            steps=12, profile='diamond', roll_fn=lambda t, s=side: s * 0.32
        ))
    ears_obj = create_mesh_obj('Elysia_ElfEars', bm_ears, mats['Mat_Skin'], smooth=True)
    ears_out = add_inverted_outline(ears_obj, mats['Mat_Outline_Skin'], thickness=0.0013)

    return head_obj, head_out, ears_obj, ears_out


# ==============================================================================
# 2. LUSH LAYERED WAVY ANIME HAIR + ASYMMETRIC CRYSTAL-FEATHER CLIP + CURVED VEIL
# ==============================================================================
def build_elysia_hair(mats):
    bm_hair = bmesh.new()
    dz = -0.040  # Aligns smoothly with lowered natural head height (hc.z = 1.490)

    # 1. Full lush smooth cranium hair volume dome (12 hemispherical rings -> silky round crown!)
    cap_rings = []
    n_c = 40
    cap_levels = []
    for k in range(12):
        # phi from 0.08 (top crown) to 1.85 (lower occiput)
        phi = 0.08 + (1.85 - 0.08) * (k / 11.0)
        z = (1.540 + dz) + math.cos(phi) * 0.112
        r_lat = math.sin(phi)
        rx = max(0.012, r_lat * 0.106)
        ry = max(0.012, r_lat * 0.110)
        y_off = 0.008 + max(0.0, (k - 5) / 6.0) * 0.022
        cap_levels.append((z, rx, ry, y_off))
    for z, rx, ry, y_off in cap_levels:
        ring = []
        for j in range(n_c):
            a = 2.0 * math.pi * (j / n_c)
            st, ct = math.sin(a), math.cos(a)
            z_adj = z
            rad = 1.0
            if ct > 0.22 and z < 1.590 + dz:
                f = (ct - 0.22) / 0.78
                z_adj = z + (1.594 + dz - z) * (f ** 1.05) * 0.94
                rad = 0.97
            ring.append(Vector((st * rx * rad, -ct * ry * rad + y_off, z_adj)))
        cap_rings.append(ring)
    merge_bmesh(bm_hair, build_loft_tube(
        cap_rings, closed_u=True, cap_start=True, uv_v_range=(1.0, 0.45), uv_u_scale=2.0,
        axis_fn=lambda c: Vector((0.0, 0.01, 1.50))
    ))

    # 2. SOFT FEATHERY SIDE-SWEPT ANIME BANGS (unified crown part, razor-soft tapered tips!)
    bangs_spec = [
        # (x0, x1, x2, x3, z_end, w_max, y_front)
        (-0.004, -0.014, -0.024, -0.032, 1.530 + dz, 0.018, -0.102),
        ( 0.006,  0.016,  0.024,  0.020, 1.533 + dz, 0.017, -0.103),
        (-0.014, -0.034, -0.048, -0.056, 1.524 + dz, 0.021, -0.098),
        ( 0.018,  0.038,  0.054,  0.062, 1.522 + dz, 0.021, -0.097),
        (-0.028, -0.058, -0.074, -0.082, 1.510 + dz, 0.023, -0.090),
        ( 0.030,  0.060,  0.076,  0.084, 1.508 + dz, 0.023, -0.089),
        (-0.044, -0.076, -0.090, -0.092, 1.488 + dz, 0.024, -0.076),
        ( 0.044,  0.076,  0.090,  0.092, 1.488 + dz, 0.024, -0.076),
        (-0.002,  0.004,  0.008,  0.003, 1.536 + dz, 0.011, -0.105),
        ( 0.008, -0.002, -0.009, -0.011, 1.539 + dz, 0.010, -0.104),
    ]
    for x0, x1, x2, x3, z_end, wmax, yf in bangs_spec:
        pts = [
            (x0 * 0.40, -0.024, 1.646 + dz),
            (x1, yf, 1.608 + dz),
            (x2, yf * 0.99, 1.564 + dz),
            (x3, yf * 0.89, z_end),
        ]
        merge_bmesh(bm_hair, build_ribbon_strand(
            pts,
            width_fn=lambda t, wm=wmax: wm * (0.42 + 0.72 * math.sin(math.pi * t) ** 0.75) * max(0.03, 1.0 - 0.96 * (t ** 2.0)),
            thick_fn=lambda t, wm=wmax: wm * 0.30 * max(0.04, 1.0 - 0.92 * (t ** 1.5)),
            steps=18, profile='diamond', ref_center=(0.0, 0.0, 1.50)
        ))

    # Playful delicate curved ahoge curl
    merge_bmesh(bm_hair, build_ribbon_strand(
        [(0.004, -0.004, 1.646 + dz), (0.018, -0.012, 1.684 + dz), (0.046, -0.004, 1.688 + dz), (0.064, 0.008, 1.660 + dz)],
        width_fn=lambda t: 0.0075 * max(0.05, 1.0 - 0.92 * t),
        thick_fn=lambda t: 0.0038 * max(0.05, 1.0 - 0.90 * t),
        steps=14, profile='diamond', ref_center=(0.0, 0.0, 1.50)
    ))

    # 3. SOFT S-CURLED FACE-FRAMING CHEEK LOCKS (hugging jawline gracefully, curling playfully out!)
    for side in (-1.0, 1.0):
        merge_bmesh(bm_hair, build_ribbon_strand(
            [
                (side * 0.064, -0.030, 1.616 + dz),
                (side * 0.094, -0.046, 1.500 + dz),
                (side * 0.070, -0.066, 1.388 + dz),
                (side * 0.118, -0.072, 1.245 + dz),
            ],
            width_fn=lambda t: 0.026 * (0.68 + 0.44 * math.sin(math.pi * t)) * max(0.04, 1.0 - 0.95 * (t ** 2.1)),
            thick_fn=lambda t: 0.011 * max(0.05, 1.0 - 0.88 * t),
            steps=24, profile='diamond', roll_fn=lambda t, s=side: s * (0.28 - 0.62 * t), ref_center=(0.0, 0.0, 1.50)
        ))
        merge_bmesh(bm_hair, build_ribbon_strand(
            [
                (side * 0.080, -0.004, 1.606 + dz),
                (side * 0.114, -0.012, 1.472 + dz),
                (side * 0.112, -0.028, 1.330 + dz),
                (side * 0.175 + 0.028, 0.006, 1.175 + dz),
            ],
            width_fn=lambda t: 0.024 * (0.72 + 0.40 * math.sin(math.pi * t)) * max(0.04, 1.0 - 0.95 * (t ** 2.1)),
            thick_fn=lambda t: 0.010 * max(0.05, 1.0 - 0.88 * t),
            steps=24, profile='diamond', roll_fn=lambda t, s=side: s * 0.35 * math.sin(t * math.pi * 1.2), ref_center=(0.0, 0.0, 1.50)
        ))

    # 4. LUSH CONTINUOUS WAVY BACK HAIR CURTAIN + GRACEFUL S-CURVED FLOWING CURLS!
    nh_v, nh_u = 24, 32
    back_rings = []
    for iv in range(nh_v + 1):
        t = iv / nh_v
        z_base = (1.592 + dz) - 0.72 * (t ** 0.98)
        span = 1.18 + 0.34 * math.sin(t * math.pi * 0.85)
        r_x = 0.102 + 0.145 * (t ** 1.05) + 0.028 * math.sin(t * math.pi * 2.0)
        r_y = 0.102 + 0.090 * (t ** 1.02) + 0.036 * (t ** 1.8)
        breeze_x = 0.068 * (t ** 1.55)
        ring = []
        for iu in range(nh_u + 1):
            s = (iu / nh_u) * 2.0 - 1.0
            ang = s * span
            st, ct = math.sin(ang), math.cos(ang)
            flute = 0.018 * math.cos(s * math.pi * 5.0 + t * 2.4) * (t ** 1.1)
            # Soft rounded V-wavy lower contour (no jagged sawtooth!)
            hem_curve = (0.075 * (abs(s) ** 1.45) + 0.018 * math.cos(s * math.pi * 3.0)) * (t ** 1.7)
            x = st * (r_x + flute) + breeze_x
            y = ct * (r_y + flute) + 0.018 + 0.038 * t
            z = z_base + hem_curve
            ring.append(Vector((x, y, z)))
        back_rings.append(ring)
    merge_bmesh(bm_hair, build_loft_tube(
        back_rings, closed_u=False, uv_v_range=(0.95, 0.04), uv_u_scale=2.0,
        axis_fn=lambda c: Vector((0.0, -0.02, c.z))
    ))

    # 8 Flowing S-curled breezy outer wave strands sweeping harmonically in the wind!
    for k in range(8):
        u = (k / 7.0) * 2.0 - 1.0
        ang = u * 1.08
        sx = math.sin(ang) * 0.098
        sy = math.cos(ang) * 0.100 + 0.020
        breeze = 0.095 + 0.032 * math.sin(k * 1.6)
        curl_mid = sx * 1.65 + breeze * 0.45 + 0.025 * math.cos(k * 2.1)
        curl_tip = sx * 2.55 + breeze * 1.18 + (0.055 if u >= 0 else -0.015)
        z_end = (0.83 + dz) + 0.13 * (abs(u) ** 1.3) + 0.03 * math.sin(k * 2.1)
        pts = [
            (sx * 0.82, sy * 0.86, 1.610 + dz),
            (sx * 1.30 + breeze * 0.22, sy * 1.36 + 0.036, 1.375 + dz),
            (curl_mid, sy * 1.74 + 0.090, 1.085 + dz),
            (curl_tip, sy * 1.65 + 0.155, z_end),
        ]
        merge_bmesh(bm_hair, build_ribbon_strand(
            pts,
            width_fn=lambda t: 0.032 * (0.68 + 0.42 * math.sin(math.pi * t) ** 0.75) * max(0.04, 1.0 - 0.94 * (t ** 2.2)),
            thick_fn=lambda t: 0.013 * max(0.05, 1.0 - 0.86 * t),
            steps=24, profile='diamond',
            roll_fn=lambda t, uk=u: uk * 0.35 + 0.35 * math.sin(t * math.pi * 1.8),
            ref_center=(0.0, 0.0, 1.50)
        ))

    hair_obj = create_mesh_obj('Elysia_Hair', bm_hair, mats['Mat_Hair'], smooth=True)
    hair_out = add_inverted_outline(hair_obj, mats['Mat_Outline_Hair'], thickness=0.0014)

    # 5. DELICATE ASYMMETRIC CRYSTAL-FEATHER & ROSE HEADPIECE (left temple!)
    bm_wing = bmesh.new()
    feather_defs = [
        ([(0.084, -0.022, 1.590 + dz), (0.124, -0.008, 1.628 + dz), (0.156, 0.018, 1.660 + dz), (0.172, 0.038, 1.678 + dz)], 0.017),
        ([(0.088, -0.010, 1.576 + dz), (0.128,  0.012, 1.600 + dz), (0.162, 0.040, 1.620 + dz), (0.180, 0.062, 1.632 + dz)], 0.014),
        ([(0.082, -0.030, 1.570 + dz), (0.114, -0.024, 1.594 + dz), (0.140, -0.006, 1.612 + dz), (0.152, 0.010, 1.622 + dz)], 0.011),
    ]
    for fpts, fw in feather_defs:
        merge_bmesh(bm_wing, build_ribbon_strand(
            fpts,
            width_fn=lambda t, w0=fw: w0 * (0.45 + 0.85 * math.sin(math.pi * t) ** 0.75) * max(0.05, 1.0 - 0.92 * (t ** 2.2)),
            thick_fn=lambda t: 0.0038 * max(0.06, 1.0 - 0.8 * t),
            steps=14, profile='diamond', ref_center=(0.0, 0.0, 1.50)
        ))
    band_pts = [(-0.090, -0.015, 1.592 + dz), (-0.046, -0.076, 1.642 + dz), (0.046, -0.076, 1.642 + dz), (0.090, -0.015, 1.592 + dz)]
    merge_bmesh(bm_wing, build_ribbon_strand(
        band_pts, lambda t: 0.005 + 0.003 * math.sin(math.pi * t), lambda t: 0.0028, steps=20, profile='ribbon', ref_center=(0.0, 0.0, 1.50)
    ))
    acc_obj = create_mesh_obj('Elysia_Headpiece', bm_wing, mats['Mat_Crystal'], smooth=True)
    acc_out = add_inverted_outline(acc_obj, mats['Mat_Outline_Dress'], thickness=0.0011)

    # 6. GRACEFUL CURVED SWALLOWTAIL TRANSLUCENT HEAD VEIL
    bm_veil = bmesh.new()
    for idx_v, (x_start, spread, vlen, drift) in enumerate([(0.078, 0.14, 0.56, 0.078), (0.042, 0.11, 0.44, 0.028)]):
        nv, nu = 18, 14
        vrings = []
        for iv in range(nv + 1):
            t = iv / nv
            env = math.sin(min(1.0, 0.12 + t * 0.88) * math.pi * 0.94) ** 0.65
            half_w = 0.018 + spread * env
            xc = x_start + drift * (t ** 1.15) - (0.04 if idx_v == 1 else -0.06) * t
            yc = 0.028 + 0.24 * (t ** 0.90) + 0.04 * math.sin(t * math.pi)
            zc = (1.590 + dz) - vlen * (t ** 1.05)
            ring = []
            for iu in range(nu + 1):
                s = (iu / nu) * 2.0 - 1.0
                ripple = 0.016 * (t ** 1.15) * math.sin(s * math.pi * 2.4 + t * 4.0 + idx_v)
                tip_drop = 0.045 * (1.0 - s * s) * (t ** 1.5)
                ring.append(Vector((xc + s * half_w * 0.88, yc + abs(s) * 0.025 * t + ripple, zc - tip_drop)))
            vrings.append(ring)
        merge_bmesh(bm_veil, build_loft_tube(
            vrings, closed_u=False, uv_v_range=(1.0, 0.0),
            axis_fn=lambda c: Vector((0.0, -0.1, c.z))
        ))
    veil_obj = create_mesh_obj('Elysia_Veil', bm_veil, mats['Mat_Sheer'], smooth=True)

    return hair_obj, hair_out, acc_obj, acc_out, veil_obj


# ==============================================================================
# 3. GRACEFUL ANIME BODY, SEAMLESS SHOULDERS, BENT ARMS, LEGS & HEELS
# ==============================================================================
def build_anime_body(mats):
    # ---- NECK, COLLARBONES & UPPER TORSO (skin; chest tucked inside corset so ZERO poke-through!) ----
    torso_levels = [
        (0.840, 0.114, 0.090, 0.008, 0.000),
        (0.900, 0.120, 0.092, 0.006, 0.000),
        (0.965, 0.094, 0.074, 0.002, 0.000),
        (1.030, 0.078, 0.060, 0.000, 0.000),  # tucked cleanly inside corset waist (0.090)
        (1.095, 0.088, 0.068, -0.002, 0.006),
        (1.165, 0.104, 0.078, -0.006, 0.022), # cleanly inside corset bust -> ZERO Z-fighting!
        (1.225, 0.104, 0.074, -0.002, 0.012),
        (1.278, 0.126, 0.068, 0.003, 0.000),  # graceful collarbones & chest
        (1.318, 0.136, 0.055, 0.004, 0.000),  # seamless shoulder bridge
        (1.340, 0.040, 0.038, 0.005, 0.000),  # delicate slender neck base
        (1.374, 0.029, 0.029, 0.006, 0.000),  # natural anime neck length (~6.5cm!)
        (1.414, 0.031, 0.031, 0.006, 0.000),  # tucked cleanly behind jaw!
    ]
    n_t = 36
    rings = []
    for z, rx, ry, yo, bust in torso_levels:
        ring = []
        for j in range(n_t):
            a = 2.0 * math.pi * (j / n_t)
            st, ct = math.sin(a), math.cos(a)
            x = st * rx
            y = -ct * ry + yo
            if bust > 0 and ct > 0.1:
                y -= bust * math.exp(-((abs(st) - 0.42) / 0.34) ** 2) * (ct ** 1.3)
            ring.append(Vector((x, y, z)))
        rings.append(ring)
    bm_torso = build_loft_tube(rings, closed_u=True, cap_start=True, cap_end=True,
                               uv_v_range=(0.50, 0.98), axis_fn=lambda c: Vector((0.0, 0.002, c.z)))
    torso_obj = create_mesh_obj('Elysia_Torso', bm_torso, mats['Mat_Skin'], smooth=True)
    torso_out = add_inverted_outline(torso_obj, mats['Mat_Outline_Skin'], thickness=0.0014)

    # ---- SEAMLESS SHOULDERS, GENTLY BENT GRACEFUL ARMS & DELICATE POISED HANDS ----
    bm_arms = bmesh.new()
    bm_gloves = bmesh.new()

    def tube_from_path(path_spec, segs=18, uv_r=(0.55, 0.85)):
        trings = []
        centers = [p[0] for p in path_spec]
        for idx, (pt, rx, ry) in enumerate(path_spec):
            tg = (centers[1] - pt).normalized() if idx == 0 else ((pt - centers[-2]).normalized() if idx == len(path_spec) - 1 else (centers[idx + 1] - centers[idx - 1]).normalized())
            up = Vector((0.0, 0.0, 1.0))
            fwd = tg.cross(up)
            if fwd.length < 1e-4:
                fwd = Vector((0.0, -1.0, 0.0))
            fwd.normalize()
            nrm = fwd.cross(tg).normalized()
            trings.append([pt + fwd * (math.cos(2 * math.pi * j / segs) * rx) + nrm * (math.sin(2 * math.pi * j / segs) * ry) for j in range(segs)])

        def nearest_c(pos):
            return min(centers, key=lambda c: (c - pos).length_squared)

        return build_loft_tube(trings, closed_u=True, cap_start=True, cap_end=True, uv_v_range=uv_r, axis_fn=nearest_c)

    for side in (-1.0, 1.0):
        # Rounded deltoid tucked seamlessly into shoulder + gentle feminine A-pose elbow curve!
        sh_in = Vector((side * 0.105, 0.004, 1.304))
        sh = Vector((side * 0.140, 0.006, 1.300))
        el = Vector((side * 0.258, 0.022, 1.108))
        wr = Vector((side * 0.362, -0.020, 0.928))
        hd = Vector((side * 0.400, -0.036, 0.874))

        u_pts = [
            (sh_in, 0.036, 0.036),
            (sh, 0.038, 0.037),
            (sh.lerp(el, 0.26), 0.034, 0.033),
            (sh.lerp(el, 0.56), 0.030, 0.029),
        ]
        g_pts = [
            (sh.lerp(el, 0.50), 0.032, 0.031),
            (sh.lerp(el, 0.78), 0.028, 0.027),
            (el, 0.027, 0.026),
            (el.lerp(wr, 0.36), 0.026, 0.025),
            (el.lerp(wr, 0.74), 0.021, 0.020),
            (wr, 0.017, 0.015),
            (wr.lerp(hd, 0.46), 0.022, 0.012),
            (wr.lerp(hd, 0.85), 0.020, 0.010),
            (hd, 0.015, 0.008),
        ]
        merge_bmesh(bm_arms, tube_from_path(u_pts, segs=18, uv_r=(0.72, 0.92)))
        merge_bmesh(bm_gloves, tube_from_path(g_pts, segs=18, uv_r=(0.55, 0.92)))

        # Soft gracefully poised anime fingers (delicately grouped & softly curved — NOT stiff forks!)
        hand_dir = (hd - wr).normalized()
        palm_in = Vector((-side * 0.50, -0.78, -0.25)).normalized()
        palm_side = hand_dir.cross(palm_in).normalized()
        finger_specs = [
            (-0.011, 0.042, 0.0044, 0.30),
            (-0.003, 0.046, 0.0045, 0.42),
            ( 0.005, 0.043, 0.0042, 0.52),
            ( 0.012, 0.034, 0.0038, 0.58),
        ]
        for off_s, flen, frad, curl in finger_specs:
            base = wr.lerp(hd, 0.88) + palm_side * (off_s * side)
            p1 = base + hand_dir * (flen * 0.46) + palm_in * (flen * 0.16 * curl)
            p2 = base + hand_dir * (flen * 0.84) + palm_in * (flen * 0.44 * curl)
            p3 = base + hand_dir * (flen * 1.00) + palm_in * (flen * 0.72 * curl)
            merge_bmesh(bm_gloves, build_ribbon_strand(
                [base, p1, p2, p3],
                width_fn=lambda t, r0=frad: r0 * (1.0 - 0.36 * t),
                thick_fn=lambda t, r0=frad: r0 * 0.88 * (1.0 - 0.38 * t),
                steps=6, profile='diamond', ref_center=wr
            ))
        th0 = wr.lerp(hd, 0.48) + palm_side * (-0.014 * side) + palm_in * 0.007
        th3 = th0 + hand_dir * 0.032 + palm_in * 0.018 + palm_side * (-0.010 * side)
        merge_bmesh(bm_gloves, build_ribbon_strand(
            [th0, th0.lerp(th3, 0.45), th0.lerp(th3, 0.78), th3],
            width_fn=lambda t: 0.0048 * (1.0 - 0.32 * t),
            thick_fn=lambda t: 0.0042 * (1.0 - 0.32 * t),
            steps=5, profile='diamond', ref_center=wr
        ))

    arms_obj = create_mesh_obj('Elysia_UpperArms', bm_arms, mats['Mat_Skin'], smooth=True)
    arms_out = add_inverted_outline(arms_obj, mats['Mat_Outline_Skin'], thickness=0.0014)
    gloves_obj = create_mesh_obj('Elysia_OperaGloves', bm_gloves, mats['Mat_Dress'], smooth=True)
    gloves_out = add_inverted_outline(gloves_obj, mats['Mat_Outline_Dress'], thickness=0.0014)

    # ---- GRACEFUL LONG ANIME LEGS + LACE STOCKINGS + CRYSTAL HEELS ----
    bm_legs = bmesh.new()
    bm_shoes = bmesh.new()
    for side in (-1.0, 1.0):
        leg_profile = [
            (0.875, side * 0.068, 0.006, 0.066, 0.072),
            (0.790, side * 0.073, 0.004, 0.064, 0.068),
            (0.705, side * 0.071, 0.002, 0.058, 0.060),
            (0.595, side * 0.068, 0.000, 0.050, 0.052),
            (0.495, side * 0.065, -0.004, 0.041, 0.043),
            (0.410, side * 0.064, 0.005, 0.044, 0.047),
            (0.315, side * 0.063, 0.009, 0.043, 0.046),
            (0.210, side * 0.062, 0.006, 0.031, 0.034),
            (0.115, side * 0.062, 0.004, 0.024, 0.027),
            (0.052, side * 0.062, -0.012, 0.025, 0.037),
        ]
        n_l = 24
        lrings = [[Vector((xo + math.sin(2*math.pi*j/n_l)*rx, yo - math.cos(2*math.pi*j/n_l)*ry, z)) for j in range(n_l)] for (z, xo, yo, rx, ry) in leg_profile]
        merge_bmesh(bm_legs, build_loft_tube(
            lrings, closed_u=True, cap_start=True, cap_end=True, uv_v_range=(0.58, 0.01),
            axis_fn=lambda c, s=side: Vector((s * 0.065, 0.0, c.z))
        ))

        shoe_rings = [
            [Vector((side * 0.062 + math.sin(2*math.pi*j/16)*0.026, 0.025 - math.cos(2*math.pi*j/16)*0.020, 0.095)) for j in range(16)],
            [Vector((side * 0.062 + math.sin(2*math.pi*j/16)*0.030, -0.012 - math.cos(2*math.pi*j/16)*0.046, 0.050)) for j in range(16)],
            [Vector((side * 0.062 + math.sin(2*math.pi*j/16)*0.030, -0.044 - math.cos(2*math.pi*j/16)*0.060, 0.022)) for j in range(16)],
            [Vector((side * 0.062 + math.sin(2*math.pi*j/16)*0.023, -0.070 - math.cos(2*math.pi*j/16)*0.048, 0.004)) for j in range(16)],
        ]
        merge_bmesh(bm_shoes, build_loft_tube(
            shoe_rings, closed_u=True, cap_start=True, cap_end=True, uv_v_range=(0.85, 0.05),
            axis_fn=lambda c, s=side: Vector((s * 0.062, -0.02, c.z))
        ))
        heel_rings = [
            [Vector((side * 0.062 + math.sin(2*math.pi*j/10)*0.010, 0.022 - math.cos(2*math.pi*j/10)*0.011, 0.054)) for j in range(10)],
            [Vector((side * 0.062 + math.sin(2*math.pi*j/10)*0.007, 0.025 - math.cos(2*math.pi*j/10)*0.008, 0.000)) for j in range(10)],
        ]
        merge_bmesh(bm_shoes, build_loft_tube(
            heel_rings, closed_u=True, cap_start=True, cap_end=True,
            axis_fn=lambda c, s=side: Vector((s * 0.062, 0.024, c.z))
        ))

    legs_obj = create_mesh_obj('Elysia_Legs', bm_legs, mats['Mat_Body'], smooth=True)
    legs_out = add_inverted_outline(legs_obj, mats['Mat_Outline_Skin'], thickness=0.0014)
    shoes_obj = create_mesh_obj('Elysia_Shoes', bm_shoes, mats['Mat_Dress'], smooth=True)
    shoes_out = add_inverted_outline(shoes_obj, mats['Mat_Outline_Dress'], thickness=0.0014)

    return torso_obj, torso_out, arms_obj, arms_out, gloves_obj, gloves_out, legs_obj, legs_out, shoes_obj, shoes_out


# ==============================================================================
# 4. HAUTE-COUTURE SEAMLESS FLOWING LAYERED PETAL GOWN & SWALLOWTAIL TRAIN
# ==============================================================================
def build_elysia_gown(mats):
    # ---- 1. TAILORED SWEETHEART CORSET BODICE (clean outward clearance -> ZERO poke-through!) ----
    bodice_levels = [
        (0.992, 0.092, 0.074, 0.000, 0.000),
        (1.030, 0.089, 0.071, 0.000, 0.000),  # slender waist gathering point!
        (1.095, 0.102, 0.081, -0.003, 0.012),
        (1.165, 0.120, 0.092, -0.009, 0.038), # lush contoured sweetheart bust
        (1.225, 0.117, 0.086, -0.005, 0.024),
        (1.258, 0.114, 0.078, -0.001, 0.010),
    ]
    n_b = 44
    brings = []
    for ri, (z, rx, ry, yo, bust) in enumerate(bodice_levels):
        ring = []
        is_top = (ri == len(bodice_levels) - 1)
        for j in range(n_b):
            a = 2.0 * math.pi * (j / n_b)
            st, ct = math.sin(a), math.cos(a)
            x = st * rx
            y = -ct * ry + yo
            z_cur = z
            if bust > 0 and ct > 0.1:
                y -= bust * math.exp(-((abs(st) - 0.42) / 0.34) ** 2) * (ct ** 1.2)
            if is_top:
                if ct > 0:
                    z_cur += 0.015 * math.sin(abs(a) * 2.0) - 0.026 * (ct ** 4.0)
                else:
                    z_cur -= 0.040 * ((-ct) ** 2.2)
            ring.append(Vector((x, y, z_cur)))
        brings.append(ring)
    bm_dress = build_loft_tube(brings, closed_u=True, uv_v_range=(0.56, 0.96), uv_u_scale=1.0,
                               axis_fn=lambda c: Vector((0.0, 0.0, c.z)))

    # ---- 2. SEAMLESSLY GATHERED PLEATED INNER TULLE UNDERSKIRT (graceful S-bell drape + soft wind!) ----
    n_u_sk, n_v_sk = 72, 22
    sk_rings = []
    for iv in range(n_v_sk + 1):
        t = iv / n_v_sk  # 0 gathered smoothly at waist (r=0.089!) -> 1 airy scalloped hem
        # Natural graceful cloth bell curve: hugs waist smoothly then blooms outward softly!
        flare_x = 0.089 + 0.075 * (t ** 1.15) + 0.215 * (t ** 1.75)
        flare_y = 0.071 + 0.070 * (t ** 1.15) + 0.195 * (t ** 1.75)
        z_base = 1.024 - 0.465 * (t ** 0.94)
        wind_x = 0.036 * (t ** 1.85)
        wind_y = 0.030 * (t ** 1.75)
        ring = []
        for j in range(n_u_sk):
            a = 2.0 * math.pi * (j / n_u_sk)
            st, ct = math.sin(a), math.cos(a)
            pleat = (
                0.024 * math.cos(a * 12.0 + 0.38 * t)
                + 0.012 * math.sin(a * 7.0 - 0.85 * t + 0.5)
                + 0.006 * math.cos(a * 20.0 + 1.1)
            ) * (t ** 1.35)
            hem_flow = (-0.048 * ct + 0.022 * math.sin(a * 2.0 + 0.4)) * (t ** 1.35)
            scallop_z = 0.011 * math.cos(a * 12.0) * (t ** 2.2)
            x = st * (flare_x + pleat) + wind_x
            y = -ct * (flare_y + pleat) + wind_y + 0.008 * t
            z = z_base - hem_flow + scallop_z
            ring.append(Vector((x, y, z)))
        sk_rings.append(ring)
    merge_bmesh(bm_dress, build_loft_tube(
        sk_rings, closed_u=True, uv_v_range=(0.82, 0.02), uv_u_scale=2.0,
        axis_fn=lambda c: Vector((0.0, 0.0, c.z))
    ))

    # ---- 3. GRACEFUL SEAMLESS SCALLOPED PETAL OVERSKIRT (6 overlapping blooming petals, zero waist shelf!) ----
    petal_angles = [
        ( 0.64, 0.55, 0.44, 0.042,  0.028),
        (-0.64, 0.55, 0.44, 0.042,  0.018),
        ( 1.52, 0.58, 0.51, 0.068,  0.042),
        (-1.52, 0.58, 0.51, 0.068,  0.016),
        ( 2.42, 0.62, 0.58, 0.085,  0.038),
        (-2.42, 0.62, 0.58, 0.085,  0.022),
    ]
    for p_idx, (a0, half_sp, plen, f_ext, wb) in enumerate(petal_angles):
        p_rings = []
        nu_p, nv_p = 16, 18
        layer_off = 0.006 + (p_idx % 2) * 0.008
        for iv in range(nv_p + 1):
            t = iv / nv_p
            width_env = math.sin(min(1.0, 0.14 + t * 0.86) * math.pi * 0.90) ** 0.54
            span = half_sp * (0.58 + 0.55 * width_env)
            # Starts tightly gathered right at waist (r=0.092), then blossoms gracefully outward!
            rx_b = 0.091 + layer_off * (0.3 + 0.7 * t) + (0.092 + f_ext * 0.4) * (t ** 1.12) + (0.225 + f_ext * 0.6) * (t ** 1.75)
            ry_b = 0.074 + layer_off * (0.3 + 0.7 * t) + (0.086 + f_ext * 0.4) * (t ** 1.12) + (0.205 + f_ext * 0.6) * (t ** 1.75)
            ring = []
            for iu in range(nu_p + 1):
                s = (iu / nu_p) * 2.0 - 1.0
                ang = a0 + s * span
                st, ct = math.sin(ang), math.cos(ang)
                cup = (0.024 * (1.0 - s * s) + 0.012 * math.sin(s * math.pi * 2.0 + t * 2.5)) * (t ** 1.35)
                petal_curve_z = 0.72 + 0.28 * (math.cos(s * math.pi * 0.5) ** 1.35)
                x = st * (rx_b + cup) + (0.042 + wb) * (t ** 1.8)
                y = -ct * (ry_b + cup) + 0.036 * (t ** 1.7)
                z = 1.028 - plen * (t ** 0.94) * petal_curve_z + 0.024 * (t ** 2.3) * (1.0 - s * s)
                ring.append(Vector((x, y, z)))
            p_rings.append(ring)
        merge_bmesh(bm_dress, build_loft_tube(
            p_rings, closed_u=False, uv_v_range=(0.86, 0.01), uv_u_scale=0.5,
            axis_fn=lambda c: Vector((0.0, 0.0, c.z))
        ))

    dress_obj = create_mesh_obj('Elysia_Gown', bm_dress, mats['Mat_Dress'], smooth=True)
    dress_out = add_inverted_outline(dress_obj, mats['Mat_Outline_Dress'], thickness=0.0020)

    # ---- 4. TWIN SWALLOWTAIL IRIDESCENT GOSSAMER TRAINS + DELICATE OFF-SHOULDER PETAL SLEEVES ----
    bm_sheer = bmesh.new()
    for side in (-1.0, 1.0):
        nv_tr, nu_tr = 24, 16
        tr_rings = []
        for iv in range(nv_tr + 1):
            t = iv / nv_tr
            x_c = side * (0.042 + 0.255 * (t ** 0.90)) + 0.074 * (t ** 1.55)
            y_c = 0.082 + 0.23 * (t ** 0.92) + 0.14 * (t ** 1.85) + 0.042 * math.sin(t * math.pi * 1.4)
            z_c = 1.015 - 0.83 * (t ** 1.02)
            # Graceful swallowtail leaf silhouette tapering to an elegant flowing point!
            half_w = 0.028 + 0.165 * (math.sin(min(1.0, t * 0.95) * math.pi) ** 0.72)
            ring = []
            for iu in range(nu_tr + 1):
                s = (iu / nu_tr) * 2.0 - 1.0
                wave = 0.024 * (t ** 1.2) * math.sin(s * math.pi * 2.0 + t * 4.5 + side * 0.8)
                twist = side * 0.28 * t
                tip_curve = 0.055 * (1.0 - s * s) * (t ** 1.6)
                ring.append(Vector((
                    x_c + s * half_w * math.cos(twist),
                    y_c + s * half_w * math.sin(twist) * 0.55 + wave,
                    z_c - tip_curve
                )))
            tr_rings.append(ring)
        merge_bmesh(bm_sheer, build_loft_tube(
            tr_rings, closed_u=False, uv_v_range=(1.0, 0.0),
            axis_fn=lambda c: Vector((0.0, -0.2, c.z))
        ))

        # Delicate off-shoulder translucent ruffled sleeves hugging upper arms seamlessly
        sh_a = Vector((side * 0.168, 0.008, 1.266))
        arm_dir = Vector((side * 0.118, 0.016, -0.192)).normalized()
        sl_rings = []
        for iv in range(8):
            t = iv / 7.0
            r = 0.039 + 0.022 * (t ** 0.9)
            c_pt = sh_a + arm_dir * (t * 0.085)
            ring = []
            for j in range(22):
                a = 2.0 * math.pi * (j / 22.0)
                ruffle = 0.007 * math.sin(a * 8.0) * t
                ring.append(c_pt + Vector((math.cos(a) * (r + ruffle) * 0.65, math.sin(a) * (r + ruffle), 0.005 * math.cos(a * 8.0) * t)))
            sl_rings.append(ring)
        merge_bmesh(bm_sheer, build_loft_tube(
            sl_rings, closed_u=True, uv_v_range=(0.95, 0.10),
            axis_fn=lambda c, s=side: Vector((s * 0.18, 0.01, c.z))
        ))
    sheer_obj = create_mesh_obj('Elysia_GossamerTrain', bm_sheer, mats['Mat_Sheer'], smooth=True)

    # ---- 5. ORCHID-VIOLET WAIST BOW, FLUTTERING RIBBONS & GOLD CRYSTAL JEWELRY ----
    bm_rib = bmesh.new()
    for side in (-1.0, 1.0):
        # Back waist double bow loop
        merge_bmesh(bm_rib, build_ribbon_strand(
            [(0.0, 0.080, 1.020), (side * 0.118, 0.145, 1.060), (side * 0.148, 0.148, 0.972), (0.0, 0.084, 1.008)],
            lambda t: 0.014 + 0.025 * math.sin(math.pi * t), lambda t: 0.005, steps=16, profile='ribbon'
        ))
        # Long curling silk streamer flowing gracefully in breeze
        merge_bmesh(bm_rib, build_ribbon_strand(
            [(side * 0.022, 0.086, 1.008), (side * 0.148 + 0.032, 0.168, 0.835),
             (side * 0.215 + 0.072, 0.205, 0.605), (side * 0.262 + 0.118, 0.255, 0.405)],
            lambda t: 0.017 * (0.65 + 0.55 * t) * (1.0 - 0.58 * (t ** 3)), lambda t: 0.0032,
            steps=20, profile='ribbon', roll_fn=lambda t, s=side: s * 0.65 * math.sin(t * math.pi * 1.4)
        ))
        # Side hip accent ribbon
        merge_bmesh(bm_rib, build_ribbon_strand(
            [(side * 0.084, -0.052, 1.020), (side * 0.164 + 0.016, -0.072, 0.882),
             (side * 0.228 + 0.036, -0.035, 0.722), (side * 0.270 + 0.060, 0.022, 0.588)],
            lambda t: 0.011 * (0.8 + 0.4 * math.sin(t * math.pi)) * (1.0 - 0.6 * (t ** 2.5)), lambda t: 0.0025,
            steps=16, profile='ribbon', roll_fn=lambda t, s=side: s * 0.75 * t
        ))
    # Delicate neck choker ribbon (fitted snugly to natural shorter neck!)
    merge_bmesh(bm_rib, build_ribbon_strand(
        [(-0.033, 0.002, 1.356), (-0.018, -0.031, 1.352), (0.018, -0.031, 1.352), (0.033, 0.002, 1.356)],
        lambda t: 0.0055, lambda t: 0.0025, steps=14, profile='ribbon'
    ))
    # Sweetheart neckline lavender bow + dainty left-temple sakura-violet ribbon accent!
    for side in (-1.0, 1.0):
        merge_bmesh(bm_rib, build_ribbon_strand(
            [(0.0, -0.106, 1.224), (side * 0.048, -0.118, 1.242), (side * 0.056, -0.112, 1.202), (0.0, -0.106, 1.220)],
            lambda t: 0.008 + 0.012 * math.sin(math.pi * t), lambda t: 0.0032, steps=12, profile='ribbon'
        ))
        merge_bmesh(bm_rib, build_ribbon_strand(
            [(0.084, -0.022, 1.544), (0.098 + side * 0.022, -0.032, 1.558 + side * 0.008),
             (0.108 + side * 0.026, -0.026, 1.532), (0.084, -0.022, 1.540)],
            lambda t: 0.007 + 0.010 * math.sin(math.pi * t), lambda t: 0.003, steps=10, profile='ribbon'
        ))
    rib_obj = create_mesh_obj('Elysia_Ribbons', bm_rib, mats['Mat_Violet'], smooth=True)
    rib_out = add_inverted_outline(rib_obj, mats['Mat_Outline_Dress'], thickness=0.0014)

    # Gold sculpted waist belt + sternum & choker crystal diamonds
    bm_gold = bmesh.new()
    belt_pts = [Vector((math.sin(2*math.pi*j/36)*0.095, -math.cos(2*math.pi*j/36)*0.077, 1.024 - 0.014*math.cos(2*math.pi*j/36))) for j in range(36)]
    belt_rings = [[Vector((p.x * (1.03 if k == 1 else 1.0), p.y * (1.03 if k == 1 else 1.0), p.z + dz)) for p in belt_pts] for k, dz in enumerate((-0.009, 0.0, 0.009))]
    merge_bmesh(bm_gold, build_loft_tube(belt_rings, closed_u=True, axis_fn=lambda c: Vector((0.0, 0.0, c.z))))

    for cy, cz, sc in [(-0.108, 1.224, 0.016), (-0.084, 1.012, 0.018), (-0.034, 1.345, 0.008), (-0.026, 1.544, 0.012)]:
        b_dia = bmesh.new()
        bmesh.ops.create_icosphere(b_dia, subdivisions=1, radius=sc)
        for v in b_dia.verts:
            v.co.x *= 0.72
            v.co.y *= 0.42
            v.co.z *= 1.30
            v.co += Vector((0.088 if cz > 1.48 else 0.0, cy, cz))
        merge_bmesh(bm_gold, b_dia)
    gold_obj = create_mesh_obj('Elysia_Jewelry', bm_gold, mats['Mat_Gold'], smooth=True)
    gold_out = add_inverted_outline(gold_obj, mats['Mat_Outline_Dress'], thickness=0.0011)

    return dress_obj, dress_out, sheer_obj, rib_obj, rib_out, gold_obj, gold_out


# ==============================================================================
# 5. FULL 58-BONE GAME ARMATURE + CLEAN WEIGHTING (FOR BOTH MESHES & OUTLINES!)
# ==============================================================================
def build_armature_and_skin(groups):
    arm_data = bpy.data.armatures.new('Elysia_Rig')
    arm_obj = bpy.data.objects.new('Elysia_Armature', arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent_name=None):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent_name and parent_name in eb:
            b.parent = eb[parent_name]
        return b

    add_bone('hips', (0, 0.004, 0.90), (0, 0.004, 1.01))
    add_bone('spine', (0, 0.002, 1.01), (0, 0.000, 1.16), 'hips')
    add_bone('chest', (0, 0.000, 1.16), (0, 0.002, 1.33), 'spine')
    add_bone('neck', (0, 0.004, 1.325), (0, 0.004, 1.390), 'chest')
    add_bone('head', (0, 0.004, 1.390), (0, 0.004, 1.610), 'neck')

    for side, tag in [(1.0, 'left'), (-1.0, 'right')]:
        add_bone(f'{tag}_shoulder', (side * 0.050, 0.003, 1.304), (side * 0.140, 0.006, 1.300), 'chest')
        add_bone(f'{tag}_upper_arm', (side * 0.140, 0.006, 1.300), (side * 0.258, 0.022, 1.108), f'{tag}_shoulder')
        add_bone(f'{tag}_lower_arm', (side * 0.258, 0.022, 1.108), (side * 0.362, -0.020, 0.928), f'{tag}_upper_arm')
        add_bone(f'{tag}_hand', (side * 0.362, -0.020, 0.928), (side * 0.415, -0.040, 0.860), f'{tag}_lower_arm')

    for side, tag in [(1.0, 'left'), (-1.0, 'right')]:
        add_bone(f'{tag}_upper_leg', (side * 0.068, 0.005, 0.875), (side * 0.065, -0.004, 0.495), 'hips')
        add_bone(f'{tag}_lower_leg', (side * 0.065, -0.004, 0.495), (side * 0.062, 0.004, 0.115), f'{tag}_upper_leg')
        add_bone(f'{tag}_foot', (side * 0.062, 0.004, 0.115), (side * 0.062, -0.075, 0.015), f'{tag}_lower_leg')

    skirt_dirs = [
        ('skirt_f', 0.0), ('skirt_fl', 0.78), ('skirt_fr', -0.78),
        ('skirt_l', 1.57), ('skirt_r', -1.57),
        ('skirt_bl', 2.36), ('skirt_br', -2.36), ('skirt_b', math.pi),
    ]
    for sname, ang in skirt_dirs:
        sx, sy = math.sin(ang), -math.cos(ang)
        p0, p1, p2 = (sx * 0.10, sy * 0.09, 1.00), (sx * 0.20, sy * 0.19, 0.77), (sx * 0.30, sy * 0.29, 0.53)
        add_bone(f'{sname}_1', p0, p1, 'hips')
        add_bone(f'{sname}_2', p1, p2, f'{sname}_1')

    for side, tag in [(1.0, 'l'), (-1.0, 'r')]:
        t0, t1, t2, t3 = (side * 0.055, 0.095, 1.00), (side * 0.155, 0.210, 0.73), (side * 0.240, 0.320, 0.46), (side * 0.310, 0.430, 0.20)
        add_bone(f'ribbon_train_{tag}_1', t0, t1, 'hips')
        add_bone(f'ribbon_train_{tag}_2', t1, t2, f'ribbon_train_{tag}_1')
        add_bone(f'ribbon_train_{tag}_3', t2, t3, f'ribbon_train_{tag}_2')

    for side, tag in [(1.0, 'l'), (-1.0, 'r')]:
        add_bone(f'veil_{tag}_1', (side * 0.055, 0.045, 1.59), (side * 0.135, 0.175, 1.32), 'head')
        add_bone(f'veil_{tag}_2', (side * 0.135, 0.175, 1.32), (side * 0.215, 0.305, 1.05), f'veil_{tag}_1')

    hair_chains = [
        ('hair_back_c', [(0.00, 0.105, 1.56), (0.02, 0.160, 1.30), (0.04, 0.210, 1.05), (0.06, 0.250, 0.80)]),
        ('hair_back_l', [(0.08, 0.080, 1.56), (0.14, 0.135, 1.30), (0.20, 0.185, 1.05), (0.25, 0.225, 0.82)]),
        ('hair_back_r', [(-0.08, 0.080, 1.56), (-0.12, 0.135, 1.30), (-0.16, 0.185, 1.05), (-0.20, 0.225, 0.82)]),
        ('hair_side_l', [(0.095, -0.042, 1.54), (0.110, -0.058, 1.38), (0.145, -0.052, 1.21)]),
        ('hair_side_r', [(-0.095, -0.042, 1.54), (-0.110, -0.058, 1.38), (-0.145, -0.052, 1.21)]),
    ]
    for hname, hpts in hair_chains:
        prev = 'head'
        for idx in range(len(hpts) - 1):
            bn = f'{hname}_{idx + 1}'
            add_bone(bn, hpts[idx], hpts[idx + 1], prev)
            prev = bn

    bpy.ops.object.mode_set(mode='OBJECT')

    def smooth_blend(val, a, b):
        t = max(0.0, min(1.0, (val - a) / (b - a + 1e-6)))
        return t * t * (3.0 - 2.0 * t)

    def set_weights(objs, weight_fn):
        for obj in objs:
            obj.parent = arm_obj
            mod = obj.modifiers.new('Armature', 'ARMATURE')
            mod.object = arm_obj
            vg_cache = {}
            for idx, v in enumerate(obj.data.vertices):
                wmap = weight_fn(v.co)
                # Keep top 4 influences strictly so glTF 2.0 export has ZERO truncation warnings!
                top4 = sorted(((k, w) for k, w in wmap.items() if w > 0.005), key=lambda x: -x[1])[:4]
                tot = sum(w for _, w in top4)
                if tot <= 1e-6:
                    top4 = [('hips', 1.0)]
                    tot = 1.0
                for bname, w in top4:
                    vg = vg_cache.get(bname)
                    if vg is None:
                        vg = obj.vertex_groups.get(bname) or obj.vertex_groups.new(name=bname)
                        vg_cache[bname] = vg
                    vg.add([idx], w / tot, 'REPLACE')

    def torso_w(co):
        z = co.z
        if z > 1.44:
            return {'head': 1.0}
        if z < 1.01:
            t = smooth_blend(z, 0.94, 1.01)
            return {'hips': 1.0 - t, 'spine': t}
        if z < 1.18:
            t = smooth_blend(z, 1.06, 1.18)
            return {'spine': 1.0 - t, 'chest': t}
        if z < 1.335:
            t = smooth_blend(z, 1.285, 1.335)
            return {'chest': 1.0 - t, 'neck': t}
        t = smooth_blend(z, 1.365, 1.405)
        return {'neck': 1.0 - t, 'head': t}

    def arm_w(co):
        side = 1.0 if co.x >= 0 else -1.0
        tag = 'left' if side > 0 else 'right'
        sh = Vector((side * 0.140, 0.006, 1.300))
        el = Vector((side * 0.258, 0.022, 1.108))
        wr = Vector((side * 0.362, -0.020, 0.928))
        d_el = (co - sh).dot((el - sh).normalized()) / (el - sh).length
        d_wr = (co - el).dot((wr - el).normalized()) / (wr - el).length
        if d_el < 0.85:
            t = smooth_blend(d_el, -0.10, 0.16)
            return {f'{tag}_shoulder': 1.0 - t, f'{tag}_upper_arm': t}
        if d_wr < 0.86:
            t = smooth_blend(d_el, 0.85, 1.15)
            return {f'{tag}_upper_arm': 1.0 - t, f'{tag}_lower_arm': t}
        t = smooth_blend(d_wr, 0.86, 1.06)
        return {f'{tag}_lower_arm': 1.0 - t, f'{tag}_hand': t}

    def leg_w(co):
        tag = 'left' if co.x >= 0 else 'right'
        z = co.z
        if z > 0.81:
            t = smooth_blend(0.89 - z, 0.0, 0.08)
            return {'hips': 1.0 - t, f'{tag}_upper_leg': t}
        if z > 0.45:
            t = smooth_blend(0.53 - z, 0.0, 0.08)
            return {f'{tag}_upper_leg': 1.0 - t, f'{tag}_lower_leg': t}
        t = smooth_blend(0.145 - z, 0.0, 0.06)
        return {f'{tag}_lower_leg': 1.0 - t, f'{tag}_foot': t}

    def hair_w(co):
        if co.z > 1.495:
            return {'head': 1.0}
        if co.y < -0.015:
            tag = 'l' if co.x >= 0 else 'r'
            t1 = smooth_blend(1.495 - co.z, 0.0, 0.14)
            t2 = smooth_blend(1.34 - co.z, 0.0, 0.15)
            return {'head': 1.0 - t1, f'hair_side_{tag}_1': t1 * (1.0 - t2), f'hair_side_{tag}_2': t1 * t2}
        wl = smooth_blend(co.x, 0.02, 0.14)
        wr = smooth_blend(-co.x, 0.02, 0.14)
        wc = max(0.05, 1.0 - wl - wr)
        t1 = smooth_blend(1.50 - co.z, 0.0, 0.16)
        t2 = smooth_blend(1.26 - co.z, 0.0, 0.22)
        t3 = smooth_blend(1.02 - co.z, 0.0, 0.22)
        w = {'head': 1.0 - t1}
        for tag, hw in [('l', wl), ('c', wc), ('r', wr)]:
            if hw > 0.02:
                w[f'hair_back_{tag}_1'] = hw * t1 * (1.0 - t2)
                w[f'hair_back_{tag}_2'] = hw * t1 * t2 * (1.0 - t3)
                w[f'hair_back_{tag}_3'] = hw * t1 * t2 * t3
        return w

    def veil_w(co):
        tag = 'l' if co.x >= 0 else 'r'
        t1 = smooth_blend(1.54 - co.z, 0.0, 0.16)
        t2 = smooth_blend(1.28 - co.z, 0.0, 0.22)
        return {'head': 1.0 - t1, f'veil_{tag}_1': t1 * (1.0 - t2), f'veil_{tag}_2': t1 * t2}

    def gown_w(co):
        if co.z >= 1.005:
            return torso_w(co)
        ang = math.atan2(co.x, -co.y)
        t1 = smooth_blend(1.015 - co.z, 0.0, 0.12)
        t2 = smooth_blend(0.78 - co.z, 0.0, 0.20)
        w = {'hips': 1.0 - t1}
        ang_w = {}
        for sname, sang in skirt_dirs:
            d = abs(math.atan2(math.sin(ang - sang), math.cos(ang - sang)))
            if d < 1.10:
                ang_w[sname] = math.cos(d / 1.10 * math.pi * 0.5) ** 2.0
        tot_a = sum(ang_w.values()) or 1.0
        for sname, aw in ang_w.items():
            f = aw / tot_a
            w[f'{sname}_1'] = f * t1 * (1.0 - t2)
            w[f'{sname}_2'] = f * t1 * t2
        return w

    def sheer_w(co):
        if co.z > 1.12:
            return arm_w(co)
        tag = 'l' if co.x >= 0 else 'r'
        t1 = smooth_blend(1.01 - co.z, 0.0, 0.14)
        t2 = smooth_blend(0.74 - co.z, 0.0, 0.20)
        t3 = smooth_blend(0.48 - co.z, 0.0, 0.20)
        return {'hips': 1.0 - t1, f'ribbon_train_{tag}_1': t1 * (1.0 - t2),
                f'ribbon_train_{tag}_2': t1 * t2 * (1.0 - t3), f'ribbon_train_{tag}_3': t1 * t2 * t3}

    set_weights(groups['head'], lambda co: {'head': 1.0})
    set_weights(groups['hair'], hair_w)
    set_weights(groups['veil'], veil_w)
    set_weights(groups['torso'], torso_w)
    set_weights(groups['arms'], arm_w)
    set_weights(groups['legs'], leg_w)
    set_weights(groups['gown'], gown_w)
    set_weights(groups['sheer'], sheer_w)
    set_weights(groups['ribbons'], lambda co: {'head': 1.0} if co.z > 1.48 else ({'neck': 0.85, 'chest': 0.15} if co.z > 1.28 else (torso_w(co) if co.z > 1.08 else (gown_w(co) if co.y < 0 else sheer_w(co)))))
    return arm_obj


def render_blender_previews(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items.keys() else 'BLENDER_EEVEE'
    scene.render.resolution_x = 900
    scene.render.resolution_y = 1100
    scene.view_settings.view_transform = 'Standard'

    world = bpy.data.worlds.new('Studio')
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs['Color'].default_value = hex_rgba('#514866')
        bg.inputs['Strength'].default_value = 1.45

    for name, loc, energy, col in [
        ('Key', (-1.2, -2.5, 2.2), 3.2, '#fff8f4'),
        ('Fill', (2.0, -1.8, 1.5), 1.8, '#f5e8ff'),
        ('Rim', (0.4, 2.5, 2.1), 2.0, '#ffe4f6'),
    ]:
        ldata = bpy.data.lights.new(name, 'SUN')
        ldata.energy = energy
        ldata.color = hex_rgba(col)[:3]
        if hasattr(ldata, 'use_shadow'):
            ldata.use_shadow = False  # Clean anime studio lighting without harsh self-shadow acne!
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        lobj.rotation_euler = (Vector((0, 0, 1.1)) - lobj.location).to_track_quat('-Z', 'Y').to_euler()

    cam_data = bpy.data.cameras.new('Cam')
    cam_data.lens = 68
    cam_obj = bpy.data.objects.new('Cam', cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    shots = [
        ('01_face_closeup.png', (-0.06, -0.66, 1.495), (0.0, 0.0, 1.485)),
        ('02_front_full.png',   (-0.35, -3.10, 0.96), (0.0, 0.0, 0.87)),
        ('03_three_quarter.png', (1.18, -2.70, 0.99), (0.0, 0.0, 0.87)),
        ('04_back_skirt.png',   (0.55,  2.90, 0.98), (0.0, 0.0, 0.86)),
    ]
    for fname, loc, tgt in shots:
        cam_obj.location = Vector(loc)
        cam_obj.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(out_dir, fname)
        bpy.ops.render.render(write_still=True)
        print('Rendered preview:', fname)

    for obj in list(bpy.data.objects):
        if obj.type in ('CAMERA', 'LIGHT'):
            bpy.data.objects.remove(obj, do_unlink=True)


def main():
    clear_scene()
    print('Generating high-resolution anime textures...')
    tex_face = make_bpy_image('tex_face', et.generate_face_texture(1024))
    tex_hair = make_bpy_image('tex_hair', et.generate_hair_texture(1024))
    tex_dress = make_bpy_image('tex_dress', et.generate_dress_texture(1024))
    tex_sheer = make_bpy_image('tex_sheer', et.generate_sheer_texture(1024))
    tex_body = make_bpy_image('tex_body', et.generate_body_texture(1024))

    mats = {
        'Mat_Face': make_material('Mat_Face', image=tex_face, roughness=0.82),
        'Mat_Skin': make_material('Mat_Skin', base_hex='#fde9df', roughness=0.78),
        'Mat_Body': make_material('Mat_Body', image=tex_body, roughness=0.74),
        'Mat_Hair': make_material('Mat_Hair', image=tex_hair, roughness=0.58, double_sided=True),
        'Mat_Dress': make_material('Mat_Dress', image=tex_dress, roughness=0.64, double_sided=True),
        'Mat_Sheer': make_material('Mat_Sheer', image=tex_sheer, roughness=0.38, alpha_blend=True, double_sided=True),
        'Mat_Violet': make_material('Mat_Violet', base_hex='#aa88ea', roughness=0.52, double_sided=True),
        'Mat_Crystal': make_material('Mat_Crystal', base_hex='#eaf6ff', roughness=0.25, double_sided=True),
        'Mat_Gold': make_material('Mat_Gold', base_hex='#f2d48a', roughness=0.30, metallic=0.45),
        'Mat_Outline_Skin': make_material('Mat_Outline_Skin', base_hex='#8a4e68', is_outline=True),
        'Mat_Outline_Hair': make_material('Mat_Outline_Hair', base_hex='#b55486', is_outline=True),
        'Mat_Outline_Dress': make_material('Mat_Outline_Dress', base_hex='#7d62a8', is_outline=True),
    }

    print('Sculpting Elysia v2 head, lush wavy hair, seamless body & flowing petal gown...')
    head_obj, head_out, ears_obj, ears_out = build_anime_head(mats)
    hair_obj, hair_out, acc_obj, acc_out, veil_obj = build_elysia_hair(mats)
    torso_obj, torso_out, arms_obj, arms_out, gloves_obj, gloves_out, legs_obj, legs_out, shoes_obj, shoes_out = build_anime_body(mats)
    dress_obj, dress_out, sheer_obj, rib_obj, rib_out, gold_obj, gold_out = build_elysia_gown(mats)

    groups = {
        'head': [head_obj, head_out, ears_obj, ears_out, acc_obj, acc_out],
        'hair': [hair_obj, hair_out],
        'veil': [veil_obj],
        'torso': [torso_obj, torso_out, gold_obj, gold_out],
        'arms': [arms_obj, arms_out, gloves_obj, gloves_out],
        'legs': [legs_obj, legs_out, shoes_obj, shoes_out],
        'gown': [dress_obj, dress_out],
        'sheer': [sheer_obj],
        'ribbons': [rib_obj, rib_out],
    }

    print('Building 58-bone humanoid + flowing skirt/hair/veil Armature...')
    arm_obj = build_armature_and_skin(groups)
    all_objs = [o for lst in groups.values() for o in lst]
    total_tris = sum(len(o.data.polygons) * 2 for o in all_objs)
    print(f'Built Elysia v2: {len(all_objs)} mesh objects, ~{total_tris} tris, {len(arm_obj.data.bones)} bones')

    if RENDER_DIR:
        render_blender_previews(RENDER_DIR)

    os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format='GLB',
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials='EXPORT',
        export_skins=True,
        export_morph=True,
        export_morph_normal=False,
        export_animations=False,
        export_image_format='AUTO',
    )
    print(f'Exported GLB cleanly: {OUT_GLB} ({os.path.getsize(OUT_GLB) / 1024.0:.1f} KiB)')


if __name__ == '__main__':
    main()
