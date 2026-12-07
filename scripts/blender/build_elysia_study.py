"""
Blender 4.5 game-character builder for Elysia (Herrscher of Human: Ego).
Reference study: swept bangs, long rose locks, a gathered side veil and an open-leg
white and gold costume. Exports a rigged GLB and a packed editable studio .blend.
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

sys.dont_write_bytecode = True
import elysia_study_textures as et

STUDY_DIR = os.path.join(REPO, 'verification', 'elysia-reference')
OUT_GLB = os.path.join(STUDY_DIR, 'Elysia-Ego.glb')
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
                  alpha_blend=False, double_sided=False, unlit=False, is_outline=False, fill=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.diffuse_color = hex_rgba(base_hex)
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
        nt.nodes.active = tex
        nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        if alpha_blend:
            nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
            if hasattr(mat, 'blend_method'):
                mat.blend_method = 'BLEND'
            if hasattr(mat, 'shadow_method'):
                mat.shadow_method = 'NONE'
    else:
        bsdf.inputs['Base Color'].default_value = hex_rgba(base_hex)
    if fill:
        # Printed shadows on the albedo supply part of the shading, like a cel.
        # Retain the rest of the diffuse light so the nose/cheeks still turn in 3D.
        lit = 1.0 - fill
        bsdf.inputs['Emission Strength'].default_value = fill
        if image is not None:
            # The glTF exporter recognises the RGBA Mix node and preserves
            # its constant multiply as baseColorFactor in the portable model.
            tint = nt.nodes.new('ShaderNodeMix')
            tint.data_type = 'RGBA'
            tint.blend_type = 'MULTIPLY'
            tint.inputs[0].default_value = 1.
            a, b = [sock for sock in tint.inputs if sock.type == 'RGBA' and sock.name in ('A','B')]
            b.default_value = (lit,lit,lit,1.)
            nt.links.new(tex.outputs['Color'], a)
            nt.links.new(next(sock for sock in tint.outputs if sock.type=='RGBA'), bsdf.inputs['Base Color'])
            nt.links.new(tex.outputs['Color'], bsdf.inputs['Emission Color'])
        else:
            rgba = hex_rgba(base_hex)
            bsdf.inputs['Base Color'].default_value = (*[c * lit for c in rgba[:3]], 1.)
            bsdf.inputs['Emission Color'].default_value = rgba
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    if image is not None:
        nt.nodes.active = tex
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

def smooth_blend(val, a, b):
    t = max(0., min(1., (val-a)/(b-a)))
    return t*t*(3.-2.*t)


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
    n_lat, n_lon = 64, 96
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
                jaw_narrow = 1.0 - 0.30 * (t_low ** 1.25) - 0.12 * front_b * (t_low ** 1.55)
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

            # Flatten the orbital plane, then model the sockets, bridge and muzzle on it.
            # This keeps both irises facing the viewer but leaves a readable 3/4 silhouette.
            if ct > 0.22:
                face_zone = (ct - 0.22) / 0.78
                ax = abs(x)
                def lobe(cx, cz, sx, sz):
                    return math.exp(-((ax - cx) / sx)**2 - ((z - cz) / sz)**2)
                y += face_zone * (
                    0.0040 * lobe(0.036,  0.000, 0.024, 0.011)
                    - 0.0040 * lobe(0.038,  0.014, 0.031, 0.013)
                    - 0.0064 * lobe(0.045, -0.017, 0.032, 0.023)
                    - 0.0080 * lobe(0.000, -0.011, 0.010, 0.038)
                    - 0.0130 * lobe(0.000, -0.030, 0.009, 0.011)
                    - 0.0030 * lobe(0.007, -0.032, 0.006, 0.006)
                    - 0.0060 * lobe(0.000, -0.061, 0.023, 0.015)
                    - 0.0020 * lobe(0.006, -0.060, 0.010, 0.0035)
                    - 0.0027 * lobe(0.000, -0.065, 0.015, 0.0045)
                    - 0.0110 * lobe(0.000, -0.077, 0.036, 0.020))
                # Lid rims follow the actual almond painted on the face. In
                # oblique light they sit proud of the recessed eye socket.
                xn=max(-1.,min(1.,(ax/.168-.219)/.125))
                lid=.190*(-.019+.060*(.94-.72*(xn-.08)**2-.16*xn**4+.12*xn))
                low=.190*(-.019+.060*(-.68+.64*xn*xn+.12*xn))
                orb=1.-smooth_blend(abs(ax-.0368),.015,.024)
                y-=face_zone*orb*(.0026*math.exp(-((z-lid-.002)/.0037)**2)+
                                  .0014*math.exp(-((z-low+.002)/.0042)**2))

            row.append(bm.verts.new(hc + Vector((x, y, z))))
        verts_grid.append(row)

    theta_step = math.tau / n_lon
    def face_uv(co):
        rel = co - hc
        u = 0.5 + rel.x / 0.168
        v = 0.520 + rel.z / 0.190
        return (max(0.02, min(0.98, u)), max(0.02, min(0.98, v)))

    for i in range(n_lat):
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            try:
                f = bm.faces.new([verts_grid[i][j], verts_grid[i][jn], verts_grid[i + 1][jn], verts_grid[i + 1][j]])
                # The UVs of a side/rear face must never interpolate through the eyes.
                front = math.cos(theta_step * (j + 0.5)) > -0.045
                for lp in f.loops:
                    lp[uv_layer].uv = face_uv(lp.vert.co) if front else (0.03, 0.70)
            except ValueError:
                pass

    ensure_outward_normals(bm, lambda c: hc)
    head_obj = create_mesh_obj('Elysia_Head', bm, mats['Mat_Face'], smooth=True)

    # Separate ultra-thin soft rose-plum face contour outline (zero shadow casting!)
    head_out = add_inverted_outline(head_obj, mats['Mat_Outline_Skin'], thickness=0.0014)

    # Blink & Smile Shape Keys on Head
    head_obj.shape_key_add(name='Basis')
    sk_blink = head_obj.shape_key_add(name='Blink')
    sk_smile = head_obj.shape_key_add(name='Smile')
    for idx, v in enumerate(head_obj.data.vertices):
        rel = v.co - hc
        if rel.y < -0.02:
            dx=(abs(rel.x)-.0368)/.0235
            eye=(1.-smooth_blend(abs(dx),.86,1.34))*smooth_blend(rel.z,-.033,-.017)*(1.-smooth_blend(rel.z,.012,.034))
            closed=-.0092+.0018*min(1.,dx*dx)
            sk_blink.data[idx].co.z+=(closed-rel.z)*.94*eye
            if abs(rel.x) < 0.036 and -0.08 < rel.z < -0.044:
                w = math.exp(-((abs(rel.x) - 0.014) / 0.015) ** 2) * math.exp(-((rel.z + 0.061) / 0.012) ** 2)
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
    # Per-lock cross sections, with a convex face and recessed rose underside.  Each
    # spline point is (x, y, z, half-width) in metres. The model faces -Y.
    bm_hair = bmesh.new()
    pink = []
    for i,(name,col) in enumerate([('Petal','#f1aec4'),('Blossom','#f9ccdd'),
                                   ('Rose','#e695b1'),('InnerRose','#d07999'),('Pearl','#fff0f2')]):
        image = make_bpy_image('Satin_'+name, et.petal_silk(col,i*.72,pearl_root=name=='Pearl'))
        pink.append(make_material('Hair_'+name, col, image=image, roughness=.82, fill=.44))

    def cat(points, t):
        n = len(points) - 1
        k = min(int(t * n), n - 1)
        v = t * n - k
        a, b = points[max(0, k-1)], points[k]
        c, d = points[k+1], points[min(n, k+2)]
        return b*(2*v**3-3*v*v+1) + c*(-2*v**3+3*v*v) + (c-a)*(.46*(v**3-2*v*v+v)) + (d-b)*(.46*(v**3-v*v))

    def lock(target, knots, front, under, *, hint=(0, 1, 0), depth=.30, twist=0., scalp=False, per=7):
        points = [Vector(p[:3]) for p in knots]
        widths = [p[3] for p in knots]
        count = per*(len(knots)-1)
        rings = []
        for j in range(count+1):
            t = j/count
            c = cat(points,t)
            axis = (cat(points,min(1.,t+.001))-cat(points,max(0.,t-.001))).normalized()
            guide = Vector(hint)
            if scalp:
                radial = c - Vector((0., .003, 1.495))
                guide = radial.normalized() + .20*guide
            normal = guide - axis*guide.dot(axis)
            if normal.length < .0001:
                normal = axis.cross(Vector((1.,0.,0.)))
            normal.normalize()
            side = axis.cross(normal).normalized()
            angle = twist*(.16+math.sin(t*math.pi*.76))
            side, normal = side*math.cos(angle)+normal*math.sin(angle), normal*math.cos(angle)-side*math.sin(angle)
            w = max(.00015, cat(widths,t))
            ring = []
            for i in range(14):
                a = 2*math.pi*i/14
                d = math.cos(a)
                ring.append(c + side*(w*math.sin(a)) + normal*(w*depth*d*(1. if d>0 else .57)))
            rings.append(ring)
        seg = build_loft_tube(rings, cap_start=True, cap_end=True, uv_v_range=(1.,0.))
        layer = seg.loops.layers.uv.active
        for f in seg.faces:
            mean_u = sum(loop[layer].uv.x for loop in f.loops)/len(f.loops)
            f.material_index = under if .275 < mean_u < .725 else front
        merge_bmesh(target, seg)

    def object_with_slots(name, bm, slots):
        # Preserve the face assignments when the mesh receives its material slots.
        bm.faces.ensure_lookup_table()
        idx = [f.material_index for f in bm.faces]
        obj = create_mesh_obj(name, bm, slots[0])
        for mat in slots[1:]:
            obj.data.materials.append(mat)
        obj.data.polygons.foreach_set('material_index', idx)
        return obj

    # The crown follows the skull; its hairline rises over the forehead and
    # descends to the nape. This avoids a horizontal ridge across the brows.
    cap = []
    for v in range(19):
        row = []
        for i in range(60):
            a = 2*math.pi*i/60
            ca, sa = math.cos(a), math.sin(a)
            phi = .012 + (1.77-.72*ca-.012)*(v/18.)
            sp = math.sin(phi)
            row.append(Vector((.103*sp*sa, .007-.104*sp*ca, 1.496+.115*math.cos(phi))))
        cap.append(row)
    cap_mesh = build_loft_tube(cap, cap_start=True, uv_v_range=(1.,.5), axis_fn=lambda c: Vector((0.,.007,1.496)))
    for f in cap_mesh.faces:
        f.material_index = 1
    merge_bmesh(bm_hair, cap_mesh)

    # Off-centre part, one long sweep crossing the left brow and a shorter
    # counter-sweep. The lower tips frame the eyes without covering the pupils.
    fringe = [
        ([(.023,-.007,1.610,.005),(.022,-.052,1.597,.028),(.008,-.089,1.567,.043),(-.009,-.102,1.540,.036),(-.032,-.098,1.515,.018),(-.055,-.088,1.497,.0004)],1),
        ([(.017,-.008,1.609,.003),(-.016,-.041,1.601,.020),(-.041,-.077,1.575,.027),(-.055,-.086,1.546,.019),(-.067,-.077,1.519,.010),(-.064,-.077,1.504,.0005)],0),
        ([(.024,-.004,1.609,.003),(.039,-.042,1.601,.020),(.050,-.074,1.575,.024),(.055,-.088,1.543,.019),(.062,-.083,1.510,.010),(.052,-.087,1.484,.0004)],1),
        ([(.016,-.003,1.609,.004),(.054,-.028,1.594,.019),(.076,-.054,1.566,.023),(.086,-.060,1.526,.018),(.081,-.065,1.487,.011),(.066,-.070,1.460,.0005)],0),
    ]
    for knots, slot in fringe:
        lock(bm_hair,knots,slot,2,hint=(0,-1,0),depth=.16,scalp=True)
    lock(bm_hair,[(.010,-.062,1.596,.002),(.005,-.092,1.567,.007),
                  (-.013,-.106,1.542,.007),(-.032,-.101,1.519,.004),(-.045,-.094,1.504,.00025)],
         1,0,hint=(0,-1,0),depth=.12,scalp=True)

    # Face frames tuck back under the jaw, opening the centre of the neckline.
    for sign in (-1,1):
        def mirror(rows):
            return [(x*sign,y,z,w) for x,y,z,w in rows]
        lock(bm_hair, mirror([(.029,.008,1.605,.008),(.073,-.011,1.584,.025),(.095,-.025,1.544,.029),(.096,-.052,1.490,.030),(.091,-.067,1.452,.025),(.079,-.078,1.426,.019),(.059,-.077,1.411,.008),(.047,-.071,1.412,.0004)]),
             1 if sign==1 else 0,2,hint=(sign*.55,-1,0),depth=.25,twist=sign*.20)
        lock(bm_hair, mirror([(.075,.014,1.574,.014),(.098,.005,1.530,.027),(.106,-.012,1.468,.031),(.111,-.026,1.412,.027),(.096,-.039,1.370,.024),(.071,-.051,1.344,.012),(.068,-.055,1.357,.0005)]),
             0,3,hint=(sign*.75,-1,0),depth=.30,twist=-sign*.26)
        lock(bm_hair, mirror([(.075,.026,1.564,.007),(.106,.018,1.497,.020),(.127,.010,1.442,.018),(.146,.019,1.411,.012),(.151,.028,1.425,.0005)]),
             0,2,hint=(sign*.65,-1,0),depth=.34,twist=sign*.4)

    # Six differently weighted sheets come together at the nape. The low ends
    # separate into overlapping S curves; the brighter outer locks turn to reveal
    # their rose-coloured underside. No solid backing curtain closes the gaps.
    sweeps = [
        (2,3,-.24, [(-.048,.072,1.576,.022),(-.087,.067,1.440,.050),(-.124,.091,1.235,.065),(-.160,.134,.973,.068),(-.200,.153,.737,.060),(-.210,.164,.538,.041),(-.180,.164,.440,.021),(-.151,.160,.454,.0007)]),
        (0,3,.33, [(-.025,.087,1.576,.031),(-.059,.126,1.424,.068),(-.075,.157,1.190,.093),(-.093,.203,.922,.082),(-.075,.244,.695,.069),(-.025,.265,.510,.050),(.040,.253,.405,.031),(.078,.238,.393,.012),(.094,.227,.412,.0007)]),
        (2,3,-.37, [(.016,.090,1.582,.022),(.029,.115,1.415,.074),(.049,.140,1.211,.087),(.075,.169,.968,.082),(.089,.208,.737,.079),(.109,.221,.503,.065),(.148,.247,.333,.044),(.204,.249,.269,.016),(.230,.238,.293,.0007)]),
        (0,3,.40, [(.044,.079,1.578,.024),(.069,.110,1.423,.064),(.109,.137,1.222,.075),(.175,.165,.992,.094),(.235,.198,.750,.087),(.259,.230,.506,.062),(.232,.248,.337,.041),(.182,.246,.275,.018),(.154,.230,.287,.0007)]),
        (1,2,-.22, [(.032,.100,1.564,.014),(.033,.147,1.423,.042),(.056,.187,1.230,.059),(.109,.214,1.018,.064),(.164,.237,.815,.052),(.209,.258,.636,.044),(.235,.265,.516,.025),(.224,.259,.452,.010),(.206,.250,.442,.0005)]),
        (0,2,-.43, [(.071,.047,1.564,.016),(.097,.071,1.411,.047),(.143,.089,1.210,.055),(.204,.113,1.012,.063),(.263,.141,.821,.052),(.306,.166,.668,.037),(.323,.186,.546,.021),(.314,.197,.482,.010),(.298,.199,.481,.0006)]),
    ]
    for no,(outer, inner, roll, path) in enumerate(sweeps):
        # Start each lock on the dome and follow the curvature down to the nape.
        # A flat cap at the former first knot was plainly visible from the rear.
        x,y,z,w = path[0]
        a=math.atan2(x,y-.007)
        crown=[(.011+.005*math.sin(a),.010+.004*math.cos(a),1.610,.0014),
               (.007+.038*math.sin(a),.008+.045*math.cos(a),1.603,.009+w*.22),
               (.004+.064*math.sin(a),.006+.070*math.cos(a),1.585,.017+w*.29)]
        path=[*crown,*path]
        if no==1:
            path[-3:]=[(.055,.261,.405,.028),(.100,.251,.405,.011),(.122,.232,.442,.00035)]
        if no==2:
            path[-3:]=[(.113,.246,.336,.046),(.140,.255,.266,.024),(.183,.251,.230,.00035)]
        if no==3:
            path[-4:]=[(.286,.223,.526,.064),(.270,.244,.365,.041),(.223,.249,.314,.016),(.191,.236,.328,.00035)]
        # The loose lengths are swept to her left. The roots keep their part.
        wind=(.030,.094,.118,.101,.083,.075)[no]
        path=[(x+wind*smooth_blend(1.48-z,0.,1.20), y, z, w) for x,y,z,w in path]
        lock(bm_hair,path,outer,inner,depth=.215,twist=roll*1.35)
    # Two slender underside locks separate on the descent. A pale forelock
    # catches the light beside her jaw; it belongs to the hair, not to the veil.
    lock(bm_hair,[(-.064,.082,1.48,.005),(-.104,.136,1.28,.032),(-.160,.161,1.05,.032),
                  (-.203,.180,.82,.028),(-.251,.199,.65,.024),(-.285,.207,.54,.012),(-.267,.216,.475,.0003)],
         2,3,depth=.24,twist=-.41)
    lock(bm_hair,[(.073,-.034,1.568,.001),(.086,-.059,1.538,.005),(.095,-.074,1.491,.010),
                  (.089,-.085,1.451,.013),(.073,-.095,1.409,.017),
                  (.059,-.094,1.365,.015),(.063,-.084,1.340,.006),(.072,-.075,1.325,.0003)],
         4,1,hint=(.3,-1,0),depth=.21,twist=.34)
    # A short lifted lock breaks the quiet side of the silhouette.
    lock(bm_hair,[(.067,.040,1.560,.009),(.105,.025,1.501,.020),(.156,.028,1.464,.018),(.186,.054,1.432,.010),(.185,.067,1.410,.004),(.175,.076,1.405,.0004)],1,2,hint=(.12,-1,0),depth=.30,twist=.45)
    hair_obj = object_with_slots('Elysia_Hair',bm_hair,pink)
    hair_out = add_inverted_outline(hair_obj,mats['Mat_Outline_Hair'],thickness=.00065)
    hair_out.data.polygons.foreach_set('material_index',[0]*len(hair_out.data.polygons))

    # From the front the pin sits to the viewer's LEFT. The white crest rises
    # close to the temple; lilac folded petals and gold stamens face the rear.
    bm_pin = bmesh.new()
    pin_slots = [mats['Mat_Crystal'],mats['Mat_Gold'],mats['Mat_Violet'],
                 make_material('Pin_Quartz','#edcbee',roughness=.52,fill=.42),
                 make_material('Pin_Amethyst','#b999e1',roughness=.48,fill=.38)]
    lock(bm_pin,[(-.087,.021,1.529,.004),(-.103,.007,1.552,.010),(-.100,-.002,1.579,.011),(-.089,.002,1.607,.008),(-.082,.009,1.642,.0004)],0,3,hint=(-.65,-1,0),depth=.26)
    lock(bm_pin,[(-.091,.012,1.526,.002),(-.108,.016,1.539,.011),(-.117,.024,1.557,.008),(-.113,.029,1.583,.0004)],1,1,hint=(-1,-.2,0),depth=.28)
    # The fold on the temple and the fan at the rear share a wire attachment.
    for dx,dy,dz in [(0.,0.,0.),(-.008,.010,-.012)]:
        lock(bm_pin,[(-.096+dx,-.016+dy,1.548,.003),(-.111+dx,-.039+dy,1.525,.009),
                     (-.113+dx,-.052+dy,1.493+dz,.015),(-.116+dx,-.053+dy,1.470+dz,.011),
                     (-.122+dx,-.051+dy,1.465+dz,.0004)],0,3,hint=(-.4,-1,0),depth=.12)
    lock(bm_pin,[(-.103,-.022,1.555,.001),(-.109,-.030,1.543,.007),
                 (-.112,-.038,1.530,.005),(-.112,-.042,1.523,.0003)],4,1,hint=(-.7,-1,0),depth=.45)
    anchor = Vector((-.093,.132,1.540))
    for layer,count in enumerate((7,5)):
        for i in range(count):
            a=math.tau*i/count+.31+layer*.36
            u=Vector((math.cos(a),0.,math.sin(a))); v=Vector((-math.sin(a),0.,math.cos(a)))
            radius=(.044 if i%2==0 else .038)*(1.-.35*layer)
            origin=anchor+Vector((0,.009*layer,0))
            # A raised central ridge divides two angular translucent-looking facets.
            rows=[]
            for length,width,bulge in [(0.,.001,.001),(.49,.013,.005),(.71,.012,.007),(.99,.0005,.001)]:
                c=origin+u*radius*length+v*(.008*length**2)+Vector((0,.008*length,0))
                w=width*(1.-.23*layer)
                rows.append([c-v*w,c+Vector((0,bulge,0)),c+v*w])
            pet=build_loft_tube(rows,closed_u=False,axis_fn=lambda p:p-Vector((0,1,0)))
            for n,face in enumerate(pet.faces):
                face.material_index=(3 if layer else 0) if n%2==0 else (0 if layer else 4)
            merge_bmesh(bm_pin,pet)
    lock(bm_pin,[(anchor.x,anchor.y+.010,anchor.z-.012,.001),(anchor.x,anchor.y+.014,anchor.z,.008),(anchor.x,anchor.y+.010,anchor.z+.012,.0004)],2,1,hint=(0,1,0),depth=.64)
    for sign in (-1,1):
        lock(bm_pin,[(-.092,.125,1.543,.002),(-.092+sign*.020,.120,1.564,.003),
                     (-.092+sign*.017,.105,1.582,.003),(-.092,.095,1.597,.0007)],
             1,1,hint=(0,1,0),depth=.65)
    for j in range(3):
        cx=-.067+j*.008
        cz=1.504-j*.016
        for sign in (-1,1):
            lock(bm_pin,[(cx,.146+j*.004,cz+.016,.001),(cx+sign*.013,.150+j*.004,cz+.002,.0025),
                         (cx+sign*.011,.155+j*.004,cz-.004,.0025),(cx+.004,.158+j*.004,cz-.018,.001)],
                 2,3,hint=(0,1,0),depth=.5,per=4)
    acc_obj = object_with_slots('Elysia_Headpiece',bm_pin,pin_slots)
    acc_out = add_inverted_outline(acc_obj,mats['Mat_Outline_Dress'],thickness=.00045)
    acc_out.data.polygons.foreach_set('material_index',[0]*len(acc_out.data.polygons))

    # Gathered side fan. Pleats physically deepen from the common pin towards
    # the hem. A narrow second layer trails behind the upper fan, leaving
    # the opposite half of the head and most of the pink cascade visible.
    bm_veil = bmesh.new()
    for tier in range(2):
        rings = []
        for j in range(25):
            t = j/24.
            row = []
            for i in range(49):
                s = 2*i/48.-1.
                if tier==0:
                    spread = .008+.131*t**.86
                    x = -.089-.105*t - .022*math.sin(math.pi*t)+spread*s
                    y = .129+.120*t + .026*math.sin(math.pi*t)
                    z = 1.526-.236*t - (.054*(1-s*s)+.020*s)*t**1.5
                else:
                    spread = .005+.055*t**.88
                    x = -.091-.154*t + spread*s-.028*math.sin(math.pi*t)
                    y = .125+.129*t+.015*math.sin(math.pi*t)
                    z = 1.524-.452*t - (.041*(1-s*s)-.018*s)*t**1.5
                pleat = math.cos((s+1)*math.pi*(5 if tier==0 else 3)+.38*t)
                y += (.002+.012*t)*pleat
                z += .007*t**2*pleat
                row.append(Vector((x,y,z)))
            rings.append(row)
        seg=build_loft_tube(rings,closed_u=False,uv_v_range=(1.,0.),axis_fn=lambda c: Vector((c.x,-.07,c.z)))
        uv=seg.loops.layers.uv.active
        for f in seg.faces:
            u=sum(loop[uv].uv.x for loop in f.loops)/len(f.loops)
            fold=math.cos(u*math.pi*(10 if tier==0 else 6)+.22)
            f.material_index=(0 if tier==0 else 2) if fold>-.58 else 1
        merge_bmesh(bm_veil,seg)
    veil_obj = object_with_slots('Elysia_Veil',bm_veil,[
        make_material('Veil_Silk','#fff6fc',roughness=.84,double_sided=True,fill=.52),
        make_material('Veil_Pleat','#e5d2eb',roughness=.83,double_sided=True,fill=.45),
        mats['Mat_Sheer']])
    return hair_obj, hair_out, acc_obj, acc_out, veil_obj


# ==============================================================================
# 3. GRACEFUL ANIME BODY, SEAMLESS SHOULDERS, BENT ARMS, LEGS & HEELS
# ==============================================================================
def _costume_palette(mats):
    for key, color, rough, metal in [
        ('PearlSilk', '#f7f1fb', .62, .03),
        ('LilacSilk', '#d7c9e9', .65, .02),
        ('StockingCloud', '#f3e4f6', .74, .01),
        ('AmethystSatin', '#655184', .54, .12),
        ('RoseGold', '#e3b276', .42, .27),
        ('IrisEnamel', '#ac87d6', .40, .12),
        ('IvorySilk', '#fff9f4', .65, .03),
    ]:
        if key not in mats:
            glow={'IvorySilk':.44,'PearlSilk':.41,'StockingCloud':.56,'LilacSilk':.34,
                  'RoseGold':.22,'IrisEnamel':.33,'AmethystSatin':.24}[key]
            mats[key] = make_material(key, base_hex=color, roughness=rough, metallic=metal,
                                      double_sided=True,fill=glow)


def _costume_mesh(name, parts, mats, ink, width):
    """Keep separate material islands on the same skinned mesh."""
    whole, keys, slots = bmesh.new(), [], []
    for part, key in parts:
        if key not in keys:
            keys.append(key)
        slots.extend([keys.index(key)] * len(part.faces))
        merge_bmesh(whole, part)
    obj = create_mesh_obj(name, whole, mats[keys[0]])
    outline = add_inverted_outline(obj, mats[ink], thickness=width)
    for key in keys[1:]:
        obj.data.materials.append(mats[key])
    obj.data.polygons.foreach_set('material_index', slots)
    return obj, outline


def _satin_stroke(ctrl, width, depth=.002, steps=18):
    """A raised lenticular strip facing the viewer; the cross-section shows from the side."""
    path = [Vector(p) for p in ctrl]
    centers = [eval_cubic(path, i / steps) for i in range(steps + 1)]
    rings = []
    for i, c in enumerate(centers):
        t = i / steps
        tg = centers[min(i + 1, steps)] - centers[max(i - 1, 0)]
        tangent = Vector((tg.z, 0., -tg.x)).normalized()
        w = max(.00035, width(t) if callable(width) else width)
        ring = [c + tangent * (w * math.cos(math.tau*j/8)) + Vector((0, -depth*math.sin(math.tau*j/8), 0)) for j in range(8)]
        rings.append(ring)
    return build_loft_tube(rings, cap_start=True, cap_end=True, axis_fn=lambda p: min(centers, key=lambda q: (p-q).length_squared))


def _cabochon(x, y, z, rx, ry, rz):
    gem = bmesh.new()
    bmesh.ops.create_icosphere(gem, subdivisions=1, radius=1)
    for v in gem.verts:
        v.co = Vector((x + v.co.x*rx, y + v.co.y*ry, z + v.co.z*rz))
    return gem


def _ellipse_shell(rows, segments=32):
    # Each row specifies z, centre x/y and radii; edge shapes can follow the leg or waist.
    rings = []
    for z, x, y, rx, ry in rows:
        rings.append([Vector((x+rx*math.sin(a), y-ry*math.cos(a), z(a) if callable(z) else z))
                      for a in [math.tau*j/segments for j in range(segments)]])
    return build_loft_tube(rings, axis_fn=lambda p: Vector((rows[0][1], rows[0][2], p.z)))

def build_anime_body(mats):
    from elysia_gesture import hand_shape
    _costume_palette(mats)
    # The natural shoulder slopes back into the neck, with a small dip at the throat.
    # The nude torso stays inside the satin shell below the open neckline.
    torso_levels = [
        (.910, .089, .066, .006, 0.), (.932, .100, .074, .006, 0.),
        (.965, .090, .068, .002, 0.), (1.030, .078, .060, 0., 0.),
        (1.095, .088, .066, -.002, .006), (1.165, .104, .075, -.005, .015),
        (1.225, .104, .071, -.002, .009), (1.269, .121, .066, .004, .0),
        (1.293, .132, .059, .004, .0), (1.309, .125, .053, .005, .0),
        (1.321, .097, .047, .006, .0), (1.334, .061, .040, .006, .0),
        (1.349, .036, .033, .006, .0), (1.373, .029, .029, .006, .0),
        (1.413, .031, .031, .006, .0),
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
            ring.append(Vector((x, y, z - (.0025 * max(0.,ct)**6 if 1.30 < z < 1.35 else 0.))))
        rings.append(ring)
    bm_torso = build_loft_tube(rings, closed_u=True, cap_start=True, cap_end=True,
                               uv_v_range=(0.50, 0.98), axis_fn=lambda c: Vector((0.0, 0.002, c.z)))

    # ---- SEAMLESS SHOULDERS, GENTLY BENT GRACEFUL ARMS & DELICATE POISED HANDS ----
    bm_arms = bmesh.new()
    bm_gloves = bmesh.new()

    def tube_from_path(path_spec, segs=18, uv_r=(0.55, 0.85), across=None):
        trings = []
        centers = [p[0] for p in path_spec]
        for idx, (pt, rx, ry) in enumerate(path_spec):
            tg = (centers[1] - pt).normalized() if idx == 0 else ((pt - centers[-2]).normalized() if idx == len(path_spec) - 1 else (centers[idx + 1] - centers[idx - 1]).normalized())
            up = Vector((0.0, 0.0, 1.0))
            fwd = tg.cross(up)
            if fwd.length < 1e-4:
                fwd = Vector((0.0, -1.0, 0.0))
            if across is not None:
                fwd = across-tg*tg.dot(across)
            fwd.normalize()
            nrm = fwd.cross(tg).normalized()
            trings.append([pt + fwd * (math.cos(2 * math.pi * j / segs) * rx) + nrm * (math.sin(2 * math.pi * j / segs) * ry) for j in range(segs)])

        def nearest_c(pos):
            return min(centers, key=lambda c: (c - pos).length_squared)

        return build_loft_tube(trings, closed_u=True, cap_start=True, cap_end=True, uv_v_range=uv_r, axis_fn=nearest_c)

    for side in (-1.0, 1.0):
        # Rounded deltoid tucked seamlessly into shoulder + gentle feminine A-pose elbow curve!
        sh_in = Vector((side * 0.083, 0.004, 1.301))
        sh = Vector((side * 0.140, 0.006, 1.300))
        el = Vector((side * 0.258, 0.022, 1.108))
        wr = Vector((side * 0.362, -0.020, 0.928))
        hd = Vector((side * 0.400, -0.036, 0.874))

        u_pts = [
            (sh_in, .021, .019),
            (Vector((side*.107,.004,1.298)), .034, .028),
            (Vector((side*.125,.005,1.295)), .038, .032),
            (Vector((side*.141,.006,1.288)), .037, .034),
            (sh.lerp(el, 0.26), 0.034, 0.033),
            (sh.lerp(el, 0.56), 0.030, 0.029),
            (sh.lerp(el, 0.83), .027, .026),
            (el, .025, .024),
            (el.lerp(wr,.12), .024, .023),
        ]
        wr,hd,hand_dir,palm_in,palm_side,fingers = hand_shape(side)
        g_pts = [
            (sh.lerp(el, 0.94), 0.0275, 0.0265),
            (sh.lerp(el, 0.975), 0.0272, 0.0263),
            (el, 0.027, 0.026),
            (el.lerp(wr, 0.065), 0.0273, 0.026),
            (el.lerp(wr, 0.22), 0.0288, 0.0265),
            (el.lerp(wr, 0.36), 0.026, 0.025),
            (el.lerp(wr, 0.74), 0.021, 0.020),
            (wr, 0.017, 0.015),
            (wr.lerp(hd, 0.18), 0.018, 0.012),
            (wr.lerp(hd, 0.46)+palm_in*.0015, 0.0215, 0.011),
            (wr.lerp(hd, 0.70), 0.023, 0.010),
            (wr.lerp(hd, 0.86), 0.022, 0.008),
            (hd-hand_dir*.002+palm_side*-.002, 0.0185, 0.006),
        ]
        merge_bmesh(bm_arms, tube_from_path(u_pts, segs=18, uv_r=(0.72, 0.92)))
        merge_bmesh(bm_gloves, tube_from_path(g_pts, segs=24, uv_r=(0.55, 0.92), across=palm_side))
        for name,(points,radius) in fingers.items():
            # Rings straddle each hinge, retaining the pad on a bent finger.
            sections=[(points[0]-(points[1]-points[0]).normalized()*.005,radius*.87,radius*.82)]
            for k in range(3):
                for j in range(7 if k==2 else 6):
                    t=j/6; u=(k+t)/3
                    c=points[k].lerp(points[k+1],t)
                    r=radius*(1.-.24*u+.035*math.cos(math.tau*t))
                    r*=max(.07,math.sqrt(max(0.,1.-(max(0.,t-.56)/.44)**2))) if k==2 else 1.
                    sections.append((c,r,r*.90))
            merge_bmesh(bm_gloves,tube_from_path(sections,12,across=palm_side))

    # One continuous outer surface from throat to upper arms. Merely overlapping
    # a capped arm tube with the chest leaves a plate-shaped hole when posed.
    merge_bmesh(bm_torso, bm_arms)
    torso_obj = create_mesh_obj('Elysia_Torso', bm_torso, mats['Mat_Skin'])
    bpy.context.view_layer.objects.active = torso_obj
    torso_obj.select_set(True)
    fusion = torso_obj.modifiers.new('Fuse shoulder girdle', 'REMESH')
    fusion.mode, fusion.voxel_size, fusion.use_smooth_shade = 'VOXEL', .0035, True
    bpy.ops.object.modifier_apply(modifier=fusion.name)
    polish = torso_obj.modifiers.new('Soften deltoid transitions', 'SMOOTH')
    polish.factor, polish.iterations = .66, 5
    bpy.ops.object.modifier_apply(modifier=polish.name)
    simplify = torso_obj.modifiers.new('Retain joint contours', 'DECIMATE')
    simplify.ratio = .12
    bpy.ops.object.modifier_apply(modifier=simplify.name)
    torso_obj.select_set(False)
    torso_obj.data.polygons.foreach_set('use_smooth',[True]*len(torso_obj.data.polygons))
    torso_out = add_inverted_outline(torso_obj, mats['Mat_Outline_Skin'], thickness=.0007)
    # Sleeves have opaque puffed caps, a narrow violet underband, and gold piping.
    # They belong to the arms, so rising arms carry the seams along with them.
    glove_parts = [(bm_gloves, 'PearlSilk')]
    for side in (-1., 1.):
        shoulder = Vector((side*.14, .006, 1.30))
        elbow = Vector((side*.258, .022, 1.108))
        aim = (elbow-shoulder).normalized()
        lateral = Vector((0,1,0)).cross(aim).normalized()
        fore = aim.cross(lateral).normalized()
        for rows, fabric in [
            ([(.22,.035),(.265,.045),(.34,.046),(.43,.042),(.47,.037)], 'IvorySilk'),
            ([(.43,.043),(.475,.039),(.486,.038)], 'AmethystSatin'),
            ([(.473,.0398),(.485,.0387)], 'RoseGold'),
            ([(.21,.035),(.228,.0377)], 'IvorySilk'),
        ]:
            rings = []
            for at, rad in rows:
                c = shoulder.lerp(elbow, at)
                ring = []
                for j in range(32):
                    a = math.tau*j/32
                    pleat = .0012*math.cos(8*a) if fabric == 'LilacSilk' else 0
                    ring.append(c+(lateral*math.cos(a)+fore*math.sin(a))*(rad+pleat))
                rings.append(ring)
            glove_parts.append((build_loft_tube(rings, axis_fn=lambda p: shoulder+aim*((p-shoulder).dot(aim))), fabric))
        def cap_surface(t,a,lift=.002):
            c=shoulder.lerp(elbow,.23+.24*t)
            r=(.036+.010*math.sin(math.pi*(.06+.92*t)))+lift
            return c+Vector((0,-1,0))*(r*math.cos(a))+lateral*(r*side*math.sin(a))
        for low,high,fabric in [(.18,.81,'LilacSilk'),(.36,.70,'IrisEnamel'),(.73,.79,'RoseGold')]:
            strips=[]
            for k in range(17):
                t=k/16; swept=.68*t-.19*math.sin(math.pi*t)
                strips.append([cap_surface(t,swept+low+(high-low)*j/6,.003+low*.001) for j in range(7)])
            glove_parts.append((build_loft_tube(strips,closed_u=False,axis_fn=lambda p:p+Vector((0,1,0))),fabric))
        # Two fine branches climb the forearm above a jewel on the glove.
        for offs,key in [(-.006,'IrisEnamel'),(.006,'LilacSilk')]:
            glove_parts.append((_satin_stroke([
                (side*(.363+offs),-.036,.930),(side*(.350+offs),-.040,.963),
                (side*(.310+offs),-.026,1.018),(side*(.271+offs),-.012,1.084)],
                lambda t: .0006 + .0036*math.sin(math.pi*t)**.8,.0018),key))
        glove_parts.append((_cabochon(side*.364,-.038,.927,.008,.004,.011),'IrisEnamel'))
    gloves_obj, gloves_out = _costume_mesh('Elysia_OperaGloves', glove_parts, mats, 'Mat_Outline_Dress', .0008)

    # ---- GRACEFUL LONG ANIME LEGS + LACE STOCKINGS + CRYSTAL HEELS ----
    bm_legs = bmesh.new()
    bm_shoes = bmesh.new()
    for side in (-1.0, 1.0):
        leg_profile = [
            (0.875, side * 0.068, 0.006, 0.054, 0.059),
            (0.825, side * 0.071, 0.005, 0.0595, 0.0640),
            (0.790, side * 0.073, 0.004, 0.064, 0.068),
            (0.705, side * 0.071, 0.002, 0.058, 0.060),
            (0.595, side * 0.068, 0.000, 0.050, 0.052),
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

    # Fitted two-legged shorts: each half starts as a half-pelvis shape;
    # the inner seam opens into a true leg opening at the crotch.
    legs_parts = [(bm_legs, 'Mat_Skin')]
    shoe_parts = [(bm_shoes, 'PearlSilk')]
    for side in (-1., 1.):
        rings = []
        for z, waist_x, waist_y, off, thigh_x, thigh_y, leg_mix in [
            (1.01,.083,.061,.060,.063,.063,0.0), (.967,.098,.074,.066,.068,.072,0.0),
            (.924,.123,.093,.067,.070,.078,.07), (.889,.136,.101,.068,.071,.079,.26),
            (.860,.139,.102,.068,.071,.077,.63), (.839,.138,.096,.068,.070,.075,.90),
            (.820,.136,.091,.069,.069,.074,1.0),
        ]:
            ring = []
            for j in range(40):
                a = math.tau*j/40
                # Half ellipse plus centre seam. The two mirrored halves meet at x=0.
                if a <= math.pi:
                    x0, y0 = waist_x*math.sin(a), .006-waist_y*math.cos(a)
                else:
                    x0, y0 = 0., .006+waist_y*(1.0-2*(a-math.pi)/math.pi)
                x1, y1 = off+thigh_x*math.sin(a), .005-thigh_y*math.cos(a)
                ring.append(Vector((side*((1-leg_mix)*x0+leg_mix*x1), (1-leg_mix)*y0+leg_mix*y1,
                                    z+.022*max(0.,math.sin(a))*leg_mix**3)))
            rings.append(ring)
        legs_parts.append((build_loft_tube(rings, axis_fn=lambda p,s=side: Vector((s*.06,.004,p.z))), 'AmethystSatin'))
        # Thigh-high silk ends in an angled lip; the harder boot opens lower, at the knee.
        xc = side*.065
        shoe_parts.append((_ellipse_shell([
            (lambda a,s=side: .674 + .035*s*math.sin(a) + .012*math.cos(2*a), side*.071,.002,.0586,.0610),
            (.625,side*.069,.001,.0545,.0560),(.59,side*.068,0,.0508,.0533),
            (.542,side*.0665,-.002,.046,.0488),(.514,xc,-.003,.0435,.046),
            (.495,xc,-.004,.0423,.0443),(.474,xc,-.002,.0427,.0455),
            (.448,side*.0645,.002,.044,.047),(.412,side*.064,.005,.0453,.0483),
            (.315,side*.063,.009,.0445,.0474),(.207,side*.062,.006,.0319,.0354),
            (.105,side*.062,.004,.0258,.0288)
        ]), 'StockingCloud'))
        crown=lambda a,s=side: .492+.055*s*math.sin(a)+.009*math.cos(2*a)
        shoe_parts.append((_ellipse_shell([
            (crown,xc,-.004,.0450,.0475),
            (lambda a,c=crown: .56*c(a)+.44*.418,xc,-.002,.0452,.0484),
            (.418,side*.064,.004,.0462,.0500),
            (.365,side*.063,.008,.0464,.0505),(.310,side*.063,.009,.0458,.0491),
            (.234,side*.062,.006,.0359,.0396),(.164,side*.062,.005,.0308,.0342),
            (.111,side*.062,.003,.0268,.0300),(.079,side*.062,-.001,.0275,.0350),
            (.061,side*.062,-.009,.028,.042),(.048,side*.062,-.019,.029,.052),
            (.030,side*.062,-.036,.0295,.061),(.020,side*.062,-.052,.028,.053),
        ]),'PearlSilk'))
        shoe_parts.append((_ellipse_shell([
            (crown,xc,-.004,.0457,.0482),
            (lambda a: crown(a)-.004,xc,-.004,.0458,.0484)],40),'RoseGold'))
        frontx=side*.063
        def boot_strip(points, width, key, depth=.0015):
            shoe_parts.append((_satin_stroke([(frontx+side*x,y,z) for x,y,z in points],width,depth),key))
        boot_strip([(.032,-.032,.514),(.034,-.048,.471),(-.005,-.054,.464),(-.006,-.048,.428)],
                   lambda t:.001 + .004*math.sin(t*math.pi),'IrisEnamel')
        boot_strip([(-.026,-.034,.443),(-.016,-.049,.443),(.006,-.045,.416),(.005,-.043,.398)],
                   lambda t:.0006+.0014*math.sin(t*math.pi),'IrisEnamel')
        # Each bow has two folded silk petals, a knot, and two unequal pointed tails.
        for sd in (-1.,1.):
            boot_strip([(0,-.038,.229),(sd*.026,-.043,.238),(sd*.034,-.032,.269),(sd*.014,-.034,.256)],
                       lambda t:.0014+.010*math.sin(math.pi*t)**.8,'AmethystSatin')
            boot_strip([(sd*.014,-.035,.255),(sd*.019,-.044,.245),(sd*.004,-.045,.239),(0,-.041,.230)],
                       lambda t:.001+.006*math.sin(math.pi*t),'IrisEnamel')
            boot_strip([(0,-.040,.228),(sd*.008,-.045,.211),(sd*.018,-.038,.192),
                        (sd*.013,-.033,.148+(sd+1)*.015)],
                       lambda t:.001+.008*math.sin(math.pi*(.10+.9*t))**.65,'IrisEnamel')
        shoe_parts.append((_cabochon(frontx,-.043,.230,.008,.004,.0085),'RoseGold'))
        boot_strip([(0,-.048,.105),(.012,-.060,.084),(.020,-.070,.059),(0,-.091,.040)],
                   lambda t:.0008+.0042*math.sin(math.pi*t),'RoseGold')
        boot_strip([(0,-.048,.105),(-.010,-.06,.084),(-.012,-.073,.059),(0,-.091,.040)],
                   lambda t:.0008+.0033*math.sin(math.pi*t),'RoseGold')
        shoe_parts.append((_ellipse_shell([(.018,side*.062,-.057,.0302,.0560),
                                             (.010,side*.062,-.061,.0280,.0558),
                                             (.004,side*.062,-.070,.0234,.0490)]),'RoseGold'))
    legs_obj, legs_out = _costume_mesh('Elysia_Legs', legs_parts, mats, 'Mat_Outline_Skin', .0007)
    shoes_obj, shoes_out = _costume_mesh('Elysia_Shoes', shoe_parts, mats, 'Mat_Outline_Dress', .00065)

    return torso_obj, torso_out, gloves_obj, gloves_out, legs_obj, legs_out, shoes_obj, shoes_out


# ==============================================================================
# 4. HERRSCHER BODICE, SPLIT TABARDS AND REAR SILK TRAIN
# ==============================================================================
def build_elysia_gown(mats):
    _costume_palette(mats)
    sin, cos, pi = math.sin, math.cos, math.pi

    # The bodice is one fitted surface. Coloured insets and piping sample the very
    # same surface, so the curved seams follow the bust instead of floating over it.
    levels = [
        (.84,.125,.097,.005,.000),(.92,.131,.100,.005,.000),
        (.97,.103,.082,.002,.000),(1.03,.087,.070,0.,.000),
        (1.088,.096,.077,-.003,.006),(1.121,.107,.081,-.005,.016),
        (1.167,.125,.094,-.008,.034),(1.205,.127,.091,-.007,.030),
        (1.238,.119,.084,-.005,.019),(1.28,.114,.078,0.,.003),
    ]
    def skin(t, a, lift=0):
        st, ct = sin(a), cos(a)
        hem = .941 - .088*max(0.,ct)**5 - .055*max(0.,-ct)**5
        top = 1.236 + .039*max(0.,ct)*abs(sin(2*a)) - .020*max(0.,-ct)**2
        z = hem + (top-hem)*t
        low, high = next(((l,h) for l,h in zip(levels, levels[1:]) if l[0]<=z<=h[0]), (levels[0],levels[1]))
        w = (z-low[0])/(high[0]-low[0])
        rx,ry,yo,bust = [l+(h-l)*w for l,h in zip(low[1:],high[1:])]
        cup = bust*math.exp(-((abs(st)-.44)/.35)**2) * max(0.,ct)**1.2
        return Vector((st*(rx+lift), yo-ct*(ry+lift)-cup, z))

    dress_parts, rib_parts, gold_parts = [], [], []
    main_rings = [[skin(i/32,math.tau*j/64) for j in range(64)] for i in range(33)]
    dress_parts.append((build_loft_tube(main_rings, axis_fn=lambda p:Vector((0,0,p.z))), 'IvorySilk'))

    def inset(lo, hi, a0, a1, material, lift=.0015, n=15, m=6):
        rings=[]
        for i in range(n+1):
            s=i/n
            t=lo+(hi-lo)*s
            l,r=a0(s),a1(s)
            rings.append([skin(t,l+(r-l)*j/m,lift) for j in range(m+1)])
        dress_parts.append((build_loft_tube(rings, closed_u=False, axis_fn=lambda p:Vector((0,0,p.z))),material))

    for side in (-1.,1.):
        # The satin is palest at the centre fold, dark lilac near the side seam.
        a0=lambda s,side=side:side*(.73+.25*sin(pi*s)-.18*s)
        a1=lambda s,side=side:side*(1.34+.18*sin(pi*s)-.12*s)
        inset(.13,.998,a0,a1,'LilacSilk')
        inset(.21,1.,lambda s,side=side:side*(1.33+.14*sin(pi*s)-.1*s),
              lambda s,side=side:side*(1.70+.16*sin(pi*s)),'AmethystSatin',.0018)
        inset(.02,.999,lambda s,side=side:side*(.66+.30*sin(pi*s)-.12*s),
              lambda s,side=side:side*(.685+.31*sin(pi*s)-.12*s),'RoseGold',.0022,n=30,m=2)
        inset(.18,.98,lambda s,side=side:side*(.25+.16*sin(pi*s)-.02*s),
              lambda s,side=side:side*(.27+.16*sin(pi*s)-.02*s),'LilacSilk',.0016,n=24,m=2)
    inset(.991,1.,lambda s:-pi,lambda s:pi,'RoseGold',.0022,n=1,m=96)
    # Overlapping, offset petals around the cups. Trace their curved bottom seams
    # in lilac and warm gold rather than dividing the bodice into vertical bars.
    for side in (-1.,1.):
        for j in range(3):
            start=.14+j*.21
            def petal(t,side=side,start=start):
                return side*(start+.58*(1.-t)**1.6+.075*sin(pi*t))
            inset(.51+.055*j,.988,petal,
                  lambda t,p=petal,s=side:s*(abs(p(t))+.038+.095*sin(pi*t)), 'PearlSilk',.0033+j*.0003)
            inset(.51+.055*j,.988,petal,
                  lambda t,p=petal,s=side:p(t)+s*(.008+.015*sin(pi*t)), 'LilacSilk',.0045+j*.0003)

    # A folded orchid petal on the pin side turns up past the neckline.
    # Sample the corset itself so even the fine rolled border lies on the cup.
    def orchid(t,u):
        a=-.67-.37*(1.-t)**1.6+.30*t*t+u*(.042+.20*sin(pi*t)**.72)
        p=skin(.65+.35*t,a,.0054+.0035*(1.-u*u)*sin(pi*t))
        p.z+=(.021+.006*u)*t**3-.006*u*sin(pi*t)
        return p
    for u0,u1,key in [(-1.,-.62,'IrisEnamel'),(-.62,.93,'LilacSilk'),(.93,1.,'RoseGold')]:
        rows=[[orchid(i/26,u0+(u1-u0)*j/7) for j in range(8)] for i in range(27)]
        dress_parts.append((build_loft_tube(rows,closed_u=False,axis_fn=lambda p:Vector((0,0,p.z))),key))

    # Sculpted, mismatched front tabards: displaced folds carry the pattern right
    # around the pieces. The hip and legs stay visible through the negative space.
    def tabard(path, width, key, motif=False, squared=False):
        ctrl=[Vector(p) for p in path]
        def section(t,s,back=False):
            c=eval_cubic(ctrl,t)
            broad=width*(.57+.48*sin(pi*t*.94))*(1.-.83*t**9)
            if squared:
                broad=width*(.76+.26*sin(pi*t))*(1.-.16*t)
            fold=.0025*cos(pi*s)+.0018*sin(2*pi*s+t*1.9)*sin(pi*t)
            hem=(.002*s+.004*s*s)*t**3 if squared else .010*s*t+.015*s*s*t**3
            return Vector((c.x+broad*s,c.y-fold+.0027*s*s+(.0025 if back else 0),
                           c.z+hem))
        rings=[]
        us=[-1.+2*j/12 for j in range(13)]
        for i in range(31):
            t=i/30
            rings.append([section(t,s) for s in us]+[section(t,s,True) for s in reversed(us)])
        center=lambda p: min([eval_cubic(ctrl,i/15) for i in range(16)],key=lambda q:(q-p).length_squared)
        # Specify front/back and both edges separately to keep broad thin panels
        # consistently wound even where the geometry curves around the hips.
        panel = build_loft_tube(rings, cap_start=True, cap_end=True)
        dress_parts.append((panel,key))
        for sign in (-1,1):
            stripes=[]
            for i in range(27):
                t=i/26
                row=[]
                for s in (.86,.91):
                    p=section(t,s*sign); p.y-=.0015; row.append(p)
                stripes.append(row)
            dress_parts.append((build_loft_tube(stripes,closed_u=False,axis_fn=lambda p:p+Vector((0,1,0))), 'RoseGold'))
        if motif:
            # Paired veins and small branching shoots: each thread follows
            # the folds, so the embroidery stays in contact all the way down.
            for sign in (-1,1):
                stripes=[]
                for i in range(19):
                    u=i/18; t=.18+.51*u
                    s=sign*(.09+.43*sin(pi*u)+.025*u)
                    p=section(t,s);q=section(t,s+.040)
                    p.y-=.0016;q.y-=.0016;stripes.append([p,q])
                dress_parts.append((build_loft_tube(stripes,closed_u=False,axis_fn=lambda p:p+Vector((0,1,0))), 'LilacSilk'))
                for j,(start,end) in enumerate([(.32,.48),(.48,.64),(.65,.82)]):
                    rows=[]
                    for k in range(17):
                        u=k/16; t=start+(end-start)*u
                        ss=sign*(.08+.34*u+.17*sin(math.tau*u)*(1.-u)+.04*j)
                        w=.010+.035*sin(pi*u)**.7
                        row=[section(t,ss-w),section(t,ss+w)]
                        for p in row: p.y-=.0021
                        rows.append(row)
                    dress_parts.append((build_loft_tube(rows,closed_u=False,axis_fn=lambda p:p+Vector((0,1,0))), 'LilacSilk'))
        if squared:
            for sign in (-1.,1.):
                c=section(.962,sign*.83)
                def tip(t): return c+Vector((sign*.002*sin(pi*t),-.002-.002*sin(pi*t),-.037*t))
                dress_parts.append((_satin_stroke([tip(0),tip(.33),tip(.67),tip(1)],
                                     lambda t:.001+.0034*(1.-t)+.0028*sin(pi*t)**.7,.0022), 'RoseGold'))
                p=tip(.93)
                dress_parts.append((_cabochon(p.x,p.y,p.z,.0032,.0028,.0054),'RoseGold'))
    fitted_parts=len(dress_parts)
    tabard([(-.013,-.079,1.033),(-.045,-.133,.952),(-.049,-.105,.823),(-.013,-.097,.770)],.046,'IvorySilk',True)
    tabard([(.059,-.070,.995),(.069,-.116,.921),(.076,-.100,.774),(.063,-.096,.673)],.039,'PearlSilk',True,True)

    # Two open rear panels start under the belt, show the legs between them and
    # catch a slightly different fold on each side. No circular skirt underneath.
    bm_sheer=bmesh.new()
    for side in (-1.,1.):
        rows=[]
        for i in range(33):
            t=i/32
            cx=side*(.081+.13*t+.032*sin(pi*t))+.016*t*t
            cy=.064+.180*t+.034*sin(pi*t)
            cz=1.007-(.652 if side>0 else .557)*t
            width=.019+.080*sin(pi*(.08+.92*t))**.70
            row=[]
            for j in range(17):
                s=-1+2*j/16
                row.append(Vector((cx+width*s,cy+.018*sin(2.5*pi*s+.8*t)*sin(pi*(.10+.85*t))+
                                   side*width*.32*s,cz+.015*s+.037*s*s*t**2)))
            rows.append(row)
        merge_bmesh(bm_sheer,build_loft_tube(rows,closed_u=False,axis_fn=lambda p:p-Vector((0,1,0))))
    # Folded lining on the nearer train. Its white curled edge is readable
    # against the long rose locks even where the outer chiffon is translucent.
    lining=[]
    for sign in (-1,1):
        rows=[]
        for i in range(39):
            t=i/38
            if sign<0:
                cx=-.077-.129*sin(pi*t*.88)+.149*t**3
                cz=.985-.714*t+.069*t**5
            else:
                cx=.072+.114*sin(pi*t*.94)-.050*t**3
                cz=.97-.524*t+.065*t**5
            cy=.076+.156*t+.075*sin(pi*t*.82)
            w=(.014+.057*sin(pi*t)**.68)*(1.-.93*t**6)
            rows.append([Vector((cx+w*s,cy+.014*cos(pi*s)*sin(pi*t)+.035*s*sin(pi*t*1.6),cz+.025*s*t))
                         for s in [j/8-1 for j in range(17)]])
        lining.append((build_loft_tube(rows,closed_u=False,axis_fn=lambda p:p-Vector((0,1,0))),'PearlSilk'))
    train_parts=[(bm_sheer,'Mat_Sheer'),*lining]
    merged=bmesh.new();slots=[]
    for i,(piece,_) in enumerate(train_parts):
        slots.extend([min(i,1)]*len(piece.faces));merge_bmesh(merged,piece)
    sheer_obj=create_mesh_obj('Elysia_GossamerTrain',merged,mats['Mat_Sheer'])
    sheer_obj.data.materials.append(mats['PearlSilk'])
    sheer_obj.data.polygons.foreach_set('material_index',slots)

    # White neck scarf over a gold high collar with a violet four-leaf clasp.
    rib_parts.append((_ellipse_shell([(1.333,0,.006,.054,.042),
                                     (1.346,0,.006,.041,.037),(1.365,0,.006,.034,.033)]), 'LilacSilk'))
    gold_parts.append((_ellipse_shell([(1.336,0,.005,.052,.043),
                                       (1.345,0,.005,.043,.040),(1.351,0,.005,.040,.038)]),'RoseGold'))
    scarf=[(.002,-.041,1.34),(.046,-.074,1.308),(-.070,-.101,1.262),(-.071,-.120,1.214)]
    rib_parts.append((_satin_stroke(scarf,lambda t:.003+.017*sin(pi*t)**.72,.003), 'IvorySilk'))
    gold_parts.append((_satin_stroke([(-.002,-.042,1.339),(.027,-.075,1.305),(-.090,-.097,1.258),(-.073,-.122,1.213)],
                                      lambda t:.0004+.0022*sin(pi*t),.0013),'RoseGold'))
    for sign in (-1.,1.):
        for up in (-1.,1.):
            gold_parts.append((_satin_stroke([(0,-.041,1.337),(sign*.011,-.047,1.337+up*.024),
                                              (sign*.027,-.046,1.337+up*.016),(sign*.019,-.044,1.337+up*.003)],
                                             lambda t:.0008+.002*sin(pi*t),.0015),'RoseGold'))
    gold_parts.append((_cabochon(0,-.047,1.337,.008,.004,.011),'IrisEnamel'))

    # A broad gold leaf crosses the waist from the left, then hooks around a
    # single off-centre ring. Small reversible bell shapes hang from that ring.
    def jewel_stroke(path,width,key='RoseGold',depth=.002):
        gold_parts.append((_satin_stroke(path,width,depth),key))
    jewel_stroke([(-.082,-.040,1.014),(-.068,-.085,1.050),(.020,-.091,1.047),(.060,-.070,.995)],
                 lambda t:.0014+.012*sin(pi*t)**.8)
    jewel_stroke([(-.047,-.080,1.039),(-.017,-.101,1.061),(.038,-.086,1.065),(.063,-.071,1.007)],
                 lambda t:.0009+.009*sin(pi*t)**.75,'Mat_Gold')
    jewel_stroke([(-.068,-.052,.998),(-.049,-.096,1.012),(-.009,-.097,1.027),(.043,-.080,1.017)],
                 lambda t:.0008+.0035*sin(pi*t))
    gold_parts.append((_cabochon(.032,-.092,1.014,.011,.005,.016),'IrisEnamel'))
    for s in (-1.,1.):
        jewel_stroke([(.059,-.079,1.007),(.059+s*.033,-.090,1.004),(.059+s*.034,-.104,.968),(.059,-.102,.966)],
                     .0034)
    for x,z in [(.055,.941),(.078,.951)]:
        jewel_stroke([(.065,-.104,.967),(.066,-.104,.962),(x,-.108,z+.013),(x,-.108,z+.008)],.0014)
        gold_parts.append((_ellipse_shell([(z+.011,x,-.110,.003,.003),(z+.005,x,-.110,.006,.004),
                                           (z-.002,x,-.110,.011,.006)],16),'RoseGold'))
        gold_parts.append((_cabochon(x,-.112,z-.004,.003,.003,.004),'Mat_Gold'))
    for s in (-1,1):
        jewel_stroke([(.069,-.118,.950),(.069+s*.012,-.127,.932),(.071+s*.019,-.130,.910),(.073,-.126,.885)],
                     lambda t:.0010+.0022*sin(pi*t),'Mat_Gold')
    gold_parts.append((_cabochon(.072,-.133,.916,.006,.004,.019),'IrisEnamel'))

    bodice,bodice_out=_costume_mesh('Elysia_Bodice',dress_parts[:fitted_parts],mats,'Mat_Outline_Dress',.0007)
    dress_obj,dress_out=_costume_mesh('Elysia_Tabards',dress_parts[fitted_parts:],mats,'Mat_Outline_Dress',.0007)
    rib_obj,rib_out=_costume_mesh('Elysia_Ribbons',rib_parts,mats,'Mat_Outline_Dress',.00065)
    gold_obj,gold_out=_costume_mesh('Elysia_Jewelry',gold_parts,mats,'Mat_Outline_Dress',.0005)
    return bodice, bodice_out, dress_obj, dress_out, sheer_obj, rib_obj, rib_out, gold_obj, gold_out


# ==============================================================================
# 5. BODY, FINGERS AND COSTUME RIG
# ==============================================================================
def build_armature_and_skin(groups):
    from elysia_gesture import hand_shape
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

    finger_segments = {}
    for side, tag in [(1.0, 'left'), (-1.0, 'right')]:
        add_bone(f'{tag}_shoulder', (side * 0.050, 0.003, 1.304), (side * 0.140, 0.006, 1.300), 'chest')
        add_bone(f'{tag}_upper_arm', (side * 0.140, 0.006, 1.300), (side * 0.258, 0.022, 1.108), f'{tag}_shoulder')
        add_bone(f'{tag}_lower_arm', (side * 0.258, 0.022, 1.108), (side * 0.362, -0.020, 0.928), f'{tag}_upper_arm')
        for joint,parent in [('elbow_fold','upper_arm'),('forearm_roll','lower_arm')]:
            add_bone(f'{tag}_{joint}', (side*.258,.022,1.108), (side*.362,-.020,.928), f'{tag}_{parent}')
        add_bone(f'{tag}_hand', (side * 0.362, -0.020, 0.928), (side * 0.415, -0.040, 0.860), f'{tag}_forearm_roll')
        wrist,_,hand_dir,_,_,digits=hand_shape(side)
        segments=[]
        for name,(points,radius) in digits.items():
            parent=f'{tag}_hand'
            for i,(a,b) in enumerate(zip(points,points[1:])):
                key=f'{tag}_{name}_{i+1}'
                add_bone(key,a,b,parent)
                vec=b-a
                segments.append((key,parent,f'{tag}_{name}_{i+2}' if i<2 else None,
                                 a,vec,1./vec.length_squared,radius))
                parent=key
        finger_segments[tag]=(wrist,hand_dir,segments)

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
        ('hair_back_c', [(0.00, 0.105, 1.56), (0.02, 0.145, 1.20), (0.04, 0.175, 0.78), (0.06, 0.20, 0.31)]),
        ('hair_back_l', [(0.08, 0.080, 1.56), (0.14, 0.135, 1.20), (0.20, 0.17, 0.78), (0.25, 0.20, 0.31)]),
        ('hair_back_r', [(-0.08, 0.080, 1.56), (-0.12, 0.135, 1.20), (-0.16, 0.175, 0.78), (-0.20, 0.20, 0.31)]),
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
        if z < 1.365:
            t = smooth_blend(z, 1.299, 1.355)*(1.-smooth_blend(abs(co.x),.039,.096))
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
            lower=max(0.,2.*t-1.)
            roll=smooth_blend(d_wr,.075,.86)
            return {f'{tag}_upper_arm':max(0.,1.-2.*t), f'{tag}_elbow_fold':1.-abs(2.*t-1.),
                    f'{tag}_lower_arm':lower*(1.-roll), f'{tag}_forearm_roll':lower*roll}
        wrist,aim,segments=finger_segments[tag]
        if (co-wrist).dot(aim)>.017:
            nearest=None
            for key,prior,nxt,a,v,inv,radius in segments:
                along=(co-a).dot(v)*inv
                distance=(co-a-v*max(0.,min(1.,along))).length_squared
                if nearest is None or distance<nearest[0]:
                    nearest=(distance,key,prior,nxt,along,radius)
            ds,key,prior,nxt,u,r=nearest
            if ds<(r+.0034)**2:
                if u<.25:
                    blend=smooth_blend(u,-.24,.25)
                    return {prior:1.-blend,key:blend}
                if nxt and u>.75:
                    blend=smooth_blend(u,.75,1.24)
                    return {key:1.-blend,nxt:blend}
                return {key:1.}
        t = smooth_blend(d_wr, 0.86, 1.06)
        return {f'{tag}_forearm_roll': 1.0 - t, f'{tag}_hand': t}

    def leg_w(co):
        tag = 'left' if co.x >= 0 else 'right'
        z = co.z
        if z > .925:
            return torso_w(co)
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
        t2 = smooth_blend(1.32 - co.z, 0.0, 0.24)
        t3 = smooth_blend(0.93 - co.z, 0.0, 0.30)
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
    def shoulder_w(co):
        edge = .084 + max(0.,1.29-co.z)*.58
        arm = smooth_blend(abs(co.x), edge, edge+.065)
        w = {key: value*(1.-arm) for key,value in torso_w(co).items()}
        for key,value in arm_w(co).items():
            w[key] = w.get(key,0.)+arm*value
        return w
    set_weights(groups['torso'], torso_w)
    set_weights(groups['skin'], shoulder_w)
    set_weights(groups['arms'], arm_w)
    set_weights(groups['legs'], leg_w)
    set_weights(groups['gown'], gown_w)
    set_weights(groups['sheer'], sheer_w)
    return arm_obj


def render_blender_previews(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE_NEXT'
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
    tex_sheer = make_bpy_image('tex_sheer', et.generate_sheer_texture(1024))

    mats = {
        'Mat_Face': make_material('Mat_Face', image=tex_face, roughness=0.91, fill=.76),
        'Mat_Skin': make_material('Mat_Skin', base_hex='#fbe4d9', roughness=0.84, fill=.51),
        'Mat_Sheer': make_material('Mat_Sheer', image=tex_sheer, roughness=0.38, alpha_blend=True, double_sided=True),
        'Mat_Violet': make_material('Mat_Violet', base_hex='#aa88ea', roughness=0.52, double_sided=True),
        'Mat_Crystal': make_material('Mat_Crystal', base_hex='#f9f1ff', roughness=0.30, double_sided=True,fill=.45),
        'Mat_Gold': make_material('Mat_Gold', base_hex='#f4c88f', roughness=0.38, metallic=0.32,fill=.21),
        'Mat_Outline_Skin': make_material('Mat_Outline_Skin', base_hex='#8a4e68', is_outline=True),
        'Mat_Outline_Hair': make_material('Mat_Outline_Hair', base_hex='#b55486', is_outline=True),
        'Mat_Outline_Dress': make_material('Mat_Outline_Dress', base_hex='#7d62a8', is_outline=True),
    }

    print('Building the reference study: head, swept hair, side veil and open-leg regalia...')
    head_obj, head_out, ears_obj, ears_out = build_anime_head(mats)
    hair_obj, hair_out, acc_obj, acc_out, veil_obj = build_elysia_hair(mats)
    torso_obj, torso_out, gloves_obj, gloves_out, legs_obj, legs_out, shoes_obj, shoes_out = build_anime_body(mats)
    bodice,bodice_out,dress_obj,dress_out,sheer_obj,rib_obj,rib_out,gold_obj,gold_out = build_elysia_gown(mats)

    groups = {
        'head': [head_obj, head_out, ears_obj, ears_out, acc_obj, acc_out],
        'hair': [hair_obj, hair_out],
        'veil': [veil_obj],
        'torso': [gold_obj, gold_out, bodice, bodice_out, rib_obj, rib_out],
        'skin': [torso_obj, torso_out],
        'arms': [gloves_obj, gloves_out],
        'legs': [legs_obj, legs_out, shoes_obj, shoes_out],
        'gown': [dress_obj, dress_out],
        'sheer': [sheer_obj],
    }

    print('Binding the body, articulated gloves, skirt, hair and veil...')
    arm_obj = build_armature_and_skin(groups)
    all_objs = [o for lst in groups.values() for o in lst]
    total_tris = sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in all_objs)
    print(f'Built reference study: {len(all_objs)} mesh objects, {total_tris} triangles, {len(arm_obj.data.bones)} bones')

    os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
    from elysia_gesture import animate, set_glb_opening_pose
    animate(arm_obj)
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
        export_animations=True,
        export_animation_mode='ACTIVE_ACTIONS',
        export_anim_slide_to_zero=True,
        export_rest_position_armature=True,
        export_frame_range=True,
        export_frame_step=2,
        export_image_format='AUTO',
    )
    set_glb_opening_pose(OUT_GLB)
    from elysia_studio import save_studio, render_studio_views
    save_studio(arm_obj, os.path.dirname(OUT_GLB))
    if RENDER_DIR:
        render_studio_views(RENDER_DIR)
    print(f'Exported GLB cleanly: {OUT_GLB} ({os.path.getsize(OUT_GLB) / 1024.0:.1f} KiB)')


if __name__ == '__main__':
    main()
