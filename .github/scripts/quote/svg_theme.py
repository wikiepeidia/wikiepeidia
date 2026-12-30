"""AI-drawn SVG sanitizer, 2D transform bounds tracker, and perceptual dark-mode color adapter."""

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
_DARK_CANVAS_LUM = 0.0117  # sRGB relative luminance of dark comic panel #131922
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
    """Return sRGB relative luminance in [0, 1] (light-named colors return >= 0.96 for white-paper ink guard)."""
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


def _path_points(d_str):
    """Extract local-space coordinate vertices & control points from an SVG `d` string."""
    tokens = _SVG_PATH_TOKEN_RE.findall(d_str or "")
    pts, cmd, i = [], None, 0
    cx = cy = sx = sy = 0.0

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
                cx, cy = sx, sy
            continue
        if not cmd:
            break
        rel = cmd.islower()
        up = cmd.upper()
        if up in ("M", "L", "T"):
            vals = take(2)
            if vals is None:
                break
            nx, ny = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            pts.append((nx, ny))
            cx, cy = nx, ny
            if up == "M":
                sx, sy = cx, cy
                cmd = "l" if rel else "L"
        elif up == "H":
            vals = take(1)
            if vals is None:
                break
            cx = (cx + vals[0]) if rel else vals[0]
            pts.append((cx, cy))
        elif up == "V":
            vals = take(1)
            if vals is None:
                break
            cy = (cy + vals[0]) if rel else vals[0]
            pts.append((cx, cy))
        elif up in ("Q", "S"):
            vals = take(4)
            if vals is None:
                break
            p1 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            p2 = (cx + vals[2], cy + vals[3]) if rel else (vals[2], vals[3])
            pts.extend((p1, p2))
            cx, cy = p2
        elif up == "C":
            vals = take(6)
            if vals is None:
                break
            p1 = (cx + vals[0], cy + vals[1]) if rel else (vals[0], vals[1])
            p2 = (cx + vals[2], cy + vals[3]) if rel else (vals[2], vals[3])
            p3 = (cx + vals[4], cy + vals[5]) if rel else (vals[4], vals[5])
            pts.extend((p1, p2, p3))
            cx, cy = p3
        elif up == "A":
            vals = take(7)
            if vals is None:
                break
            nx, ny = (cx + vals[5], cy + vals[6]) if rel else (vals[5], vals[6])
            pts.append((nx, ny))
            cx, cy = nx, ny
        else:
            break
    return pts


def _shape_bounds(el, mat):
    """Return root-space `(x0, y0, x1, y1)` bounds of any whitelisted SVG shape under affine matrix `mat`."""
    pts = []
    try:
        if el.tag == "circle":
            cx, cy, r = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["r"])
            pts = [(cx - r, cy - r), (cx + r, cy - r), (cx - r, cy + r), (cx + r, cy + r)]
        elif el.tag == "ellipse":
            cx, cy, rx, ry = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["rx"]), float(el.attrib["ry"])
            pts = [(cx - rx, cy - ry), (cx + rx, cy - ry), (cx - rx, cy + ry), (cx + rx, cy + ry)]
        elif el.tag == "rect":
            x, y = float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))
            w, h = float(el.attrib["width"]), float(el.attrib["height"])
            pts = [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
        elif el.tag == "line":
            pts = [
                (float(el.attrib.get("x1", 0)), float(el.attrib.get("y1", 0))),
                (float(el.attrib.get("x2", 0)), float(el.attrib.get("y2", 0))),
            ]
        elif el.tag in ("polyline", "polygon"):
            nums = [float(n) for n in _SVG_NUM_RE.findall(el.attrib.get("points", ""))]
            pts = [(nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
        elif el.tag == "path":
            pts = _path_points(el.attrib.get("d", ""))
    except (KeyError, ValueError):
        return None
    if not pts:
        return None
    a, b, c, d, e, f = mat
    tx = [a * px + c * py + e for px, py in pts]
    ty = [b * px + d * py + f for px, py in pts]
    return (min(tx), min(ty), max(tx), max(ty))


def _backdrop_lum_for(bounds, backdrops):
    """Return dark-mode luminance of the topmost already-painted backdrop strictly enclosing `bounds`."""
    if not bounds:
        return _DARK_CANVAS_LUM
    x0, y0, x1, y1 = bounds
    for bx0, by0, bx1, by1, bg_lum in reversed(backdrops):
        if bx0 < x0 and x1 < bx1 and by0 < y0 and y1 < by1:
            return bg_lum
    return _DARK_CANVAS_LUM


def _pick_dark_color_on_backdrop(raw_color, *, is_stroke, has_stroke, bg_lum):
    """Pick dark-mode color while ensuring interior details/strokes on bright backdrops keep high contrast."""
    cand = _dark_mode_color(raw_color, is_stroke=is_stroke, has_stroke=has_stroke)
    if bg_lum < 0.30 or not cand:
        return cand
    raw_rgb = _svg_color_to_rgb(raw_color)
    cand_rgb = _svg_color_to_rgb(cand)
    if raw_rgb is None or cand_rgb is None:
        return cand
    raw_cr = _contrast_ratio(_rgb_luminance(raw_rgb), bg_lum)
    cand_cr = _contrast_ratio(_rgb_luminance(cand_rgb), bg_lum)
    if raw_cr > cand_cr:
        return _rgb_to_hex(raw_rgb)
    return cand


def _theme_ai_svg_for_dark_mode(safe_ai):
    """Tag a sanitized AI `<g>` fragment with compact CSS classes & emit dark-mode color rules."""
    try:
        root = ET.fromstring(safe_ai)
    except ET.ParseError:
        return safe_ai, ""
    fill_cls = {}
    stroke_cls = {}
    backdrops = []  # painter's-order (x0, y0, x1, y1, bg_lum) in root SVG coordinates

    def get_cls(kind, dark_hex):
        table = fill_cls if kind == "f" else stroke_cls
        cls = table.get(dark_hex)
        if cls is None:
            cls = f"a{kind}{len(table)}"
            table[dark_hex] = cls
        return cls

    def walk(el, inh_fill=None, inh_stroke=None, parent_mat=_IDENTITY_MAT):
        cur_mat = _mat_mul(parent_mat, _parse_svg_transform(el.attrib.get("transform")))
        eff_fill = el.attrib.get("fill", inh_fill)
        eff_stroke = el.attrib.get("stroke", inh_stroke)
        has_stroke = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent")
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
        elif el.tag in _SVG_SAFE_SHAPES:
            bounds = _shape_bounds(el, cur_mat)
            bg_lum = _backdrop_lum_for(bounds, backdrops)

            # Stroke color (explicit OR inherited onto a bright interior backdrop!)
            if "stroke" in el.attrib and el.attrib["stroke"].lower() not in ("none", "transparent"):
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

            # Fill color (for fillable area shapes)
            dark_f = None
            if el.tag not in ("line", "polyline"):
                if "fill" in el.attrib and el.attrib["fill"].lower() not in ("none", "transparent"):
                    dark_f = _pick_dark_color_on_backdrop(
                        el.attrib["fill"], is_stroke=False, has_stroke=has_stroke, bg_lum=bg_lum,
                    )
                    if dark_f:
                        classes.append(get_cls("f", dark_f))
                elif eff_fill is None:
                    # Implicit SVG default black fill (#000): stay dark on bright backdrops, chalk-white on dark canvas
                    dark_f = "#18181b" if bg_lum >= 0.30 else "#dbe4ee"
                    classes.append(get_cls("f", dark_f))
                elif eff_fill.lower() not in ("none", "transparent"):
                    dark_f = _pick_dark_color_on_backdrop(
                        eff_fill, is_stroke=False, has_stroke=has_stroke, bg_lum=bg_lum,
                    )
                    inh_dark_f = _dark_mode_color(eff_fill, is_stroke=False, has_stroke=has_stroke)
                    if dark_f and dark_f != inh_dark_f:
                        classes.append(get_cls("f", dark_f))

                if bounds and dark_f and (bounds[2] - bounds[0]) >= 12 and (bounds[3] - bounds[1]) >= 12:
                    df_rgb = _svg_color_to_rgb(dark_f)
                    if df_rgb is not None:
                        backdrops.append((*bounds, _rgb_luminance(df_rgb)))

        if classes:
            el.attrib["class"] = " ".join(classes)
        if el.tag == "g":
            for child in el:
                walk(child, eff_fill, eff_stroke, parent_mat=cur_mat)

    walk(root)
    rules = [f".{cls} {{ fill: {hex_c} }}" for hex_c, cls in fill_cls.items()]
    rules += [f".{cls} {{ stroke: {hex_c} }}" for hex_c, cls in stroke_cls.items()]
    return ET.tostring(root, encoding="unicode"), " ".join(rules)


def _enforce_paper_visibility(tag, clean_attrs, inh_fill=None, inh_stroke=None):
    """Ensure every AI-drawn SVG shape stays clearly visible on white light-mode comic paper."""
    eff_fill = clean_attrs.get("fill") if "fill" in clean_attrs else inh_fill
    eff_stroke = clean_attrs.get("stroke") if "stroke" in clean_attrs else inh_stroke
    stroke_lum = _svg_color_luminance(eff_stroke)
    if stroke_lum is not None and stroke_lum > 0.85:
        clean_attrs["stroke"] = "#18181b"
        eff_stroke = "#18181b"
    has_stroke = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent")
    if tag in ("line", "polyline"):
        if not has_stroke:
            clean_attrs["stroke"] = "#18181b"
            clean_attrs.setdefault("stroke-width", "2")
        return
    if eff_fill is not None and eff_fill.lower() in ("none", "transparent"):
        if not has_stroke:
            clean_attrs["stroke"] = "#18181b"
            clean_attrs.setdefault("stroke-width", "2")
        return
    fill_lum = _svg_color_luminance(eff_fill)
    if fill_lum is not None and fill_lum > 0.85 and not has_stroke:
        clean_attrs["stroke"] = "#18181b"
        clean_attrs.setdefault("stroke-width", "1.5")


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
        return f"{max(0.0, min(20.0, num)):g}" if math.isfinite(num) else None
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

    def rebuild(node, depth, inh_fill=None, inh_stroke=None):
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
            _enforce_paper_visibility(tag, clean_attrs, inh_fill=inh_fill, inh_stroke=inh_stroke)
        elif tag == "g":
            g_stroke_lum = _svg_color_luminance(clean_attrs.get("stroke"))
            if g_stroke_lum is not None and g_stroke_lum > 0.85:
                clean_attrs["stroke"] = "#18181b"
        out = ET.Element(tag, clean_attrs)
        if tag == "g":
            next_fill = clean_attrs.get("fill", inh_fill)
            next_stroke = clean_attrs.get("stroke", inh_stroke)
            for child in node:
                rebuilt = rebuild(child, depth + 1, inh_fill=next_fill, inh_stroke=next_stroke)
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
