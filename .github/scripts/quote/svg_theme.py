"""AI-drawn SVG sanitizer, exact 2D transform geometry tracker, and perceptual dark-mode color adapter."""

import colorsys
import math
import re
from xml.etree import ElementTree as ET

MAX_AI_SVG_SHAPES = 60
MIN_AI_SVG_SHAPES = 3
MAX_AI_SVG_BYTES = 4096
MAX_AI_SVG_RAW = 16000
MAX_AI_SVG_DEPTH = 6

_SVG_SAFE_SHAPES = frozenset({"path", "circle", "ellipse", "rect", "line", "polyline", "polygon"})
_SVG_SAFE_TAGS = _SVG_SAFE_SHAPES | {"g"}
_SVG_COMMON_ATTRS = frozenset({
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-dasharray", "opacity", "fill-opacity", "stroke-opacity", "transform",
})
_SVG_TAG_ATTRS = {
    "g": _SVG_COMMON_ATTRS,
    "path": _SVG_COMMON_ATTRS | {"d"},
    "circle": _SVG_COMMON_ATTRS | {"cx", "cy", "r"},
    "ellipse": _SVG_COMMON_ATTRS | {"cx", "cy", "rx", "ry"},
    "rect": _SVG_COMMON_ATTRS | {"x", "y", "width", "height", "rx", "ry"},
    "line": _SVG_COMMON_ATTRS | {"x1", "y1", "x2", "y2"},
    "polyline": _SVG_COMMON_ATTRS | {"points"},
    "polygon": _SVG_COMMON_ATTRS | {"points"},
}
_SVG_COLOR_RE = re.compile(
    r"^(?:none|transparent|#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|"
    r"rgb\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)|[a-zA-Z]{3,20})$"
)
_SVG_PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,+\-\seE]+$")
_SVG_POINTS_RE = re.compile(r"^[0-9.,+\-\s]+$")
_SVG_DASH_RE = re.compile(r"^(?:none|[0-9.,\s]+)$")
_SVG_TRANSFORM_OP_RE = re.compile(r"(translate|rotate|scale|skewX|skewY|matrix)\(([0-9.,+\- ]+)\)")
_SVG_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_SVG_NUM_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_SVG_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_SVG_COORD_ATTRS = frozenset({"cx", "cy", "x", "y", "x1", "y1", "x2", "y2"})
_SVG_SIZE_ATTRS = frozenset({"r", "rx", "ry", "width", "height"})
_SVG_OPACITY_ATTRS = frozenset({"opacity", "fill-opacity", "stroke-opacity"})
_SVG_LIGHT_NAMED = frozenset({
    "white", "snow", "ivory", "whitesmoke", "ghostwhite", "aliceblue", "floralwhite",
    "seashell", "mintcream", "azure", "honeydew", "lavenderblush", "linen", "oldlace",
    "beige", "cornsilk", "lightyellow", "lightcyan", "papayawhip", "blanchedalmond",
    "antiquewhite", "lavender", "mistyrose", "lemonchiffon",
})
_SVG_NAMED_RGB = {
    "black": (0, 0, 0), "dimgray": (105, 105, 105), "dimgrey": (105, 105, 105),
    "gray": (128, 128, 128), "grey": (128, 128, 128), "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169), "silver": (192, 192, 192), "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211), "gainsboro": (220, 220, 220), "white": (255, 255, 255),
    "snow": (255, 250, 250), "ivory": (255, 255, 240), "whitesmoke": (245, 245, 245),
    "ghostwhite": (248, 248, 255), "aliceblue": (240, 248, 255), "floralwhite": (255, 250, 240),
    "seashell": (255, 245, 238), "mintcream": (245, 255, 250), "azure": (240, 255, 255),
    "honeydew": (240, 255, 240), "lavenderblush": (255, 240, 245), "linen": (250, 240, 230),
    "oldlace": (253, 245, 230), "beige": (245, 245, 220), "cornsilk": (255, 248, 220),
    "lightyellow": (255, 255, 224), "lightcyan": (224, 255, 255), "papayawhip": (255, 239, 213),
    "blanchedalmond": (255, 235, 205), "antiquewhite": (250, 235, 215), "lavender": (230, 230, 250),
    "mistyrose": (255, 228, 225), "lemonchiffon": (255, 250, 205),
    "red": (255, 0, 0), "crimson": (220, 20, 60), "darkred": (139, 0, 0), "maroon": (128, 0, 0),
    "firebrick": (178, 34, 34), "tomato": (255, 99, 71), "coral": (255, 127, 80),
    "salmon": (250, 128, 114), "orange": (255, 165, 0), "darkorange": (255, 140, 0),
    "gold": (255, 215, 0), "yellow": (255, 255, 0), "khaki": (240, 230, 140),
    "olive": (128, 128, 0), "yellowgreen": (154, 205, 50), "lime": (0, 255, 0),
    "limegreen": (50, 205, 50), "green": (0, 128, 0), "darkgreen": (0, 100, 0),
    "forestgreen": (34, 139, 34), "seagreen": (46, 139, 87), "teal": (0, 128, 128),
    "cyan": (0, 255, 255), "aqua": (0, 255, 255), "turquoise": (64, 224, 208),
    "skyblue": (135, 206, 235), "deepskyblue": (0, 191, 255), "dodgerblue": (30, 144, 255),
    "steelblue": (70, 130, 180), "royalblue": (65, 105, 225), "blue": (0, 0, 255),
    "mediumblue": (0, 0, 205), "darkblue": (0, 0, 139), "navy": (0, 0, 128),
    "midnightblue": (25, 25, 112), "indigo": (75, 0, 130), "purple": (128, 0, 128),
    "rebeccapurple": (102, 51, 153), "blueviolet": (138, 43, 226), "violet": (238, 130, 238),
    "orchid": (218, 112, 214), "magenta": (255, 0, 255), "fuchsia": (255, 0, 255),
    "deeppink": (255, 20, 147), "hotpink": (255, 105, 180), "pink": (255, 192, 203),
    "brown": (165, 42, 42), "saddlebrown": (139, 69, 19), "sienna": (160, 82, 45),
    "chocolate": (210, 105, 30), "peru": (205, 133, 63), "tan": (210, 180, 140),
    "darkslategray": (47, 79, 79), "darkslategrey": (47, 79, 79), "slategray": (112, 128, 144),
    "slategrey": (112, 128, 144), "lightslategray": (119, 136, 153),
    "darkolivegreen": (85, 107, 47), "darkmagenta": (139, 0, 139), "darkviolet": (148, 0, 211),
    "darkslateblue": (72, 61, 139), "darkcyan": (0, 139, 139), "darkgoldenrod": (184, 134, 11),
    "darkkhaki": (189, 183, 107), "darkorchid": (153, 50, 204), "darksalmon": (233, 150, 122),
    "darkseagreen": (143, 188, 143), "darkturquoise": (0, 206, 209), "mediumvioletred": (199, 21, 133),
    "mediumslateblue": (123, 104, 238), "slateblue": (106, 90, 205), "olivedrab": (107, 142, 35),
    "rosybrown": (188, 143, 143), "indianred": (205, 92, 92), "cadetblue": (95, 158, 160),
    "cornflowerblue": (100, 149, 237), "mediumpurple": (147, 112, 219),
    "lightgreen": (144, 238, 144), "lightblue": (173, 216, 230), "lightpink": (255, 182, 193),
    "lightcoral": (240, 128, 128), "lightskyblue": (135, 206, 250), "palegreen": (152, 251, 152),
}
_DARK_CANVAS_RGB = (19 / 255.0, 25 / 255.0, 34 / 255.0)  # dark comic panel #131922
_DARK_CANVAS_LUM = 0.0117
_IDENTITY_MAT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _svg_color_to_rgb(color):
    """Parse a whitelisted SVG color into normalized `(r, g, b)` in `[0, 1]`, or None."""
    c = str(color or "").strip().lower()
    if not c or c in ("none", "transparent"):
        return None
    if c in _SVG_NAMED_RGB:
        r, g, b = _SVG_NAMED_RGB[c]
        return (r / 255.0, g / 255.0, b / 255.0)
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            return tuple(int(ch * 2, 16) / 255.0 for ch in h)
        if len(h) == 6:
            return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        return None
    if c.startswith("rgb(") and c.endswith(")"):
        parts = [p.strip() for p in c[4:-1].split(",")]
        if len(parts) != 3:
            return None
        return tuple(min(255, max(0, int(p))) / 255.0 for p in parts)
    return None


def _rgb_luminance(rgb):
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*(min(255, max(0, int(round(v * 255)))) for v in rgb))


def _contrast_ratio(lum1, lum2):
    hi, lo = max(lum1, lum2), min(lum1, lum2)
    return (hi + 0.05) / (lo + 0.05)


def _contrast_on_dark(rgb):
    return _contrast_ratio(_rgb_luminance(rgb), _DARK_CANVAS_LUM)


def _svg_color_luminance(color):
    """Return sRGB relative luminance in [0, 1] (light-named colors return 0.96 for white-paper ink guard)."""
    c = str(color or "").strip().lower()
    if not c or c in ("none", "transparent"):
        return None
    if c in _SVG_LIGHT_NAMED:
        return 0.96
    rgb = _svg_color_to_rgb(c)
    if rgb is not None:
        return _rgb_luminance(rgb)
    return 0.35


def _dark_mode_color(color, *, is_stroke, has_stroke=False):
    """Adapt an arbitrary light-mode SVG color for the sleek `#131922` dark comic panel."""
    rgb = _svg_color_to_rgb(color)
    if rgb is None:
        return "#dbe4ee" if is_stroke else None
    r, g, b = rgb
    chroma = max(r, g, b) - min(r, g, b)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    # Treat true grays/dark-slates as neutral, while preserving high-saturation daylight pastels (sky/grass).
    is_neutral = chroma < 0.06 or (chroma < 0.14 and s < 0.45)

    if is_neutral:
        if is_stroke:
            if l <= 0.35:
                return "#dbe4ee"
            l_dark = max(0.58, min(0.84, 1.04 - l))
            s_dark = min(s, 0.12)
        else:
            if l >= 0.85:
                return "#1e2736"  # elevated dark-slate panel/bubble (outlined by high-contrast stroke)
            if l <= 0.22:
                return "#dbe4ee"  # black eyes/silhouettes -> soft chalk-white on dark slate
            l_dark = 0.26 + ((0.85 - l) / (0.85 - 0.22)) * 0.52
            s_dark = min(s, 0.16)
        dark_rgb = colorsys.hls_to_rgb(h, l_dark, s_dark)
    else:
        if is_stroke:
            l_dark = l if l >= 0.62 else 0.62 + (l / 0.62) * 0.14
            l_dark = min(0.84, max(0.62, l_dark))
            s_dark = min(0.95, max(0.55, s))
        else:
            if l > 0.82:
                l_dark = 0.18 + (1.0 - l) * 0.36
                s_dark = min(0.58, max(0.32, s * 0.62))
            elif l < 0.46:
                l_dark = 0.52 + (l / 0.46) * 0.14
                s_dark = min(0.92, max(0.55, s))
            else:
                l_dark = min(0.76, max(0.54, l))
                s_dark = min(0.92, s)
        dark_rgb = colorsys.hls_to_rgb(h, l_dark, s_dark)

    target_cr = 4.6 if is_stroke else (0.0 if (has_stroke or l > 0.82) else 3.6)
    if target_cr > 0.0 and _contrast_on_dark(dark_rgb) < target_cr:
        dh, dl, ds = colorsys.rgb_to_hls(*dark_rgb)
        lo, hi = dl, 0.94
        for _ in range(12):
            mid = (lo + hi) * 0.5
            cand = colorsys.hls_to_rgb(dh, mid, ds)
            if _contrast_on_dark(cand) >= target_cr:
                hi = mid
                dark_rgb = cand
            else:
                lo = mid
    return _rgb_to_hex(dark_rgb)


def _mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _mat_apply(mat, px, py):
    a, b, c, d, e, f = mat
    return (a * px + c * py + e, b * px + d * py + f)


def _mat_inv(mat):
    a, b, c, d, e, f = mat
    det = a * d - b * c
    if abs(det) < 1e-9:
        return None
    inv_d = 1.0 / det
    return (
        d * inv_d,
        -b * inv_d,
        -c * inv_d,
        a * inv_d,
        (c * f - d * e) * inv_d,
        (b * e - a * f) * inv_d,
    )


def _parse_svg_transform(expr):
    """Parse whitelisted SVG transform list into a 2D affine matrix `(a, b, c, d, e, f)`."""
    if not expr:
        return _IDENTITY_MAT
    mat = _IDENTITY_MAT
    for m in _SVG_TRANSFORM_OP_RE.finditer(expr):
        op = m.group(1)
        try:
            nums = [float(n) for n in _SVG_NUM_RE.findall(m.group(2))]
        except ValueError:
            continue
        if op == "translate" and len(nums) >= 1:
            op_m = (1.0, 0.0, 0.0, 1.0, nums[0], nums[1] if len(nums) > 1 else 0.0)
        elif op == "scale" and len(nums) >= 1:
            op_m = (nums[0], 0.0, 0.0, nums[1] if len(nums) > 1 else nums[0], 0.0, 0.0)
        elif op == "rotate" and len(nums) >= 1:
            rad = math.radians(nums[0])
            cs, sn = math.cos(rad), math.sin(rad)
            rot = (cs, sn, -sn, cs, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                op_m = _mat_mul(_mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), rot), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                op_m = rot
        elif op == "skewX" and len(nums) >= 1:
            op_m = (1.0, 0.0, math.tan(math.radians(nums[0])), 1.0, 0.0, 0.0)
        elif op == "skewY" and len(nums) >= 1:
            op_m = (1.0, math.tan(math.radians(nums[0])), 0.0, 1.0, 0.0, 0.0)
        elif op == "matrix" and len(nums) == 6:
            op_m = tuple(nums)
        else:
            continue
        mat = _mat_mul(mat, op_m)
    return mat


def _arc_sample_points(x1, y1, rx, ry, phi_deg, large_arc, sweep, x2, y2):
    """Sample 16 points along an SVG elliptical arc (Appendix F.6.5) for conservative containment."""
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-6 or ry < 1e-6 or (abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6):
        return [(x2, y2)]
    phi = math.radians(phi_deg % 360.0)
    cphi, sphi = math.cos(phi), math.sin(phi)
    dx2, dy2 = (x1 - x2) * 0.5, (y1 - y2) * 0.5
    x1p = cphi * dx2 + sphi * dy2
    y1p = -sphi * dx2 + cphi * dy2
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    rx2, ry2 = rx * rx, ry * ry
    den = rx2 * y1p * y1p + ry2 * x1p * x1p
    num = max(0.0, rx2 * ry2 - den)
    coef = math.sqrt(num / den) if den > 1e-12 else 0.0
    if bool(large_arc) == bool(sweep):
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = cphi * cxp - sphi * cyp + (x1 + x2) * 0.5
    cy = sphi * cxp + cphi * cyp + (y1 + y2) * 0.5

    def vec_angle(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = vec_angle(1.0, 0.0, ux, uy)
    dtheta = vec_angle(ux, uy, vx, vy)
    if not sweep and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2.0 * math.pi

    out = []
    for step in range(1, 17):
        t = theta1 + dtheta * (step / 16.0)
        ct, st = math.cos(t), math.sin(t)
        out.append((cx + cphi * rx * ct - sphi * ry * st, cy + sphi * rx * ct + cphi * ry * st))
    return out


def _quad_sample(p0, p1, p2, steps=8):
    out = []
    for k in range(1, steps + 1):
        t = k / float(steps)
        u = 1.0 - t
        out.append((u * u * p0[0] + 2.0 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2.0 * u * t * p1[1] + t * t * p2[1]))
    return out


def _cubic_sample(p0, p1, p2, p3, steps=8):
    out = []
    for k in range(1, steps + 1):
        t = k / float(steps)
        u = 1.0 - t
        u2, t2 = u * u, t * t
        out.append((u2 * u * p0[0] + 3.0 * u2 * t * p1[0] + 3.0 * u * t2 * p2[0] + t2 * t * p3[0],
                    u2 * u * p0[1] + 3.0 * u2 * t * p1[1] + 3.0 * u * t2 * p2[1] + t2 * t * p3[1]))
    return out


def _seg_sample(p0, p1, steps=4):
    return [(p0[0] + (p1[0] - p0[0]) * (k / float(steps)), p0[1] + (p1[1] - p0[1]) * (k / float(steps)))
            for k in range(1, steps + 1)]


def _path_subpaths(d_str):
    """Parse an SVG `d` string into sampled on-curve local-space subpaths (exact Bezier & F.6.5 arc samples)."""
    tokens = _SVG_PATH_TOKEN_RE.findall(d_str or "")
    subpaths, cur, cmd, i = [], [], None, 0
    cx = cy = sx = sy = 0.0
    last_ctrl = None
    last_curve = None

    def flush():
        nonlocal cur
        if cur:
            subpaths.append(cur)
            cur = []

    def take(n):
        nonlocal i
        if i + n > len(tokens):
            return None
        try:
            vals = [float(tokens[i + k]) for k in range(n)]
        except ValueError:
            return None
        i += n
        return vals

    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                if cur and (abs(cx - sx) > 1e-6 or abs(cy - sy) > 1e-6):
                    cur.extend(_seg_sample((cx, cy), (sx, sy), steps=4))
                cx, cy = sx, sy
                flush()
                last_ctrl, last_curve = None, None
            continue
        if not cmd:
            return None
        rel = cmd.islower()
        up = cmd.upper()
        if up == "M":
            vals = take(2)
            if vals is None:
                return None
            flush()
            nx, ny = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            cur = [(nx, ny)]
            cx, cy = nx, ny
            sx, sy = cx, cy
            cmd = "l" if rel else "L"
            last_ctrl, last_curve = None, None
        elif up == "L":
            vals = take(2)
            if vals is None:
                return None
            nx, ny = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_seg_sample((cx, cy), (nx, ny), steps=4))
            cx, cy = nx, ny
            last_ctrl, last_curve = None, None
        elif up == "H":
            vals = take(1)
            if vals is None:
                return None
            nx = (cx + vals[0]) if rel else vals[0]
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_seg_sample((cx, cy), (nx, cy), steps=4))
            cx = nx
            last_ctrl, last_curve = None, None
        elif up == "V":
            vals = take(1)
            if vals is None:
                return None
            ny = (cy + vals[0]) if rel else vals[0]
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_seg_sample((cx, cy), (cx, ny), steps=4))
            cy = ny
            last_ctrl, last_curve = None, None
        elif up == "Q":
            vals = take(4)
            if vals is None:
                return None
            p1 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            p2 = (cx + vals[2], cy + vals[3]) if rel else (vals[2], vals[3])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_quad_sample((cx, cy), p1, p2, steps=8))
            cx, cy = p2
            last_ctrl, last_curve = p1, "Q"
        elif up == "T":
            vals = take(2)
            if vals is None:
                return None
            r1 = (2.0 * cx - last_ctrl[0], 2.0 * cy - last_ctrl[1]) if last_curve == "Q" and last_ctrl else (cx, cy)
            p2 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_quad_sample((cx, cy), r1, p2, steps=8))
            cx, cy = p2
            last_ctrl, last_curve = r1, "Q"
        elif up == "C":
            vals = take(6)
            if vals is None:
                return None
            p1 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            p2 = (cx + vals[2], cy + vals[3]) if rel else (vals[2], vals[3])
            p3 = (cx + vals[4], cy + vals[5]) if rel else (vals[4], vals[5])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_cubic_sample((cx, cy), p1, p2, p3, steps=8))
            cx, cy = p3
            last_ctrl, last_curve = p2, "C"
        elif up == "S":
            vals = take(4)
            if vals is None:
                return None
            r1 = (2.0 * cx - last_ctrl[0], 2.0 * cy - last_ctrl[1]) if last_curve == "C" and last_ctrl else (cx, cy)
            p2 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            p3 = (cx + vals[2], cy + vals[3]) if rel else (vals[2], vals[3])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_cubic_sample((cx, cy), r1, p2, p3, steps=8))
            cx, cy = p3
            last_ctrl, last_curve = p2, "C"
        elif up == "A":
            vals = take(7)
            if vals is None:
                return None
            nx, ny = (cx + vals[5], cy + vals[6]) if rel else (vals[5], vals[6])
            if not cur:
                cur = [(cx, cy)]
            cur.extend(_arc_sample_points(cx, cy, vals[0], vals[1], vals[2], vals[3], vals[4], nx, ny))
            cx, cy = nx, ny
            last_ctrl, last_curve = None, None
        else:
            return None
    flush()
    return subpaths or None


def _path_points(d_str):
    subpaths = _path_subpaths(d_str)
    if not subpaths:
        return None
    return [pt for sp in subpaths for pt in sp]


def _shape_sample_points(el, mat):
    """Return conservative root-space on-shape sample points covering any whitelisted SVG shape."""
    pts = []
    try:
        if el.tag == "circle":
            cx, cy, r = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["r"])
            pts = [(cx, cy)] + [
                (cx + r * math.cos(k * math.pi / 4.0), cy + r * math.sin(k * math.pi / 4.0))
                for k in range(8)
            ]
        elif el.tag == "ellipse":
            cx, cy, rx, ry = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["rx"]), float(el.attrib["ry"])
            pts = [(cx, cy)] + [
                (cx + rx * math.cos(k * math.pi / 4.0), cy + ry * math.sin(k * math.pi / 4.0))
                for k in range(8)
            ]
        elif el.tag == "rect":
            x, y = float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))
            w, h = float(el.attrib["width"]), float(el.attrib["height"])
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x + w * 0.5, y + h * 0.5)]
        elif el.tag == "line":
            x1, y1 = float(el.attrib.get("x1", 0)), float(el.attrib.get("y1", 0))
            x2, y2 = float(el.attrib.get("x2", 0)), float(el.attrib.get("y2", 0))
            pts = [(x1, y1)] + _seg_sample((x1, y1), (x2, y2), steps=4)
        elif el.tag in ("polyline", "polygon"):
            nums = [float(n) for n in _SVG_NUM_RE.findall(el.attrib.get("points", ""))]
            verts = [(nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
            if verts:
                pts = [verts[0]]
                for k in range(len(verts) - 1):
                    pts.extend(_seg_sample(verts[k], verts[k + 1], steps=4))
                if el.tag == "polygon" and len(verts) >= 3:
                    pts.extend(_seg_sample(verts[-1], verts[0], steps=4))
        elif el.tag == "path":
            pts = _path_points(el.attrib.get("d", "")) or []
    except (KeyError, ValueError):
        return None
    if not pts:
        return None
    return [_mat_apply(mat, px, py) for px, py in pts]


def _point_in_polygon(px, py, verts):
    """Exact ray-casting strictly-inside test for a polygon (returns False on boundary edges)."""
    inside = False
    n = len(verts)
    for i in range(n):
        x1, y1 = verts[i]
        x2, y2 = verts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        seg_len2 = dx * dx + dy * dy
        if seg_len2 > 1e-12:
            t = ((px - x1) * dx + (py - y1) * dy) / seg_len2
            if 0.0 <= t <= 1.0:
                if (px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2 < 1e-6:
                    return False
        if (y1 > py) != (y2 > py):
            x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_int:
                inside = not inside
    return inside


def _point_in_subpaths(px, py, subpaths):
    """Even-odd strictly-inside test across one or more closed polygonal subpaths (supports concavities & holes)."""
    parity = False
    for verts in subpaths:
        n = len(verts)
        if n < 3:
            continue
        for i in range(n):
            x1, y1 = verts[i]
            x2, y2 = verts[(i + 1) % n]
            dx, dy = x2 - x1, y2 - y1
            seg_len2 = dx * dx + dy * dy
            if seg_len2 > 1e-12:
                t = ((px - x1) * dx + (py - y1) * dy) / seg_len2
                if 0.0 <= t <= 1.0:
                    if (px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2 < 1e-6:
                        return False
            if (y1 > py) != (y2 > py):
                x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                if px < x_int:
                    parity = not parity
    return parity


def _make_backdrop(el, mat, blended_rgb):
    """Build an exact geometric backdrop descriptor for filled rect, circle, ellipse, polygon, or path shapes."""
    inv = _mat_inv(mat)
    if inv is None:
        return None
    try:
        if el.tag == "rect":
            x, y = float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))
            w, h = float(el.attrib["width"]), float(el.attrib["height"])
            if w < 12.0 or h < 12.0:
                return None
            return ("rect", inv, (x, y, x + w, y + h), blended_rgb)
        if el.tag == "circle":
            cx, cy, r = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["r"])
            if r < 6.0:
                return None
            return ("ellipse", inv, (cx, cy, r, r), blended_rgb)
        if el.tag == "ellipse":
            cx, cy, rx, ry = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["rx"]), float(el.attrib["ry"])
            if rx < 6.0 or ry < 6.0:
                return None
            return ("ellipse", inv, (cx, cy, rx, ry), blended_rgb)
        if el.tag == "polygon":
            nums = [float(n) for n in _SVG_NUM_RE.findall(el.attrib.get("points", ""))]
            verts = [_mat_apply(mat, nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
            if len(verts) < 3:
                return None
            xs, ys = [v[0] for v in verts], [v[1] for v in verts]
            if (max(xs) - min(xs)) < 12.0 or (max(ys) - min(ys)) < 12.0:
                return None
            return ("subpaths", None, [verts], blended_rgb)
        if el.tag == "path":
            raw_subs = _path_subpaths(el.attrib.get("d", ""))
            if not raw_subs:
                return None
            t_subs = [[_mat_apply(mat, px, py) for px, py in sp] for sp in raw_subs if len(sp) >= 3]
            if not t_subs:
                return None
            all_pts = [p for sp in t_subs for p in sp]
            xs, ys = [p[0] for p in all_pts], [p[1] for p in all_pts]
            if (max(xs) - min(xs)) < 12.0 or (max(ys) - min(ys)) < 12.0:
                return None
            return ("subpaths", None, t_subs, blended_rgb)
    except (KeyError, ValueError):
        return None
    return None


def _point_in_backdrop(pt, backdrop):
    kind, inv, geom, _ = backdrop
    px, py = pt
    if kind == "rect":
        lx, ly = _mat_apply(inv, px, py)
        x0, y0, x1, y1 = geom
        return x0 < lx < x1 and y0 < ly < y1
    if kind == "ellipse":
        lx, ly = _mat_apply(inv, px, py)
        cx, cy, rx, ry = geom
        return ((lx - cx) / rx) ** 2 + ((ly - cy) / ry) ** 2 < 1.0
    if kind == "subpaths":
        return _point_in_subpaths(px, py, geom)
    return False


def _backdrop_rgb_for(sample_pts, backdrops, fallback_rgb=_DARK_CANVAS_RGB):
    """Return effective RGB of the topmost exact backdrop covering ALL `sample_pts`, else `fallback_rgb`."""
    if not sample_pts:
        return fallback_rgb
    for bd in reversed(backdrops):
        hits = [_point_in_backdrop(pt, bd) for pt in sample_pts]
        if all(hits):
            return bd[3]
        if any(hits):
            return _DARK_CANVAS_RGB
    return fallback_rgb


def _backdrop_center(bd):
    kind, inv, geom, _ = bd
    if kind == "rect":
        x0, y0, x1, y1 = geom
        fwd = _mat_inv(inv)
        return _mat_apply(fwd, (x0 + x1) * 0.5, (y0 + y1) * 0.5) if fwd else None
    if kind == "ellipse":
        cx, cy, _, _ = geom
        fwd = _mat_inv(inv)
        return _mat_apply(fwd, cx, cy) if fwd else None
    if kind == "subpaths":
        pts = [p for sp in geom for p in sp]
        if not pts:
            return None
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return None


def _pick_dark_color_on_backdrop(raw_color, *, is_stroke, has_stroke, bg_lum):
    """Pick dark-mode color while ensuring interior details/strokes on opaque bright backdrops keep high contrast."""
    cand = _dark_mode_color(raw_color, is_stroke=is_stroke, has_stroke=has_stroke)
    if bg_lum < 0.30 or not cand:
        return cand
    raw_rgb = _svg_color_to_rgb(raw_color)
    cand_rgb = _svg_color_to_rgb(cand)
    if raw_rgb is None or cand_rgb is None:
        return cand
    if _contrast_ratio(_rgb_luminance(raw_rgb), bg_lum) > _contrast_ratio(_rgb_luminance(cand_rgb), bg_lum):
        return _rgb_to_hex(raw_rgb)
    return cand


def _parse_float(val, default):
    if val is None:
        return default
    try:
        num = float(val)
    except ValueError:
        return default
    return num if math.isfinite(num) else default


def _theme_ai_svg_for_dark_mode(safe_ai):
    """Tag a sanitized AI `<g>` fragment with compact CSS classes & emit dark-mode color rules."""
    try:
        root = ET.fromstring(safe_ai)
    except ET.ParseError:
        return safe_ai, ""
    fill_cls = {}
    stroke_cls = {}

    def get_cls(kind, dark_hex):
        table = fill_cls if kind == "f" else stroke_cls
        cls = table.get(dark_hex)
        if cls is None:
            cls = f"a{kind}{len(table)}"
            table[dark_hex] = cls
        return cls

    def lookup_bg(sample_pts, layer_stack):
        # Search innermost isolated group layer outward so sibling shapes inside <g opacity="0.35"> see full-opacity
        # group fills before the group is composited into outer layers!
        for layer_bds in reversed(layer_stack):
            if not sample_pts:
                return _DARK_CANVAS_RGB
            for bd in reversed(layer_bds):
                hits = [_point_in_backdrop(pt, bd) for pt in sample_pts]
                if all(hits):
                    return bd[3]
                if any(hits):
                    return _DARK_CANVAS_RGB
        return _DARK_CANVAS_RGB

    def walk(el, inh_fill=None, inh_stroke=None, inh_sw=None, parent_mat=_IDENTITY_MAT, inh_fop=1.0, layer_stack=None):
        if layer_stack is None:
            layer_stack = [[]]
        cur_mat = _mat_mul(parent_mat, _parse_svg_transform(el.attrib.get("transform")))
        el_op = max(0.0, min(1.0, _parse_float(el.attrib.get("opacity"), 1.0)))
        eff_fop = max(0.0, min(1.0, _parse_float(el.attrib.get("fill-opacity"), inh_fop)))
        eff_fill = el.attrib.get("fill", inh_fill)
        eff_stroke = el.attrib.get("stroke", inh_stroke)
        eff_sw = el.attrib.get("stroke-width", inh_sw)
        sw_zero = eff_sw is not None and _parse_float(eff_sw, 1.0) <= 0.0
        has_stroke = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent") and not sw_zero
        classes = []

        if el.tag == "g":
            if "stroke" in el.attrib and el.attrib["stroke"].lower() not in ("none", "transparent"):
                dark_s = _dark_mode_color(el.attrib["stroke"], is_stroke=True)
                if dark_s:
                    classes.append(get_cls("s", dark_s))
            if "fill" in el.attrib and el.attrib["fill"].lower() not in ("none", "transparent"):
                dark_f = _dark_mode_color(el.attrib["fill"], is_stroke=False, has_stroke=has_stroke)
                if dark_f:
                    classes.append(get_cls("f", dark_f))
            if classes:
                el.attrib["class"] = " ".join(classes)
            # An opacity < 1 group paints children onto an isolated offscreen buffer, then composites once on exit!
            isolates = el_op < 0.999
            if isolates:
                local_bds = []
                child_stack = [*layer_stack, local_bds]
                for child in el:
                    walk(child, eff_fill, eff_stroke, eff_sw, parent_mat=cur_mat, inh_fop=eff_fop, layer_stack=child_stack)
                parent_bds = layer_stack[-1]
                for bd in local_bds:
                    center = _backdrop_center(bd)
                    under = lookup_bg([center], layer_stack) if center else _DARK_CANVAS_RGB
                    comp_rgb = tuple(el_op * fg + (1.0 - el_op) * bg for fg, bg in zip(bd[3], under))
                    parent_bds.append((bd[0], bd[1], bd[2], comp_rgb))
            else:
                for child in el:
                    walk(child, eff_fill, eff_stroke, eff_sw, parent_mat=cur_mat, inh_fop=eff_fop, layer_stack=layer_stack)
            return

        if el.tag in _SVG_SAFE_SHAPES:
            sample_pts = _shape_sample_points(el, cur_mat)
            bg_rgb = lookup_bg(sample_pts, layer_stack)
            bg_lum = _rgb_luminance(bg_rgb)

            if "stroke" in el.attrib and el.attrib["stroke"].lower() not in ("none", "transparent") and not sw_zero:
                dark_s = _pick_dark_color_on_backdrop(
                    el.attrib["stroke"], is_stroke=True, has_stroke=True, bg_lum=bg_lum,
                )
                if dark_s:
                    classes.append(get_cls("s", dark_s))
            elif has_stroke and bg_lum >= 0.30:
                dark_s = _pick_dark_color_on_backdrop(
                    eff_stroke, is_stroke=True, has_stroke=True, bg_lum=bg_lum,
                )
                inh_dark_s = _dark_mode_color(eff_stroke, is_stroke=True)
                if dark_s and dark_s != inh_dark_s:
                    classes.append(get_cls("s", dark_s))

            dark_f = None
            if el.tag not in ("line", "polyline"):
                if "fill" in el.attrib and el.attrib["fill"].lower() not in ("none", "transparent"):
                    dark_f = _pick_dark_color_on_backdrop(
                        el.attrib["fill"], is_stroke=False, has_stroke=has_stroke, bg_lum=bg_lum,
                    )
                    if dark_f:
                        classes.append(get_cls("f", dark_f))
                elif eff_fill is None:
                    dark_f = "#18181b" if bg_lum >= 0.30 else "#dbe4ee"
                    classes.append(get_cls("f", dark_f))
                elif eff_fill.lower() not in ("none", "transparent"):
                    dark_f = _pick_dark_color_on_backdrop(
                        eff_fill, is_stroke=False, has_stroke=has_stroke, bg_lum=bg_lum,
                    )
                    inh_dark_f = _dark_mode_color(eff_fill, is_stroke=False, has_stroke=has_stroke)
                    if dark_f and dark_f != inh_dark_f:
                        classes.append(get_cls("f", dark_f))

                if dark_f:
                    df_rgb = _svg_color_to_rgb(dark_f)
                    if df_rgb is not None:
                        alpha = el_op * eff_fop
                        blended = (
                            df_rgb if alpha >= 0.999
                            else tuple(alpha * fg + (1.0 - alpha) * bg for fg, bg in zip(df_rgb, bg_rgb))
                        )
                        bd = _make_backdrop(el, cur_mat, blended)
                        if bd is not None:
                            layer_stack[-1].append(bd)

        if classes:
            el.attrib["class"] = " ".join(classes)

    walk(root)
    rules = [f".{cls} {{ fill: {hex_c} }}" for hex_c, cls in fill_cls.items()]
    rules += [f".{cls} {{ stroke: {hex_c} }}" for hex_c, cls in stroke_cls.items()]
    return ET.tostring(root, encoding="unicode"), " ".join(rules)


def _enforce_paper_visibility(tag, clean_attrs, inh_fill=None, inh_stroke=None, inh_sw=None):
    """Ensure every AI-drawn SVG shape stays visible on white paper (never white-on-white or stroke-width=0)."""
    eff_fill = clean_attrs.get("fill") if "fill" in clean_attrs else inh_fill
    eff_stroke = clean_attrs.get("stroke") if "stroke" in clean_attrs else inh_stroke
    eff_sw = clean_attrs.get("stroke-width") if "stroke-width" in clean_attrs else inh_sw
    sw_zero = eff_sw is not None and _parse_float(eff_sw, 1.0) <= 0.0

    stroke_lum = _svg_color_luminance(eff_stroke)
    if stroke_lum is not None and stroke_lum > 0.85:
        clean_attrs["stroke"] = "#18181b"
        eff_stroke = "#18181b"
    has_color = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent")
    has_stroke = has_color and not sw_zero

    if tag in ("line", "polyline"):
        if not has_stroke:
            if not has_color:
                clean_attrs["stroke"] = "#18181b"
            clean_attrs["stroke-width"] = "2"
        return
    if eff_fill is not None and eff_fill.lower() in ("none", "transparent"):
        if not has_stroke:
            if not has_color:
                clean_attrs["stroke"] = "#18181b"
            clean_attrs["stroke-width"] = "2"
        return
    fill_lum = _svg_color_luminance(eff_fill)
    if fill_lum is not None and fill_lum > 0.85 and not has_stroke:
        if not has_color:
            clean_attrs["stroke"] = "#18181b"
        clean_attrs["stroke-width"] = "1.5"


def _clean_svg_attr(attr, value):
    val = str(value or "").strip()
    if not val:
        return None
    if attr in ("fill", "stroke"):
        return val if _SVG_COLOR_RE.fullmatch(val) else None
    if attr in _SVG_COORD_ATTRS:
        try:
            num = float(val)
        except ValueError:
            return None
        return f"{max(-500.0, min(1000.0, num)):g}" if math.isfinite(num) else None
    if attr in _SVG_SIZE_ATTRS:
        try:
            num = float(val)
        except ValueError:
            return None
        return f"{max(0.0, min(1000.0, num)):g}" if math.isfinite(num) else None
    if attr == "stroke-width":
        try:
            num = float(val)
        except ValueError:
            return None
        if not math.isfinite(num):
            return None
        if num <= 0.0:
            return "0"
        return f"{max(0.5, min(20.0, num)):g}"
    if attr in _SVG_OPACITY_ATTRS:
        try:
            num = float(val)
        except ValueError:
            return None
        return f"{max(0.35, min(1.0, num)):g}" if math.isfinite(num) else None
    if attr == "stroke-linecap":
        return val if val in ("butt", "round", "square") else None
    if attr == "stroke-linejoin":
        return val if val in ("miter", "round", "bevel") else None
    if attr == "stroke-dasharray":
        return val if (len(val) <= 64 and _SVG_DASH_RE.fullmatch(val)) else None
    if attr == "transform":
        norm = " ".join(val.split())
        if len(norm) > 160:
            return None
        pos, parts = 0, []
        while pos < len(norm):
            if norm[pos] == " ":
                pos += 1
                continue
            m = _SVG_TRANSFORM_OP_RE.match(norm, pos)
            if not m:
                return None
            parts.append(f"{m.group(1)}({m.group(2).strip()})")
            pos = m.end()
        return " ".join(parts) if parts else None
    if attr == "d":
        return val if (len(val) <= 1200 and _SVG_PATH_RE.fullmatch(val)) else None
    if attr == "points":
        return val if (len(val) <= 800 and _SVG_POINTS_RE.fullmatch(val)) else None
    return None


def sanitize_ai_svg(raw_svg):
    """Rebuild an AI-generated SVG fragment into a strictly whitelisted `<g>...</g>`, or return None."""
    if not isinstance(raw_svg, str):
        return None
    text = _SVG_XML_ILLEGAL.sub("", raw_svg).strip()
    if not text or len(text) > MAX_AI_SVG_RAW:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:svg|xml|html)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    if not text or "<!" in text or "<?" in text:
        return None
    wrapped = text if re.match(r"^<(?:svg|g)\b", text) else f"<g>{text}</g>"
    try:
        root = ET.fromstring(wrapped)
    except ET.ParseError:
        return None

    shapes = [0]

    def rebuild(node, depth, inh_fill=None, inh_stroke=None, inh_sw=None):
        if depth > MAX_AI_SVG_DEPTH or shapes[0] >= MAX_AI_SVG_SHAPES:
            return None
        tag = node.tag.split("}")[-1].lower()
        if tag == "svg" and depth == 0:
            tag = "g"
        if tag not in _SVG_SAFE_TAGS:
            return None
        is_shape = tag in _SVG_SAFE_SHAPES
        if is_shape:
            shapes[0] += 1
        allowed = _SVG_TAG_ATTRS[tag]
        clean_attrs = {}
        for k, v in node.attrib.items():
            attr = k.split("}")[-1].lower()
            if attr in allowed:
                cleaned = _clean_svg_attr(attr, v)
                if cleaned is not None:
                    clean_attrs[attr] = cleaned
        if tag == "path" and "d" not in clean_attrs:
            shapes[0] -= 1
            return None
        if tag in ("polyline", "polygon") and "points" not in clean_attrs:
            shapes[0] -= 1
            return None
        if is_shape:
            _enforce_paper_visibility(tag, clean_attrs, inh_fill=inh_fill, inh_stroke=inh_stroke, inh_sw=inh_sw)
        elif tag == "g":
            g_stroke_lum = _svg_color_luminance(clean_attrs.get("stroke"))
            if g_stroke_lum is not None and g_stroke_lum > 0.85:
                clean_attrs["stroke"] = "#18181b"
        out = ET.Element(tag, clean_attrs)
        if tag == "g":
            next_fill = clean_attrs.get("fill", inh_fill)
            next_stroke = clean_attrs.get("stroke", inh_stroke)
            next_sw = clean_attrs.get("stroke-width", inh_sw)
            for child in node:
                rebuilt = rebuild(child, depth + 1, inh_fill=next_fill, inh_stroke=next_stroke, inh_sw=next_sw)
                if rebuilt is not None:
                    out.append(rebuilt)
            if depth > 0 and len(out) == 0:
                return None
        return out

    rebuilt_root = rebuild(root, 0)
    if rebuilt_root is None or shapes[0] < MIN_AI_SVG_SHAPES:
        return None
    if rebuilt_root.tag != "g":
        wrapper = ET.Element("g")
        wrapper.append(rebuilt_root)
        rebuilt_root = wrapper
    serialized = ET.tostring(rebuilt_root, encoding="unicode")
    if len(serialized.encode("utf8")) > MAX_AI_SVG_BYTES:
        return None
    return serialized
