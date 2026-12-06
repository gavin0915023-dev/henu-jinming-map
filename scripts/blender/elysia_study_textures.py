"""
Texture painter for the front/back Elysia reference study (Herrscher of Human: Ego).
Uses pure NumPy so it runs directly inside Blender 4.5's bundled Python with zero external deps.
Generates crisp anime facial linework, luminous multi-layered violet-aqua irises, silky sakura
hair strands, pearl-gold embroidered dress fabrics, and translucent starlight veil/train textures.
"""
import math
import numpy as np


def _srgb_hex(hex_str):
    h = hex_str.lstrip('#')
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32) / 255.0


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _blend(canvas, rgb, alpha):
    a = np.clip(alpha, 0.0, 1.0)[..., None]
    canvas[..., :3] = canvas[..., :3] * (1.0 - a) + rgb * a
    canvas[..., 3:4] = np.clip(canvas[..., 3:4] + a * (1.0 - canvas[..., 3:4]), 0.0, 1.0)


def _bezier_samples(pts, n=48):
    """Evaluate a cubic or quadratic Bezier curve into n+1 (x, y, t) points."""
    t = np.linspace(0.0, 1.0, n + 1, dtype=np.float32)
    pts = [np.array(p, dtype=np.float32) for p in pts]
    if len(pts) == 3:
        p = ((1 - t) ** 2)[:, None] * pts[0] + (2 * (1 - t) * t)[:, None] * pts[1] + (t ** 2)[:, None] * pts[2]
    elif len(pts) == 4:
        p = (((1 - t) ** 3)[:, None] * pts[0]
             + (3 * ((1 - t) ** 2) * t)[:, None] * pts[1]
             + (3 * (1 - t) * (t ** 2))[:, None] * pts[2]
             + (t ** 3)[:, None] * pts[3])
    else:
        p = ((1 - t)[:, None]) * pts[0] + t[:, None] * pts[-1]
    return p, t


def _draw_tapered_stroke(canvas, u, v, pts, width_fn, color_hex, opacity=1.0, aa=0.0018, samples=44):
    """Draw a razor-crisp anti-aliased variable-width ink stroke along a Bezier curve."""
    p, ts = _bezier_samples(pts, samples)
    # Tight bounding box optimization
    max_w = max(width_fn(float(x)) for x in np.linspace(0.0, 1.0, 17)) + aa * 3.0
    u0, u1 = float(p[:, 0].min()) - max_w, float(p[:, 0].max()) + max_w
    v0, v1 = float(p[:, 1].min()) - max_w, float(p[:, 1].max()) + max_w
    H, W = u.shape
    ix0 = max(0, int(math.floor(u0 * W)) - 1)
    ix1 = min(W, int(math.ceil(u1 * W)) + 2)
    iy0 = max(0, int(math.floor(v0 * H)) - 1)
    iy1 = min(H, int(math.ceil(v1 * H)) + 2)
    if ix1 <= ix0 or iy1 <= iy0:
        return

    su = u[iy0:iy1, ix0:ix1]
    sv = v[iy0:iy1, ix0:ix1]
    min_sdf = np.full(su.shape, 1e9, dtype=np.float32)

    for i in range(len(p) - 1):
        ax, ay = float(p[i, 0]), float(p[i, 1])
        bx, by = float(p[i + 1, 0]), float(p[i + 1, 1])
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy + 1e-12
        proj = np.clip(((su - ax) * dx + (sv - ay) * dy) / l2, 0.0, 1.0)
        dist = np.hypot(su - (ax + proj * dx), sv - (ay + proj * dy))
        t_seg = np.clip(float(ts[i]) + proj * float(ts[i + 1] - ts[i]), 0.0, 1.0)
        w = np.nan_to_num(width_fn(t_seg), nan=0.0)
        min_sdf = np.minimum(min_sdf, dist - w)

    mask = (1.0 - _smoothstep(-aa, aa, min_sdf)) * opacity
    sub = canvas[iy0:iy1, ix0:ix1]
    _blend(sub, _srgb_hex(color_hex), mask)


def _draw_ellipse(canvas, u, v, cx, cy, rx, ry, color_hex, opacity=1.0, rot=0.0, softness=0.0025):
    H, W = u.shape
    pad = max(rx, ry) + softness * 4.0
    ix0 = max(0, int(math.floor((cx - pad) * W)))
    ix1 = min(W, int(math.ceil((cx + pad) * W)) + 1)
    iy0 = max(0, int(math.floor((cy - pad) * H)))
    iy1 = min(H, int(math.ceil((cy + pad) * H)) + 1)
    if ix1 <= ix0 or iy1 <= iy0:
        return
    du = u[iy0:iy1, ix0:ix1] - cx
    dv = v[iy0:iy1, ix0:ix1] - cy
    c, s = math.cos(rot), math.sin(rot)
    x = du * c + dv * s
    y = -du * s + dv * c
    d = np.hypot(x / rx, y / ry)
    s_norm = softness / max(1e-5, min(rx, ry))
    mask = (1.0 - _smoothstep(1.0 - s_norm, 1.0 + s_norm, d)) * opacity
    _blend(canvas[iy0:iy1, ix0:ix1], _srgb_hex(color_hex), mask)


def _draw_star4(canvas, u, v, cx, cy, r, color_hex, opacity=1.0):
    H, W = u.shape
    pad = r * 1.4
    ix0 = max(0, int(math.floor((cx - pad) * W)))
    ix1 = min(W, int(math.ceil((cx + pad) * W)) + 1)
    iy0 = max(0, int(math.floor((cy - pad) * H)))
    iy1 = min(H, int(math.ceil((cy + pad) * H)) + 1)
    if ix1 <= ix0 or iy1 <= iy0:
        return
    du = np.abs(u[iy0:iy1, ix0:ix1] - cx) / r
    dv = np.abs(v[iy0:iy1, ix0:ix1] - cy) / r
    # 4-point anime sparkle star (astroid)
    d = np.power(du + 1e-6, 0.58) + np.power(dv + 1e-6, 0.58)
    mask = (1.0 - _smoothstep(0.75, 1.05, d)) * opacity
    _blend(canvas[iy0:iy1, ix0:ix1], _srgb_hex(color_hex), mask)


def _grid(size):
    lin = (np.arange(size, dtype=np.float32) + 0.5) / size
    u, v = np.meshgrid(lin, lin)
    # UV v=0 at bottom, v=1 at top (matches Blender image memory layout directly!)
    return u, v


def generate_face_texture(size=1024):
    """
    UV layout for front face projection:
      u in [0, 1] maps X from -0.105m (character right) to +0.105m (character left), center u=0.5
      v in [0, 1] maps Y (height relative to head center) from chin (~0.18) to forehead (~0.85)
      Eyes centered at u = 0.5 +/- 0.145, v = 0.495
      Nose tip at u = 0.5, v = 0.388
      Mouth at u = 0.5, v = 0.296
    """
    u, v = _grid(size)
    img = np.ones((size, size, 4), dtype=np.float32)

    # Warm luminous anime peach-cream skin base (NO ghostly flat white!)
    skin_top = _srgb_hex('#fff0e8')
    skin_mid = _srgb_hex('#fde7dc')
    skin_chin = _srgb_hex('#f8dfd2')
    t_v = _smoothstep(0.18, 0.80, v)[..., None]
    base = skin_chin * (1.0 - t_v) + skin_top * t_v
    # Soft rosy cheek & forehead warmth + gentle outer jaw contour shading
    radial = np.hypot((u - 0.5) * 1.45, (v - 0.50) * 1.12)
    edge_shade = _smoothstep(0.28, 0.72, radial)[..., None]
    img[..., :3] = (base*.94+skin_mid*.06) * (1.0 - 0.052 * edge_shade)
    # Subtle warm upper forehead hair-shadow hint
    fore_sh = _smoothstep(0.68, 0.88, v) * 0.16
    _blend(img, _srgb_hex('#e8c4c2'), fore_sh)
    # Soft under-chin / jaw contour warmth
    chin_sh = (1.0 - _smoothstep(0.14, 0.24, v)) * 0.14
    _blend(img, _srgb_hex('#e5bfb9'), chin_sh)

    # Soft anime airbrushed peach-pink blush + cute specular blush highlights
    for s in (-1.0, 1.0):
        cx = 0.5 + s * 0.205
        _draw_ellipse(img, u, v, cx, 0.392, 0.105, 0.048, '#f1babb', opacity=0.20, softness=0.038)
        _draw_ellipse(img, u, v, cx, 0.394, 0.060, 0.026, '#efacb7', opacity=0.10, softness=0.024)
        # Subtle anime blush gloss dot
        _draw_ellipse(img, u, v, cx + s * 0.026, 0.408, 0.011, 0.004, '#fff8fb', opacity=0.25, softness=0.005)
        # Tiny delicate blush line strokes (very soft, anime style)
        for k in (-0.018, 0.0, 0.018):
            _draw_tapered_stroke(
                img, u, v,
                [(cx + k - 0.005, 0.384), (cx + k + 0.005, 0.400)],
                lambda t: 0.0015 * np.maximum(0.0, np.sin(np.pi * np.clip(t, 0.0, 1.0))),
                '#e67c98', opacity=0.28, aa=0.0012, samples=10
            )

    # ---- EXPRESSIVE ELYSIA EYES (lush, larger Honkai 3rd proportions & sparkling violet-aqua irises) ----
    for s in (-1.0, 1.0):
        ex = 0.5 + s * 0.219
        ey = 0.501
        ew = 0.125
        eh = 0.060

        # Sclera opening mask (curved almond — gently arched top, softly curved bottom)
        du = (u - ex) * s  # +du is outer corner, -du is inner corner
        dv = v - ey
        # Upper and lower lid curves as functions of normalized x in [-1, 1]
        xn = np.clip(du / ew, -1.15, 1.15)
        # Upper lid rises higher toward center-outer, gently sweeps down at corners
        y_top = eh * (0.94 - 0.72 * (xn - 0.08) ** 2 - 0.16 * (xn ** 4) + 0.12*xn)
        # Lower lid curves gently downward with a slight upward lift at outer corner (playful Elysia gaze!)
        y_bot = eh * (-0.68 + 0.64*xn*xn + 0.12*xn)
        in_x = 1.0 - _smoothstep(0.92, 1.04, np.abs(xn))
        in_top = 1.0 - _smoothstep(-0.003, 0.003, dv - y_top)
        in_bot = _smoothstep(-0.003, 0.003, dv - y_bot)
        eye_mask = in_x * in_top * in_bot

        # Soft pastel lavender-pink sclera shading (darker under upper lashes -> bright pearl white below)
        sclera_sh = _smoothstep(-0.025, 0.045, dv)
        sclera_col = _srgb_hex('#fffcfe') * (1.0 - 0.18 * sclera_sh[..., None]) + _srgb_hex('#e0d2ec') * (0.18 * sclera_sh[..., None])
        _blend(img, sclera_col, eye_mask)

        # ---- MULTI-LAYERED ELYSIA IRIS (deep violet top -> orchid lilac -> glowing aqua-pink bottom) ----
        ix_c = ex - s * 0.008  # subtle inward gaze focus (alive, engaging!)
        iy_c = ey - 0.004
        irx, iry = 0.071, 0.074
        idu = (u - ix_c) / irx
        idv = (v - iy_c) / iry
        ir = np.hypot(idu, idv)
        iris_mask = eye_mask * (1.0 - _smoothstep(0.96, 1.03, ir))

        # Radial & vertical gradient inside iris
        v_norm = np.clip((idv + 1.0) * 0.5, 0.0, 1.0)  # 0 bottom, 1 top
        col_top = _srgb_hex('#553368')
        col_mid = _srgb_hex('#b28add')
        col_low = _srgb_hex('#f6a6d8')   # warm sakura-pink lower glow
        col_aqua = _srgb_hex('#d6c7fc')

        iris_rgb = col_mid * (1.0 - _smoothstep(0.42, 0.88, v_norm)[..., None]) + col_top * _smoothstep(0.42, 0.88, v_norm)[..., None]
        # Luminous sakura-pink + crystalline aqua crescent at bottom of iris
        low_ring = _smoothstep(0.28, 0.82, ir) * (1.0 - _smoothstep(0.84, 0.98, ir)) * (1.0 - _smoothstep(0.15, 0.62, v_norm))
        aqua_arc = _smoothstep(0.44, 0.78, ir) * (1.0 - _smoothstep(0.82, 0.94, ir)) * (1.0 - _smoothstep(0.08, 0.45, v_norm))
        iris_rgb = iris_rgb * (1.0 - 0.78 * low_ring[..., None]) + col_low * (0.78 * low_ring[..., None])
        iris_rgb = iris_rgb * (1.0 - 0.55 * aqua_arc[..., None]) + col_aqua * (0.55 * aqua_arc[..., None])

        # Delicate radial iris striations (anime crystalline texture)
        ang = np.arctan2(idv, idu)
        rays = (0.5 + 0.5 * np.sin(ang * 16.0)) * _smoothstep(0.25, 0.75, ir) * (1.0 - _smoothstep(0.75, 0.95, ir))
        iris_rgb = np.clip(iris_rgb + rays[..., None] * 0.08, 0.0, 1.0)

        # Dark crisp iris outer rim (signature anime game clarity!)
        rim = _smoothstep(0.83, 0.95, ir) * (1.0 - _smoothstep(0.98, 1.04, ir))
        iris_rgb = iris_rgb * (1.0 - 0.72 * rim[..., None]) + _srgb_hex('#2f1948') * (0.72 * rim[..., None])

        # Crisp dark-violet pupil + pink-violet inner halo
        pupil = 1.0 - _smoothstep(0.26, 0.35, ir)
        p_halo = _smoothstep(0.28, 0.42, ir) * (1.0 - _smoothstep(0.42, 0.58, ir))
        iris_rgb = iris_rgb * (1.0 - 0.42 * p_halo[..., None]) + _srgb_hex('#f8c2e8') * (0.42 * p_halo[..., None])
        iris_rgb = iris_rgb * (1.0 - 0.88 * pupil[..., None]) + _srgb_hex('#24123a') * (0.88 * pupil[..., None])

        # Upper lash cast shadow across top of iris
        lash_sh = _smoothstep(0.58, 0.92, v_norm) * 0.48
        iris_rgb = iris_rgb * (1.0 - lash_sh[..., None]) + _srgb_hex('#2e1a4a') * (lash_sh[..., None])

        _blend(img, iris_rgb, iris_mask)

        # ---- SPARKLING ANIME CATCHLIGHTS (bring the eyes to life!) ----
        # Main large luminous highlight (upper-left of each iris)
        _draw_ellipse(img, u, v, ix_c - 0.021, iy_c + 0.022, 0.013, 0.012, '#fff9ff', opacity=0.96, rot=-0.25, softness=0.0025)
        # Secondary smaller sparkling dot (lower-right opposite)
        _draw_ellipse(img, u, v, ix_c + 0.022, iy_c - 0.022, 0.009, 0.008, '#f0fbff', opacity=0.92, softness=0.002)
        # Tiny 4-point star glimmer on upper-right rim
        _draw_star4(img, u, v, ix_c + 0.019, iy_c + 0.014, 0.011, '#fff5fc', opacity=0.88)

        # ---- CRISP ANIME EYELASHES & DOUBLE-EYELID LINEWORK ----
        sin_t = lambda t: np.maximum(0.0, np.sin(np.pi * np.clip(t, 0.0, 1.0)))
        # Primary bold curved upper eyelash line (tapered sharply at inner & flared gracefully at outer wing!)
        lash_width = (0.0038 + 0.0063 * _smoothstep(-0.9, 0.6, xn))
        lash = (1.0 - _smoothstep(lash_width - 0.001, lash_width + 0.0015,
                                   np.abs(dv-y_top))) * in_x
        _blend(img, _srgb_hex('#503248'), lash)
        p_upper = [(ex + s*ew*0.86, ey + eh*0.53), (ex + s*ew*1.01, ey + eh*0.30),
                   (ex + s*ew*1.10, ey + eh*0.43), (ex + s*ew*1.17, ey + eh*0.63)]
        _draw_tapered_stroke(
            img, u, v, p_upper,
            lambda t: 0.0068 * (1.0 - t) ** 0.62,
            '#503248', opacity=0.98, aa=0.0012, samples=32
        )
        # Subtle berry-rose upper lash highlight edge (miHoYo signature warm lash tint!)
        p_upper_tint = [
            (ex - s * ew * 0.55, ey + eh * 0.66),
            (ex + s * ew * 0.05, ey + eh * 0.98),
            (ex + s * ew * 0.72, ey + eh * 0.76),
        ]
        _draw_tapered_stroke(
            img, u, v, p_upper_tint,
            lambda t: 0.0028 * sin_t(t),
            '#c86296', opacity=0.58, aa=0.0014, samples=28
        )
        # Outer feathered wing lashes (2 dainty flicks giving Elysia her playful charm!)
        for dy_f, len_f, w_f in [(0.006, 0.018, 0.0024), (0.0, 0.014, 0.002)]:
            _draw_tapered_stroke(
                img, u, v,
                [
                    (ex + s * ew * 0.95, ey + eh * 0.34 + dy_f),
                    (ex + s * (ew * 1.08 + len_f * 0.55), ey + eh * 0.42 + dy_f * 1.1),
                    (ex + s * (ew * 1.08 + len_f), ey + eh * 0.58 + dy_f * 1.3),
                ],
                lambda t, wf=w_f: wf * (np.maximum(0.0, 1.0 - t) ** 0.85),
                '#341b35', opacity=0.92, aa=0.0013, samples=16
            )

        # Crisp fine double-eyelid crease line (双眼皮线) arching delicately above upper lash!
        p_crease = [
            (ex - s * ew * 0.78, ey + eh * 0.76),
            (ex - s * ew * 0.12, ey + eh * 1.44),
            (ex + s * ew * 0.62, ey + eh * 1.34),
            (ex + s * ew * 1.06, ey + eh * 0.86),
        ]
        _draw_tapered_stroke(
            img, u, v, p_crease,
            lambda t: 0.0024 * (sin_t(t) ** 0.65),
            '#6c3d52', opacity=0.82, aa=0.0012, samples=38
        )

        # Delicate lower lash line (crisp at outer half, feathering away toward inner corner)
        p_lower = [
            (ex - s * ew * 0.52, ey - eh * 0.62),
            (ex + s * ew * 0.15, ey - eh * 0.74),
            (ex + s * ew * 0.88, ey - eh * 0.42),
        ]
        _draw_tapered_stroke(
            img, u, v, p_lower,
            lambda t: 0.0026 * (sin_t(t) ** 0.7) * (0.45 + 0.75 * t),
            '#4a2942', opacity=0.78, aa=0.0013, samples=32
        )
        # Soft rosy lower-lid tear-bag highlight (卧蚕 — huge anime liveliness boost!)
        _draw_ellipse(img, u, v, ex + s * 0.005, ey - eh * 0.86, 0.052, 0.011, '#fff3f6', opacity=0.45, softness=0.008)

        # ---- GRACEFUL ARCHED SAKURA-BROWN EYEBROWS ----
        p_brow = [
            (ex - s * ew * 0.84, ey + eh * 1.76),
            (ex - s * ew * 0.16, ey + eh * 2.08),
            (ex + s * ew * 0.64, ey + eh * 1.98),
            (ex + s * ew * 1.10, ey + eh * 1.64),
        ]
        _draw_tapered_stroke(
            img, u, v, p_brow,
            lambda t: 0.0044 * (sin_t(t) ** 0.55) * (1.15 - 0.55 * t),
            '#a16179', opacity=0.84, aa=0.0015, samples=36
        )

    # ---- DELICATE ANIME NOSE LINEWORK (crisp tiny vertical-angled ink tick + warm tip shadow!) ----
    sin_t = lambda t: np.maximum(0.0, np.sin(np.pi * np.clip(t, 0.0, 1.0)))
    _draw_ellipse(img, u, v, 0.500, 0.376, 0.007, 0.015, '#fff8f4', opacity=0.68, softness=0.005)
    _draw_ellipse(img, u, v, 0.507, 0.358, 0.013, 0.014, '#dfa49c', opacity=0.45, rot=-0.25, softness=0.007)
    _draw_tapered_stroke(
        img, u, v,
        [(0.495, 0.378), (0.493, 0.361), (0.503, 0.354)],
        lambda t: 0.0026 * (sin_t(t) ** 0.65),
        '#723e4a', opacity=0.86, aa=0.0011, samples=22
    )

    # ---- PLAYFUL SMILING ANIME MOUTH WITH CRISP LINEWORK & ROSY LIP TINT ----
    _draw_ellipse(img, u, v, 0.500, 0.200, 0.074, 0.013, '#eaadaf', opacity=0.19, softness=0.009)
    _draw_ellipse(img, u, v, 0.500, 0.189, 0.040, 0.010, '#ee9d9d', opacity=0.18, softness=0.008)
    _draw_ellipse(img, u, v, 0.496, 0.188, 0.016, 0.003, '#fff6f9', opacity=0.35, softness=0.003)
    # Crisp smiling mouth ink curve (slightly lifted playful corners + cute center dip!)
    p_mouth_l = [(0.421, 0.211), (0.449, 0.197), (0.474, 0.199), (0.500, 0.200)]
    p_mouth_r = [(0.500, 0.200), (0.524, 0.199), (0.551, 0.199), (0.578, 0.213)]
    for curve in (p_mouth_l, p_mouth_r):
        _draw_tapered_stroke(
            img, u, v, curve,
            lambda t: 0.0024 * (0.38 + 0.62 * sin_t(t)),
            '#975f68', opacity=0.84, aa=0.0011, samples=26
        )
    _draw_tapered_stroke(
        img, u, v,
        [(0.483, 0.175), (0.500, 0.171), (0.517, 0.175)],
        lambda t: 0.0019 * sin_t(t),
        '#b8727c', opacity=0.52, aa=0.0011, samples=16
    )

    return np.clip(img, 0.0, 1.0)


def petal_silk(color, phase=0., size=384, pearl_root=False):
    """Paint cel-shaped reflections along a lock rather than horizontal bands.
    U wraps around the lenticular cross section; V follows tip to root."""
    u,v = _grid(size)
    img = np.ones((size,size,4),np.float32)
    img[:,:,:3] = _srgb_hex(color)
    wave = np.sin(math.tau*u)
    # The long satin flash narrows to a point before it reaches either end.
    envelope = np.maximum(0., np.sin(math.pi*np.clip((v-.11)/.79,0.,1.)))**.85
    locus = -.33 + .32*np.sin(1.7*math.pi*v+phase)
    dist = np.abs(wave-locus)
    _blend(img, _srgb_hex('#fff3f4'), .59*envelope*(1.-_smoothstep(.08*envelope,.35*envelope+.007,dist)))
    flick = np.abs(wave-locus-.29)
    _blend(img, _srgb_hex('#fff4f9'), .37*envelope**3*(1.-_smoothstep(.013,.044,flick)))
    edge = _smoothstep(.66,.98,wave)*(.20+.80*np.sin(math.pi*v)**.5)
    _blend(img, _srgb_hex('#c47f9e'), .21*edge)
    top = .18*_smoothstep(.6,1.,v)
    _blend(img, _srgb_hex('#ffdfeb'), top)
    groove=np.abs(wave-(.50+.21*np.sin(1.34*math.pi*v+phase)))
    _blend(img,_srgb_hex('#cf87a7'),.18*envelope**1.7*(1.-_smoothstep(.012,.039,groove)))
    if pearl_root:
        _blend(img,_srgb_hex('#f2bacf'),.90*_smoothstep(.36,.90,v))
    return img


def generate_hair_texture(size=1024):
    """Silky sakura-pink hair texture (v=0 tip -> v=1 crown) with fine strands & angel-ring highlights."""
    u, v = _grid(size)
    img = np.ones((size, size, 4), dtype=np.float32)

    # Rich Honkai 3rd Elysia hair palette: luminous sakura pink at crown -> warm rose-orchid -> pastel lavender-pink tips
    c_tip = _srgb_hex('#f2b8df')
    c_mid = _srgb_hex('#f8a3c8')
    c_rich = _srgb_hex('#ec84b4')
    c_root = _srgb_hex('#ffd0e5')

    t1 = _smoothstep(0.0, 0.38, v)[..., None]
    t2 = _smoothstep(0.38, 0.78, v)[..., None]
    t3 = _smoothstep(0.78, 1.0, v)[..., None]
    col = c_tip * (1 - t1) + c_mid * t1
    col = col * (1 - t2) + c_rich * t2
    col = col * (1 - t3) + c_root * t3

    # Fine anisotropic hair strand striations along V
    fibers = (
        0.45 * np.sin(u * math.pi * 44.0 + np.sin(v * 7.0) * 0.4)
        + 0.30 * np.sin(u * math.pi * 108.0 + 1.3)
        + 0.25 * np.sin(u * math.pi * 210.0 + 2.7)
    )
    col = col * (1.0 + 0.055 * fibers[..., None])

    # Crisp anime zig-zag angel-ring specular highlight band (天使光环) around v ~ 0.68
    zig = 0.032 * np.sin(u * math.pi * 18.0) + 0.016 * np.cos(u * math.pi * 38.0)
    ring_d = np.abs(v - (0.68 + zig))
    halo_main = (1.0 - _smoothstep(0.014, 0.042, ring_d)) * (0.55 + 0.45 * np.clip(fibers, -0.3, 1.0))
    halo_sub = (1.0 - _smoothstep(0.008, 0.024, np.abs(v - (0.58 + zig * 0.7)))) * 0.38
    hl_col = _srgb_hex('#fff6fb')
    col = col * (1.0 - 0.58 * halo_main[..., None]) + hl_col * (0.58 * halo_main[..., None])
    col = col * (1.0 - 0.35 * halo_sub[..., None]) + hl_col * (0.35 * halo_sub[..., None])

    # Subtle rose-violet inner depth along bottom tips
    tip_glow = (1.0 - _smoothstep(0.0, 0.16, v))[..., None]
    col = col * (1.0 - 0.16 * tip_glow) + _srgb_hex('#d9b6f8') * (0.16 * tip_glow)

    img[..., :3] = np.clip(col, 0.0, 1.0)
    return img


def generate_dress_texture(size=1024):
    """
    Elegant pearlescent ivory-white & pastel lavender gown texture (v=0 hem -> v=1 waist/top).
    Features soft satin sheen, delicate pastel lavender lower gradient, scalloped gold embroidery,
    and fine lace linework along the skirt hem.
    """
    u, v = _grid(size)
    img = np.ones((size, size, 4), dtype=np.float32)

    c_top = _srgb_hex('#fffdff')
    c_mid = _srgb_hex('#f8f2fc')
    c_hem = _srgb_hex('#e5d8f7')
    c_blush = _srgb_hex('#fce4f2')

    t_v = _smoothstep(0.05, 0.72, v)[..., None]
    col = c_hem * (1.0 - t_v) + c_mid * t_v
    t_top = _smoothstep(0.65, 1.0, v)[..., None]
    col = col * (1.0 - t_top) + c_top * t_top

    # Soft vertical satin fold luster & pastel sakura-blush shimmer
    pleats = 0.5 + 0.5 * np.cos(u * math.pi * 24.0)
    col = col * (0.96 + 0.04 * pleats[..., None])
    blush_band = _smoothstep(0.18, 0.34, v) * (1.0 - _smoothstep(0.38, 0.62, v)) * 0.28
    col = col * (1.0 - blush_band[..., None]) + c_blush * (blush_band[..., None])

    img[..., :3] = np.clip(col, 0.0, 1.0)

    # ---- DELICATE SCALLOPED GOLD & LAVENDER FILIGREE HEM EMBROIDERY ----
    scallop = 0.022 * np.abs(np.sin(u * math.pi * 12.0))
    # Crisp lavender inner shadow trim
    band_lav = 1.0 - _smoothstep(0.008, 0.022, np.abs(v - (0.058 + scallop)))
    _blend(img, _srgb_hex('#9b82cc'), band_lav * 0.72)
    # Crisp metallic champagne-gold double border lines
    gold1 = 1.0 - _smoothstep(0.0025, 0.0065, np.abs(v - (0.072 + scallop)))
    gold2 = 1.0 - _smoothstep(0.0020, 0.0052, np.abs(v - (0.032 + scallop * 0.65)))
    _blend(img, _srgb_hex('#e7c478'), np.clip(gold1 + gold2, 0.0, 1.0) * 0.94)
    # Delicate floral diamond motifs along scalloped arches
    arch_u = (u * 12.0) % 1.0 - 0.5
    arch_v = (v - (0.125 + scallop * 0.5)) * 6.5
    dia = np.abs(arch_u) * 2.2 + np.abs(arch_v) * 1.6
    diamond_line = (1.0 - _smoothstep(0.04, 0.09, np.abs(dia - 0.32))) * 0.85
    diamond_fill = (1.0 - _smoothstep(0.16, 0.24, dia)) * 0.65
    _blend(img, _srgb_hex('#f2b6dc'), diamond_fill)
    _blend(img, _srgb_hex('#deb868'), diamond_line)

    # Upper sweetheart bodice gold lace band (v near 0.90)
    top_wave = 0.014 * np.cos(u * math.pi * 8.0)
    top_gold = 1.0 - _smoothstep(0.003, 0.008, np.abs(v - (0.91 + top_wave)))
    _blend(img, _srgb_hex('#e6c274'), top_gold * 0.92)

    return np.clip(img, 0.0, 1.0)


def generate_sheer_texture(size=1024):
    """
    Translucent iridescent gossamer veil / flowing gown train RGBA texture (v=0 tip -> v=1 attachment).
    Softly fades at edges with shimmering champagne-gold trim & subtle constellation sparkles.
    """
    u, v = _grid(size)
    img = np.zeros((size, size, 4), dtype=np.float32)

    # Iridescent pearl-lavender -> dreamy pastel pink -> crystalline sky-cyan hint
    c_top = _srgb_hex('#fff5fc')
    c_mid = _srgb_hex('#d8c4ff')
    c_tip = _srgb_hex('#f6bfe4')
    c_sky = _srgb_hex('#bce8ff')

    t_v = _smoothstep(0.0, 0.85, v)[..., None]
    col = c_tip * (1.0 - t_v) + c_top * t_v
    mid_band = np.sin(np.pi * v)[..., None]
    col = col * (1.0 - 0.52 * mid_band) + c_mid * (0.52 * mid_band)
    irid = (0.5 + 0.5 * np.sin((u * 3.0 + v * 2.0) * math.pi))[..., None]
    col = col * (1.0 - 0.22 * irid) + c_sky * (0.22 * irid)

    # Sheer silk alpha (more opaque near gold border and attachment, softly ethereal in center)
    edge_u = np.minimum(u, 1.0 - u)
    edge_v = np.minimum(v, 1.0 - v)
    edge_fade = _smoothstep(0.0, 0.05, edge_u) * _smoothstep(0.0, 0.06, v)
    base_alpha = (0.48 + 0.26 * _smoothstep(0.45, 0.98, v) + 0.14 * (1.0 - _smoothstep(0.04, 0.16, edge_u))) * edge_fade

    img[..., :3] = col
    img[..., 3] = np.clip(base_alpha, 0.0, 0.92)

    # Shimmering gold trim piping along both side edges & curved bottom hem
    border_u = 1.0 - _smoothstep(0.008, 0.022, np.abs(edge_u - 0.048))
    border_v = (1.0 - _smoothstep(0.008, 0.022, np.abs(v - (0.065 + 0.028 * np.sin(u * math.pi))))) * _smoothstep(0.02, 0.06, edge_u)
    trim = np.clip(border_u * _smoothstep(0.04, 0.09, v) + border_v, 0.0, 1.0)
    _blend(img, _srgb_hex('#f0d08a'), trim * 0.95)
    img[..., 3] = np.maximum(img[..., 3], trim * 0.95)

    # Starlight sparkles scattered gently across the gossamer fabric
    rng = np.random.default_rng(2026)
    for _ in range(42):
        sx = float(rng.uniform(0.10, 0.90))
        sy = float(rng.uniform(0.12, 0.88))
        sr = float(rng.uniform(0.008, 0.022))
        _draw_star4(img, u, v, sx, sy, sr, '#ffffff', opacity=0.82)

    return np.clip(img, 0.0, 1.0)


def generate_body_texture(size=1024):
    """
    Body/Limb texture (v=0 feet -> v=1 shoulders/neck) with luminous warm anime skin,
    white pearlescent thigh-high stockings with pastel-lavender lace tops & gold garters,
    and dainty crystal-white opera gloves.
    """
    u, v = _grid(size)
    img = np.ones((size, size, 4), dtype=np.float32)

    # Warm luminous peach skin base
    c_skin = _srgb_hex('#fde9df')
    c_warm = _srgb_hex('#f6d3ca')
    img[..., :3] = c_skin * (0.94 + 0.06 * v[..., None]) + c_warm * (0.06 * (1.0 - v[..., None]))

    # Subtle rosy blush on knees (v ~ 0.30) and collar/shoulders (v ~ 0.85)
    knee_blush = np.exp(-((v - 0.31) / 0.045) ** 2) * 0.22
    _blend(img, _srgb_hex('#f6b4be'), knee_blush)

    # White-pearl lace-topped thigh-high stockings (v < 0.44 on legs region, mapped separately via UV)
    stock = 1.0 - _smoothstep(0.425, 0.445, v)
    stock_col = _srgb_hex('#fbf8ff') * (0.90 + 0.10 * _smoothstep(0.0, 0.42, v)[..., None]) + _srgb_hex('#dfd5f4') * (0.10 * (1.0 - _smoothstep(0.0, 0.42, v)[..., None]))
    _blend(img, stock_col, stock)
    # Scalloped lavender-gold lace garter band at v ~ 0.435
    scallop = 0.010 * np.abs(np.sin(u * math.pi * 16.0))
    garter_lav = 1.0 - _smoothstep(0.005, 0.014, np.abs(v - (0.432 + scallop)))
    garter_gold = 1.0 - _smoothstep(0.0025, 0.006, np.abs(v - (0.422 + scallop * 0.7)))
    _blend(img, _srgb_hex('#b496e2'), garter_lav * 0.85)
    _blend(img, _srgb_hex('#e8c67c'), garter_gold * 0.92)

    return np.clip(img, 0.0, 1.0)
