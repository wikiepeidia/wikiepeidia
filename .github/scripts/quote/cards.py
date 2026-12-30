"""Additional self-hosted SVG quote card UIs mimicking popular README quote, joke, and comic widgets."""

import colorsys
import math
import re
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

EXTRA_QUOTE_CARDS = (
    ("joke", Path("images/ai-quote-joke.svg")),
    ("humor", Path("images/ai-quote-humor.svg")),
    ("bracket", Path("images/ai-quote-bracket.svg")),
    ("editorial", Path("images/ai-quote-editorial.svg")),
    ("daily", Path("images/ai-quote-daily.svg")),
    ("xkcd", Path("images/ai-quote-xkcd.svg")),
)

STYLE_PROFILES = {
    "classic": "chaos_lore",
    "bracket": "chaos_lore",
    "daily": "chaos_lore",
    "humor": "anime_game_pc",
    "editorial": "anime_game_pc",
    "xkcd": "xkcd_slop",
    "joke": "qa_antijoke",
}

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


def _contrast_on_dark(rgb):
    lum = _rgb_luminance(rgb)
    hi, lo = max(lum, _DARK_CANVAS_LUM), min(lum, _DARK_CANVAS_LUM)
    return (hi + 0.05) / (lo + 0.05)


def _svg_color_luminance(color):
    """Return approximate sRGB relative luminance in [0, 1], or None for none/transparent."""
    c = str(color or "").strip().lower()
    if not c or c in ("none", "transparent"):
        return None
    rgb = _svg_color_to_rgb(c)
    if rgb is not None:
        return _rgb_luminance(rgb)
    if c in _SVG_LIGHT_NAMED:
        return 0.96
    return 0.35  # fallback for rare CSS named colors not in _SVG_NAMED_RGB


def _dark_mode_color(color, *, is_stroke, has_stroke=False):
    """Adapt an arbitrary light-mode SVG color for the sleek `#131922` dark comic panel.

    Preserves chromatic hue (red stays red, Pikachu stays yellow, blue stays blue), inverts
    neutrals cleanly (black ink -> `#e6edf3`, white surfaces -> elevated slate `#1e2736`),
    darkens pale pastel backgrounds into deep night tints, and enforces WCAG contrast floors
    so strokes and unstroked shapes stay crisp without a blinding white flashbang box.
    """
    rgb = _svg_color_to_rgb(color)
    if rgb is None:
        return "#e6edf3" if is_stroke else None
    r, g, b = rgb
    chroma = max(r, g, b) - min(r, g, b)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    # Treat true grays/dark-slates as neutral, but keep high-saturation daylight pastels chromatic (sky/grass)!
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
                # Daylight pastel sky/grass/cream -> rich deep twilight tint keeping hue
                l_dark = 0.18 + (1.0 - l) * 0.36
                s_dark = min(0.58, max(0.32, s * 0.62))
            elif l < 0.46:
                # Deep navy/maroon/forest -> bright jewel tone that pops on #131922
                l_dark = 0.52 + (l / 0.46) * 0.14
                s_dark = min(0.92, max(0.55, s))
            else:
                l_dark = min(0.76, max(0.54, l))
                s_dark = min(0.92, s)
        dark_rgb = colorsys.hls_to_rgb(h, l_dark, s_dark)

    # Enforce WCAG contrast against #131922 for all strokes and unstroked fills (never invisible!)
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


def _shape_bounds(el):
    """Return simple local `(x0, y0, x1, y1)` bounds for basic filled backdrop/detail shapes, or None."""
    if "transform" in el.attrib:
        return None
    try:
        if el.tag == "circle":
            cx, cy, r = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["r"])
            return (cx - r, cy - r, cx + r, cy + r)
        if el.tag == "ellipse":
            cx, cy, rx, ry = float(el.attrib["cx"]), float(el.attrib["cy"]), float(el.attrib["rx"]), float(el.attrib["ry"])
            return (cx - rx, cy - ry, cx + rx, cy + ry)
        if el.tag == "rect":
            x, y = float(el.attrib.get("x", 0)), float(el.attrib.get("y", 0))
            w, h = float(el.attrib["width"]), float(el.attrib["height"])
            return (x, y, x + w, y + h)
    except (KeyError, ValueError):
        return None
    return None


def _theme_ai_svg_for_dark_mode(safe_ai):
    """Tag a sanitized AI `<g>` fragment with compact CSS classes & emit dark-mode color rules."""
    try:
        root = ET.fromstring(safe_ai)
    except ET.ParseError:
        return safe_ai, ""
    fill_cls = {}
    stroke_cls = {}
    backdrops = []  # painter's-order (x0, y0, x1, y1, is_bright) of filled shapes

    def get_cls(kind, dark_hex):
        table = fill_cls if kind == "f" else stroke_cls
        cls = table.get(dark_hex)
        if cls is None:
            cls = f"a{kind}{len(table)}"
            table[dark_hex] = cls
        return cls

    def _on_bright_backdrop(el):
        b = _shape_bounds(el)
        if not b or (b[2] - b[0]) > 18 or (b[3] - b[1]) > 18:
            return False
        cx, cy = (b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5
        for x0, y0, x1, y1, is_bright in reversed(backdrops):
            if x0 < cx < x1 and y0 < cy < y1:
                return is_bright
        return False

    def walk(el, inh_fill=None, inh_stroke=None, in_transformed_g=False):
        eff_fill = el.attrib.get("fill", inh_fill)
        eff_stroke = el.attrib.get("stroke", inh_stroke)
        has_stroke = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent")
        transformed = in_transformed_g or ("transform" in el.attrib)
        classes = []

        if "stroke" in el.attrib and el.attrib["stroke"].lower() not in ("none", "transparent"):
            dark_s = _dark_mode_color(el.attrib["stroke"], is_stroke=True)
            if dark_s:
                classes.append(get_cls("s", dark_s))

        if el.tag == "g":
            if "fill" in el.attrib and el.attrib["fill"].lower() not in ("none", "transparent"):
                dark_f = _dark_mode_color(el.attrib["fill"], is_stroke=False, has_stroke=has_stroke)
                if dark_f:
                    classes.append(get_cls("f", dark_f))
        elif el.tag in _SVG_SAFE_SHAPES and el.tag not in ("line", "polyline"):
            dark_f = None
            if "fill" in el.attrib and el.attrib["fill"].lower() not in ("none", "transparent"):
                raw_lum = _svg_color_luminance(el.attrib["fill"])
                if raw_lum is not None and raw_lum <= 0.12 and not transformed and _on_bright_backdrop(el):
                    dark_f = "#18181b"  # keep dark pupils/details dark on bright yellow/colorful faces!
                else:
                    dark_f = _dark_mode_color(el.attrib["fill"], is_stroke=False, has_stroke=has_stroke)
                if dark_f:
                    classes.append(get_cls("f", dark_f))
            elif eff_fill is None:
                # Implicit SVG default black fill (#000): stay dark on bright faces, else chalk-white on dark slate
                dark_f = "#18181b" if (not transformed and _on_bright_backdrop(el)) else "#dbe4ee"
                classes.append(get_cls("f", dark_f))
            elif eff_fill.lower() not in ("none", "transparent"):
                raw_lum = _svg_color_luminance(eff_fill)
                if raw_lum is not None and raw_lum <= 0.12 and not transformed and _on_bright_backdrop(el):
                    dark_f = "#18181b"
                    classes.append(get_cls("f", dark_f))
                else:
                    dark_f = _dark_mode_color(eff_fill, is_stroke=False, has_stroke=has_stroke)

            if not transformed and dark_f:
                bounds = _shape_bounds(el)
                if bounds and (bounds[2] - bounds[0]) >= 16 and (bounds[3] - bounds[1]) >= 16:
                    backdrops.append((*bounds, (_svg_color_luminance(dark_f) or 0.0) >= 0.35))

        if classes:
            el.attrib["class"] = " ".join(classes)
        if el.tag == "g":
            for child in el:
                walk(child, eff_fill, eff_stroke, in_transformed_g=transformed)

    walk(root)
    rules = [f".{cls} {{ fill: {hex_c} }}" for hex_c, cls in fill_cls.items()]
    rules += [f".{cls} {{ stroke: {hex_c} }}" for hex_c, cls in stroke_cls.items()]
    return ET.tostring(root, encoding="unicode"), " ".join(rules)


def _enforce_paper_visibility(tag, clean_attrs, inh_fill=None, inh_stroke=None):
    """Ensure every AI-drawn SVG shape stays clearly visible on the white/light comic paper in light & dark mode."""
    eff_fill = clean_attrs.get("fill") if "fill" in clean_attrs else inh_fill
    eff_stroke = clean_attrs.get("stroke") if "stroke" in clean_attrs else inh_stroke
    stroke_lum = _svg_color_luminance(eff_stroke)
    # If the AI assumed dark mode and drew white/near-white ink, remap stroke to crisp dark comic ink.
    if stroke_lum is not None and stroke_lum > 0.85:
        clean_attrs["stroke"] = "#18181b"
        eff_stroke = "#18181b"
    has_stroke = bool(eff_stroke) and eff_stroke.lower() not in ("none", "transparent")
    if tag in ("line", "polyline"):
        if not has_stroke:
            clean_attrs["stroke"] = "#18181b"
            clean_attrs.setdefault("stroke-width", "2")
        return
    # Shapes with area: missing fill defaults to black in SVG; explicit/inherited none/transparent needs a visible stroke.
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

_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', "
    "'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', "
    "'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', "
    "'Apple Symbols', 'Noto Sans Symbols 2', sans-serif"
)
_SERIF = f"'Noto Serif', 'Times New Roman', 'Palatino Linotype', Georgia, {_SANS}"
_COMIC = f"'Comic Neue', 'Comic Sans MS', 'Chalkboard SE', 'Segoe Print', {_SANS}"
_MONO = "ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace"

_HUMOR_STYLE = f"""
.surface {{ fill: #fffefe; stroke: #e5d5c8; stroke-width: 1 }}
.stripe {{ fill: url(#hm-bar) }}
.mark {{ font: normal 700 22px Georgia, 'Times New Roman', serif; fill: #ea580c }}
.q {{ font: italic 16px {_SANS}; fill: #1f2328 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 14.5px {_MONO}; fill: #b45309 }}
.author {{ font: italic 600 14.5px {_SANS}; fill: #c2410c }}
.author.upright {{ font-style: normal }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #3b2d24 }}
  .mark {{ fill: #fb923c }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #fdba74 }}
}}
"""

_EDITORIAL_STYLE = f"""
.surface {{ fill: #f6f8fa; stroke: #d1d9e0; stroke-width: 1 }}
.mark-art {{ fill: #5b6ee1; opacity: 0.28 }}
.q {{ font: italic 16.5px {_SERIF}; fill: #1f2328 }}
.q.upright {{ font-style: normal; font-family: {_SANS} }}
.code {{ font: normal 600 14px {_MONO}; fill: #b45309 }}
.author {{ font: 600 13.5px {_SANS}; fill: #4f46e5 }}
.dot-on {{ fill: #5b6ee1 }}
.dot-off, .track {{ fill: #cbd5e1 }}
.prog {{ fill: #5b6ee1; transform-box: fill-box; transform-origin: left center; animation: ed-prog 8s linear infinite }}
@keyframes ed-prog {{ 0% {{ transform: scaleX(0.08) }} 100% {{ transform: scaleX(1) }} }}
@media (prefers-reduced-motion: reduce) {{ .prog {{ animation: none }} }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #161b22; stroke: #30363d }}
  .mark-art {{ fill: #818cf8; opacity: 0.34 }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #a5b4fc }}
  .dot-on, .prog {{ fill: #818cf8 }}
  .dot-off, .track {{ fill: #30363d }}
}}
"""

_BRACKET_STYLE = f"""
.surface {{ fill: #fffefe; stroke: #d1d9e0; stroke-width: 1 }}
.bracket {{ fill: #24292f }}
.q {{ font: 500 15.5px {_SANS}; fill: #1d4ed8 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 14px {_MONO}; fill: #b45309 }}
.author {{ font: 700 12.5px {_SANS}; fill: #1f2328; letter-spacing: .04em }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #30363d }}
  .bracket {{ fill: #c9d1d9 }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #9ca3af }}
}}
"""

_DAILY_STYLE = f"""
.surface {{ fill: #fffefe; stroke: #d1d9e0; stroke-width: 1 }}
.accent {{ fill: #2563eb }}
.q {{ font: 700 15.5px {_SANS}; fill: #1d4ed8 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 14px {_MONO}; fill: #b45309 }}
.author {{ font: italic 500 13.5px {_SANS}; fill: #4b5563 }}
.author.upright {{ font-style: normal }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #30363d }}
  .accent {{ fill: #3fb950 }}
  .q {{ fill: #f0f6fc }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #9ca3af }}
}}
"""

_JOKE_STYLE = f"""
.surface {{ fill: #ffffff; stroke: #d1d9e0; stroke-width: 2 }}
.divider {{ stroke: #e5e7eb; stroke-width: 1 }}
.pill {{ fill: #2563eb }}
.mark {{ font: 800 15.5px {_SANS}; fill: #2563eb }}
.mark-a {{ font: 800 15.5px {_SANS}; fill: #15803d }}
.q {{ font: 600 15.5px {_SANS}; fill: #1f2328 }}
.q.ans {{ font-weight: 500; fill: #374151 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 14px {_MONO}; fill: #b45309 }}
.author {{ font: 600 13px {_SANS}; fill: #57606a }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #0d1117; stroke: #30363d }}
  .divider {{ stroke: #21262d }}
  .pill {{ fill: #58a6ff }}
  .mark {{ fill: #58a6ff }}
  .mark-a {{ fill: #4ade80 }}
  .q {{ fill: #58a6ff }}
  .q.ans {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #9ca3af }}
}}
"""

_XKCD_STYLE = f"""
.surface {{ fill: #ffffff; stroke: #d1d9e0; stroke-width: 1 }}
.panel {{ fill: #ffffff; stroke: #18181b; stroke-width: 2 }}
.paper {{ fill: #ffffff; stroke: #18181b; stroke-width: 2 }}
.ink {{ stroke: #18181b; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; fill: none }}
.ink-thin {{ stroke: #18181b; stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; fill: none }}
.ink-fill {{ fill: #18181b }}
.accent {{ fill: #ef4444; stroke: #18181b; stroke-width: 1.6 }}
.spark {{ stroke: #eab308; stroke-width: 2; stroke-linecap: round; fill: none }}
.q {{ font: 600 14.5px {_COMIC}; fill: #18181b }}
.q.upright {{ font-family: {_SANS}; font-style: normal }}
.code {{ font: normal 600 13.5px {_MONO}; fill: #b45309 }}
.author {{ font: 600 12.5px {_SANS}; fill: #52525b }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #0d1117; stroke: #30363d }}
  .panel {{ fill: #131922; stroke: #e6edf3 }}
  .paper {{ fill: #131922; stroke: #30363d }}
  .ink, .ink-thin {{ stroke: #e6edf3 }}
  .ink-fill {{ fill: #e6edf3 }}
  .accent {{ fill: #f87171; stroke: #e6edf3 }}
  .spark {{ stroke: #facc15 }}
  .q {{ fill: #f0f6fc }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #9ca3af }}
}}
"""

_OPEN_QUOTE_PATH = "M0 10C0 4.5 3.4 1 8.5 0l1.1 2.4C6.5 3.5 5 5.4 4.8 8H9v9H0V10Zm12 0C12 4.5 15.4 1 20.5 0l1.1 2.4C18.5 3.5 17 5.4 16.8 8H21v9h-9V10Z"
_CLOSE_QUOTE_PATH = "M0 0h9v7c0 5.5-3.4 9-8.5 10L0 14.6C2.8 13.5 4.2 11.6 4.4 9H0V0Zm12 0h9v7c0 5.5-3.4 9-8.5 10L12 14.6c2.8-1.1 4.2-3 4.4-5.6H12V0Z"

# Four hand-drawn-vibe stick-figure mini-comic scenes inside a 480x136 comic panel (origin 20,18).
_XKCD_SCENES = (
    # 0: Stick figure panicking next to a smoking PC tower + sparks
    """<g transform="translate(20 18)">
      <line class="ink-thin" x1="16" y1="118" x2="464" y2="118"/>
      <circle class="ink" cx="152" cy="54" r="11"/>
      <path class="ink" d="M152 65 L150 94 M151 74 L132 58 M151 74 L176 62 M150 94 L138 118 M150 94 L164 118"/>
      <path class="ink-thin" d="M168 38 L174 30 M176 42 L184 38"/>
      <rect class="ink" x="280" y="54" width="54" height="64" rx="2"/>
      <line class="ink-thin" x1="288" y1="68" x2="326" y2="68"/>
      <line class="ink-thin" x1="288" y1="76" x2="326" y2="76"/>
      <circle class="accent" cx="322" cy="104" r="4"/>
      <path class="ink-thin" d="M292 50 C286 38 302 36 296 24 C292 16 308 14 304 6"/>
      <path class="ink-thin" d="M312 48 C318 36 306 32 316 20 C324 12 316 8 324 4"/>
      <path class="spark" d="M342 46 L352 38 L348 50 L360 44"/>
      <path class="spark" d="M266 44 L256 36 L262 48 L250 44"/>
    </g>""",
    # 1: Two stick figures debating beside a mysterious Poké-orb on a pedestal
    """<g transform="translate(20 18)">
      <line class="ink-thin" x1="16" y1="118" x2="464" y2="118"/>
      <circle class="ink" cx="122" cy="54" r="11"/>
      <path class="ink" d="M122 65 L122 94 M122 75 L104 86 M122 75 L150 68 M122 94 L110 118 M122 94 L134 118"/>
      <rect class="ink" x="218" y="84" width="44" height="34"/>
      <circle class="ink" cx="240" cy="64" r="19"/>
      <path class="accent" d="M221 64 A19 19 0 0 1 259 64 Z"/>
      <line class="ink" x1="221" y1="64" x2="259" y2="64"/>
      <circle class="panel" cx="240" cy="64" r="5"/>
      <circle class="ink-fill" cx="240" cy="64" r="2"/>
      <path class="spark" d="M240 38 L240 28 M216 44 L208 38 M264 44 L272 38"/>
      <circle class="ink" cx="356" cy="54" r="11"/>
      <path class="ink" d="M356 65 L356 94 M356 75 L330 66 M356 75 L372 86 M356 94 L344 118 M356 94 L368 118"/>
    </g>""",
    # 2: Stick figure at desk with glowing monitor & cat perched on top
    """<g transform="translate(20 18)">
      <line class="ink-thin" x1="16" y1="118" x2="464" y2="118"/>
      <path class="ink" d="M170 84 L322 84 M180 84 L180 118 M312 84 L312 118"/>
      <rect class="ink" x="242" y="42" width="52" height="34" rx="2"/>
      <path class="ink" d="M268 76 L268 84 M256 84 L280 84"/>
      <path class="ink-thin" d="M250 54 L276 54 M250 62 L284 62"/>
      <path class="ink" d="M254 42 C254 32 260 28 264 34 L274 34 C278 28 284 32 284 42 Z"/>
      <path class="ink-thin" d="M284 38 C294 34 294 24 288 24"/>
      <circle class="ink" cx="152" cy="56" r="11"/>
      <path class="ink" d="M152 67 L158 92 L182 94 L182 118 M156 76 L194 78 L216 82"/>
      <path class="ink-thin" d="M138 92 L162 92 L150 118"/>
      <path class="spark" d="M298 46 L308 40 M302 56 L312 56"/>
    </g>""",
    # 3: Stick figure with oversized wrench facing a wobbling server stack
    """<g transform="translate(20 18)">
      <line class="ink-thin" x1="16" y1="118" x2="464" y2="118"/>
      <circle class="ink" cx="144" cy="56" r="11"/>
      <path class="ink" d="M144 67 L144 95 M144 77 L126 88 M144 77 L174 70 M144 95 L132 118 M144 95 L156 118"/>
      <path class="ink" d="M170 72 L206 54 M202 48 C210 46 214 54 208 60"/>
      <g transform="rotate(-4 310 118)">
        <rect class="ink" x="276" y="88" width="68" height="28" rx="2"/>
        <rect class="ink" x="280" y="58" width="64" height="28" rx="2"/>
        <rect class="ink" x="274" y="28" width="68" height="28" rx="2"/>
        <circle class="accent" cx="288" cy="42" r="3"/>
        <circle class="accent" cx="294" cy="72" r="3"/>
        <circle class="ink-fill" cx="288" cy="102" r="2.5"/>
        <line class="ink-thin" x1="302" y1="42" x2="332" y2="42"/>
        <line class="ink-thin" x1="306" y1="72" x2="334" y2="72"/>
        <line class="ink-thin" x1="302" y1="102" x2="334" y2="102"/>
      </g>
      <path class="ink-thin" d="M256 34 C252 44 252 54 256 64 M358 32 C362 42 362 52 358 62"/>
    </g>""",
)


def _prep(aq, quote, author, *, max_chars, max_px, strip_outer=True):
    raw_q = aq._strip_quotes(quote) if strip_outer else " ".join(aq._XML_ILLEGAL.sub("", str(quote or "")).split()).strip()
    clean_quote = aq._safe_slice(raw_q or aq.FALLBACK_QUOTES[0][0], 260)
    clean_author = aq._safe_slice(aq._strip_quotes(author) or aq.FALLBACK_QUOTES[0][1], 100)
    segments = aq.tokenize_quote(clean_quote)
    plain_title = "".join(val for _, val in segments)
    prose_only = "".join(val for is_code, val in segments if not is_code)
    is_rtl = aq._is_rtl_text(prose_only)
    quote_upright = aq._needs_upright_font(prose_only)
    author_upright = aq._needs_upright_font(clean_author)
    joins = []
    lines = aq._wrap_segments(segments, max_chars=max_chars, joins=joins, max_px=max_px)
    tall = aq._has_tall_script(plain_title)
    return {
        "clean_quote": clean_quote,
        "clean_author": clean_author,
        "plain_title": plain_title,
        "is_rtl": is_rtl,
        "quote_upright": quote_upright,
        "author_upright": author_upright,
        "joins": joins,
        "lines": lines,
        "tall": tall,
    }


def _render_line_spans(aq, line_tokens, is_rtl, prefix_html="", suffix_html=""):
    spans = [prefix_html] if prefix_html else []
    for is_code, part in line_tokens:
        if is_code:
            spans.append(f'<tspan class="code">{f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)}</tspan>')
        elif is_rtl and aq._is_kaomoji_token(part):
            spans.append(f"\u2066{escape(part)}\u2069")
        else:
            spans.append(escape(part))
    if suffix_html:
        spans.append(suffix_html)
    return "".join(spans)


def _render_lines(aq, info, *, text_x, start_y, line_height, fit_px, font_px, cls_extra="",
                  open_mark="", close_mark="", first_data_attr=""):
    out = []
    is_rtl = info["is_rtl"]
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    cls_parts = ["q"] + ([cls_extra] if cls_extra else []) + (["upright"] if info["quote_upright"] else [])
    cls = " ".join(cls_parts)
    scale = font_px / 16.0
    for idx, line_tokens in enumerate(info["lines"]):
        y = start_y + idx * line_height
        pre = open_mark if idx == 0 else ""
        suf = close_mark if idx == len(info["lines"]) - 1 else ""
        mark_px = (18.0 if pre else 0.0) + (12.0 if suf else 0.0)
        body = _render_line_spans(aq, line_tokens, is_rtl, prefix_html=pre, suffix_html=suf)
        fit = (f' textLength="{fit_px}" lengthAdjust="spacingAndGlyphs"'
               if aq._est_tokens_px(line_tokens) * scale + mark_px > fit_px else "")
        join = ' data-join="1"' if idx in info["joins"] else ""
        part = f' {first_data_attr}' if (idx == 0 and first_data_attr) else ""
        out.append(f'<text x="{text_x}" y="{y}" class="{cls}"{dir_attrs}{fit}{join}{part}>{body}</text>')
    return out


def _render_author(aq, clean_author, *, prefix, x, y, align, max_cols, max_px, font_px, upright):
    author_line = aq._truncate_width(f"{prefix}{clean_author}", max_cols, max_px=max_px, font_px=font_px)
    author_rtl = aq._is_rtl_text(clean_author)
    anchor = ("end" if author_rtl else "start") if align == "left" else ("start" if author_rtl else "end")
    cls = "author upright" if upright else "author"
    author_dir = ' direction="rtl" unicode-bidi="plaintext"' if author_rtl else ' unicode-bidi="plaintext"'
    fit = (f' textLength="{int(max_px)}" lengthAdjust="spacingAndGlyphs"'
           if aq._est_line_px(author_line, font_px) > max_px else "")
    return (f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}"'
            f'{author_dir}{fit}>{escape(author_line)}</text>')


def _write_svg(elements, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(("\n".join(elements) + "\n").encode("utf8"))
    return output_path


def _render_humor(aq, quote, author, output_path):
    width = 600
    info = _prep(aq, quote, author, max_chars=60, max_px=524.0)
    line_height = 28 if info["tall"] else 26 if (info["is_rtl"] or info["quote_upright"]) else 24
    start_y = 44
    author_y = start_y + (len(info["lines"]) - 1) * line_height + 34
    height = author_y + 22
    text_x = width - 26 if info["is_rtl"] else 26
    open_m, close_m = ("”", "“") if info["is_rtl"] else ("“", "”")
    author_x, author_align = (26, "left") if info["is_rtl"] else (width - 26, "right")
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(info["plain_title"])} — {escape(info["clean_author"])}</title>',
        '<defs><linearGradient id="hm-bar" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#ea580c"/><stop offset="100%" stop-color="#f59e0b"/>'
        '</linearGradient></defs>',
        f'<style>{_HUMOR_STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
        f'<rect class="stripe" x="8" y="1" width="{width - 16}" height="3" rx="1.5"/>',
        *_render_lines(
            aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=546, font_px=16.0,
            open_mark=f'<tspan class="mark">{open_m}</tspan>',
            close_mark=f'<tspan class="mark">{close_m}</tspan>',
        ),
        _render_author(
            aq, info["clean_author"], prefix="- ", x=author_x, y=author_y,
            align=author_align, max_cols=54, max_px=540.0, font_px=14.5,
            upright=info["author_upright"],
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_editorial(aq, quote, author, output_path):
    width = 600
    info = _prep(aq, quote, author, max_chars=56, max_px=496.0)
    line_height = 28 if info["tall"] else 26 if (info["is_rtl"] or info["quote_upright"]) else 24
    start_y = 56
    author_y = start_y + (len(info["lines"]) - 1) * line_height + 28
    dots_y = author_y + 24
    height = dots_y + 18
    bar_x = width - 22 if info["is_rtl"] else 18
    mark_x = width - 64 if info["is_rtl"] else 38
    text_x = width - 40 if info["is_rtl"] else 42
    dots_start = width - 104 if info["is_rtl"] else 42
    track_x = 42 if info["is_rtl"] else width - 154
    dots = "".join(
        f'<circle cx="{dots_start + i * 12}" cy="{dots_y}" r="3" class="{"dot-on" if i == 0 else "dot-off"}"/>'
        for i in range(5)
    )
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(info["plain_title"])} — {escape(info["clean_author"])}</title>',
        '<defs><linearGradient id="ed-bar" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#5b6ee1"/><stop offset="100%" stop-color="#a2aeeb"/>'
        '</linearGradient></defs>',
        f'<style>{_EDITORIAL_STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12"/>',
        f'<rect x="{bar_x}" y="18" width="4" height="{height - 36}" rx="2" fill="url(#ed-bar)"/>',
        f'<g class="mark-art" transform="translate({mark_x} 16) scale(1.05)"><path d="{_OPEN_QUOTE_PATH}"/></g>',
        *_render_lines(aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=520, font_px=16.5),
        _render_author(
            aq, info["clean_author"], prefix="— ", x=text_x, y=author_y,
            align=("right" if info["is_rtl"] else "left"), max_cols=54, max_px=516.0, font_px=13.5,
            upright=info["author_upright"],
        ),
        dots,
        f'<rect class="track" x="{track_x}" y="{dots_y - 1.5}" width="112" height="3" rx="1.5"/>',
        f'<rect class="prog" x="{track_x}" y="{dots_y - 1.5}" width="112" height="3" rx="1.5"/>',
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_bracket(aq, quote, author, output_path):
    width = 640
    info = _prep(aq, quote, author, max_chars=56, max_px=496.0)
    line_height = 28 if info["tall"] else 26 if (info["is_rtl"] or info["quote_upright"]) else 24
    start_y = 52
    author_y = start_y + (len(info["lines"]) - 1) * line_height + 34
    height = max(136, author_y + 28)
    bh = height - 28
    left_bracket = f"M16 14h26v10H26v{bh - 20}h16v10H16V14Z"
    right_bracket = f"M{width - 42} 14h26v{bh}h-26v-10h16V24h-16V14Z"
    text_x = width - 56 if info["is_rtl"] else 56
    author_x, author_align = (56, "left") if info["is_rtl"] else (width - 56, "right")
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(info["plain_title"])} — {escape(info["clean_author"])}</title>',
        f'<style>{_BRACKET_STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
        f'<path class="bracket" d="{left_bracket}"/>',
        f'<path class="bracket" d="{right_bracket}"/>',
        *_render_lines(aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=520, font_px=15.5),
        _render_author(
            aq, info["clean_author"], prefix="— ", x=author_x, y=author_y,
            align=author_align, max_cols=54, max_px=516.0, font_px=12.5,
            upright=info["author_upright"],
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_daily(aq, quote, author, output_path):
    width = 540
    info = _prep(aq, quote, author, max_chars=48, max_px=432.0)
    line_height = 28 if info["tall"] else 26 if (info["is_rtl"] or info["quote_upright"]) else 24
    start_y = 58
    last_line_y = start_y + (len(info["lines"]) - 1) * line_height
    rule_y = last_line_y + 24
    author_y = rule_y + 22
    height = author_y + 22
    text_x = width - 38 if info["is_rtl"] else 38
    open_x = width - 48 if info["is_rtl"] else 22
    close_x = 22 if info["is_rtl"] else width - 44
    rule_x = width - 64 if info["is_rtl"] else 38
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(info["plain_title"])} — {escape(info["clean_author"])}</title>',
        f'<style>{_DAILY_STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
        f'<g class="accent" transform="translate({open_x} 20) scale(0.85)"><path d="{_OPEN_QUOTE_PATH}"/></g>',
        *_render_lines(aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=458, font_px=15.5),
        f'<g class="accent" transform="translate({close_x} {last_line_y + 4}) scale(0.85)"><path d="{_CLOSE_QUOTE_PATH}"/></g>',
        f'<rect class="accent" x="{rule_x}" y="{rule_y}" width="26" height="2.5" rx="1.25"/>',
        _render_author(
            aq, info["clean_author"], prefix="— ", x=text_x, y=author_y,
            align=("right" if info["is_rtl"] else "left"), max_cols=48, max_px=454.0, font_px=13.5,
            upright=info["author_upright"],
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_joke(aq, quote, author, output_path):
    width = 540
    clean_quote = aq._safe_slice(aq._strip_quotes(quote) or aq.FALLBACK_QUOTES[0][0], 260)
    clean_author = aq._safe_slice(aq._strip_quotes(author) or aq.FALLBACK_QUOTES[0][1], 100)
    qa_parts = aq.split_qa_quote(clean_quote)
    if qa_parts is not None:
        q_info = _prep(aq, qa_parts[0], clean_author, max_chars=48, max_px=438.0, strip_outer=False)
        a_info = _prep(aq, qa_parts[1], clean_author, max_chars=48, max_px=438.0, strip_outer=False)
        is_rtl = q_info["is_rtl"]
        lh = 28 if (q_info["tall"] or a_info["tall"]) else 26 if (q_info["is_rtl"] or a_info["is_rtl"] or q_info["quote_upright"] or a_info["quote_upright"]) else 24
        q_start = 42
        a_start = q_start + (len(q_info["lines"]) - 1) * lh + lh + 8
        div_y = a_start + (len(a_info["lines"]) - 1) * lh + 18
        author_y = div_y + 22
        height = author_y + 18
        q_x = width - 26 if q_info["is_rtl"] else 26
        a_x = width - 26 if a_info["is_rtl"] else 26
        text_x = q_x
        pill_x = width - 54 if is_rtl else 26
        plain_title = f'{q_info["plain_title"]} || {a_info["plain_title"]}'
        q_lines = _render_lines(
            aq, q_info, text_x=q_x, start_y=q_start, line_height=lh, fit_px=484, font_px=15.5,
            open_mark='<tspan class="mark">? </tspan>',
        )
        a_lines = _render_lines(
            aq, a_info, text_x=a_x, start_y=a_start, line_height=lh, fit_px=484, font_px=15.5,
            cls_extra="ans", open_mark='<tspan class="mark mark-a">↳ </tspan>', first_data_attr='data-part="a"',
        )
        lines_svg = [*q_lines, *a_lines]
        author_upright = q_info["author_upright"]
    else:
        info = _prep(aq, clean_quote, clean_author, max_chars=52, max_px=462.0)
        is_rtl = info["is_rtl"]
        lh = 28 if info["tall"] else 26 if (is_rtl or info["quote_upright"]) else 24
        start_y = 44
        div_y = start_y + (len(info["lines"]) - 1) * lh + 18
        author_y = div_y + 22
        height = author_y + 18
        text_x = width - 26 if is_rtl else 26
        pill_x = width - 54 if is_rtl else 26
        plain_title = info["plain_title"]
        lines_svg = _render_lines(aq, info, text_x=text_x, start_y=start_y, line_height=lh, fit_px=484, font_px=15.5)
        author_upright = info["author_upright"]

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(plain_title)} — {escape(clean_author)}</title>',
        f'<style>{_JOKE_STYLE}</style>',
        f'<rect class="surface" x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10"/>',
        f'<rect class="pill" x="{pill_x}" y="16" width="28" height="3" rx="1.5"/>',
        *lines_svg,
        f'<line class="divider" x1="22" y1="{div_y}" x2="{width - 22}" y2="{div_y}"/>',
        _render_author(
            aq, clean_author, prefix="- ", x=text_x, y=author_y,
            align=("right" if is_rtl else "left"), max_cols=50, max_px=480.0, font_px=13.0,
            upright=author_upright,
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_xkcd(aq, quote, author, output_path, *, ai_svg=None):
    width = 520
    info = _prep(aq, quote, author, max_chars=52, max_px=452.0)
    lh = 26 if info["tall"] else 24 if (info["is_rtl"] or info["quote_upright"]) else 22
    panel_h = 136
    start_y = 18 + panel_h + 28
    author_y = start_y + (len(info["lines"]) - 1) * lh + 24
    height = author_y + 18
    text_x = width - 24 if info["is_rtl"] else 24
    author_x, author_align = (24, "left") if info["is_rtl"] else (width - 24, "right")
    safe_ai = sanitize_ai_svg(ai_svg) if ai_svg else None
    dark_ai_css = ""
    if safe_ai:
        themed_ai, dark_ai_css = _theme_ai_svg_for_dark_mode(safe_ai)
        panel_cls = "paper"
        defs = f'<defs><clipPath id="xkcd-clip"><rect x="21" y="19" width="{width - 42}" height="{panel_h - 2}" rx="1"/></clipPath></defs>'
        scene = f'<g clip-path="url(#xkcd-clip)"><g transform="translate(20 18)">{themed_ai}</g></g>'
    else:
        panel_cls = "panel"
        defs = ""
        scene = _XKCD_SCENES[sum(map(ord, info["clean_quote"])) % len(_XKCD_SCENES)]
    style_css = _XKCD_STYLE
    if dark_ai_css:
        style_css = f"{_XKCD_STYLE}@media (prefers-color-scheme: dark) {{ {dark_ai_css} }}\n"
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(info["plain_title"])} — {escape(info["clean_author"])}</title>',
        *([defs] if defs else []),
        f'<style>{style_css}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
        f'<rect class="{panel_cls}" x="20" y="18" width="{width - 40}" height="{panel_h}" rx="2"/>',
        scene,
        *_render_lines(aq, info, text_x=text_x, start_y=start_y, line_height=lh, fit_px=470, font_px=14.5),
        _render_author(
            aq, info["clean_author"], prefix="— ", x=author_x, y=author_y,
            align=author_align, max_cols=48, max_px=468.0, font_px=12.5,
            upright=info["author_upright"],
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


_RENDERERS = {
    "humor": _render_humor,
    "editorial": _render_editorial,
    "bracket": _render_bracket,
    "daily": _render_daily,
    "joke": _render_joke,
    "xkcd": _render_xkcd,
}


def render_styled_quote_svg(aq, quote, author, style, output_path, *, ai_svg=None):
    """Render `(quote, author)` into one of the self-hosted quote card UI styles."""
    if style == "classic":
        return aq.render_quote_svg(quote, author, output_path)
    renderer = _RENDERERS.get(style)
    if renderer is None:
        raise ValueError(f"Unknown quote card style: {style!r}")
    if style == "xkcd":
        return renderer(aq, quote, author, output_path, ai_svg=ai_svg)
    return renderer(aq, quote, author, output_path)
