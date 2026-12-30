"""Additional self-hosted SVG quote card UIs mimicking popular README quote, joke, and comic widgets."""

from html import escape
from pathlib import Path

try:
    from .svg_theme import (
        MAX_AI_SVG_BYTES,
        MAX_AI_SVG_DEPTH,
        MAX_AI_SVG_RAW,
        MAX_AI_SVG_SHAPES,
        MIN_AI_SVG_SHAPES,
        _SVG_SAFE_SHAPES,
        _contrast_on_dark,
        _contrast_ratio,
        _dark_mode_color,
        _rgb_luminance,
        _svg_color_luminance,
        _svg_color_to_rgb,
        _theme_ai_svg_for_dark_mode,
        sanitize_ai_svg,
    )
except ImportError:
    from svg_theme import (  # type: ignore[no-redef]
        MAX_AI_SVG_BYTES,
        MAX_AI_SVG_DEPTH,
        MAX_AI_SVG_RAW,
        MAX_AI_SVG_SHAPES,
        MIN_AI_SVG_SHAPES,
        _SVG_SAFE_SHAPES,
        _contrast_on_dark,
        _contrast_ratio,
        _dark_mode_color,
        _rgb_luminance,
        _svg_color_luminance,
        _svg_color_to_rgb,
        _theme_ai_svg_for_dark_mode,
        sanitize_ai_svg,
    )

EXTRA_QUOTE_CARDS = (
    ("joke", Path("images/ai-quote-joke.svg")),
    ("humor", Path("images/ai-quote-humor.svg")),
    ("bracket", Path("images/ai-quote-bracket.svg")),
    ("editorial", Path("images/ai-quote-editorial.svg")),
    ("daily", Path("images/ai-quote-daily.svg")),
    ("xkcd", Path("images/ai-quote-xkcd.svg")),
)

EDITORIAL_SLIDE_COUNT = 5

STYLE_PROFILES = {
    "classic": "surreal_life",
    "humor": "anime_game_pc",
    "editorial": "world_chaos",
    "bracket": "fake_wisdom",
    "daily": "pokemon_chaos",
    "joke": "qa_antijoke",
    "xkcd": "xkcd_slop",
}

PROFILE_TO_STYLE = {prof: style for style, prof in STYLE_PROFILES.items()}
PROFILE_WEIGHTS = {"world_chaos": 2}  # 5-slide animated editorial carousel gets 2x archive share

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
.code {{ font: normal 700 14.5px {_MONO}; fill: #be123c }}
.mark.code-d {{ font: normal 700 14.5px {_MONO}; fill: #ea580c; opacity: 0.8 }}
.author {{ font: italic 600 14.5px {_SANS}; fill: #c2410c }}
.author.upright {{ font-style: normal }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #3b2d24 }}
  .mark {{ fill: #fb923c }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #fb7185 }}
  .mark.code-d {{ fill: #fb923c }}
  .author {{ fill: #fdba74 }}
}}
"""

_EDITORIAL_STYLE = f"""
.surface {{ fill: #f6f8fa; stroke: #d1d9e0; stroke-width: 1 }}
.mark-art {{ fill: #5b6ee1; opacity: 0.28 }}
.q {{ font: italic 16.5px {_SERIF}; fill: #1f2328 }}
.q.upright {{ font-style: normal; font-family: {_SANS} }}
.code {{ font: normal 600 14px {_MONO}; fill: #6d28d9; text-decoration: underline; text-underline-offset: 2px; letter-spacing: .01em }}
.mark.code-d {{ font: normal 600 13.5px {_MONO}; fill: #5b6ee1; opacity: 0.72 }}
.author {{ font: 600 13.5px {_SANS}; fill: #4f46e5 }}
.dot-on {{ fill: #5b6ee1 }}
.dot-off, .track {{ fill: #cbd5e1 }}
.prog {{ fill: #5b6ee1; transform-box: fill-box; transform-origin: left center; animation: ed-prog 8s linear infinite }}
@keyframes ed-prog {{ 0% {{ transform: scaleX(0.08) }} 100% {{ transform: scaleX(1) }} }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #161b22; stroke: #30363d }}
  .mark-art {{ fill: #818cf8; opacity: 0.34 }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #c4b5fd }}
  .mark.code-d {{ fill: #818cf8 }}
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
.code {{ font: normal 700 14px {_MONO}; fill: #0f766e }}
.mark.code-d {{ font: normal 700 14px {_MONO}; fill: #0d9488; opacity: 0.78 }}
.author {{ font: 700 12.5px {_SANS}; fill: #1f2328; letter-spacing: .04em }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #30363d }}
  .bracket {{ fill: #c9d1d9 }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #2dd4bf }}
  .mark.code-d {{ fill: #5eead4 }}
  .author {{ fill: #9ca3af }}
}}
"""

_DAILY_STYLE = f"""
.surface {{ fill: #fffefe; stroke: #d1d9e0; stroke-width: 1 }}
.accent {{ fill: #2563eb }}
.q {{ font: 700 15.5px {_SANS}; fill: #1d4ed8 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 700 14px {_MONO}; fill: #15803d; text-decoration: underline dashed; text-underline-offset: 2px }}
.mark.code-d {{ font: normal 800 13.5px {_MONO}; fill: #16a34a; opacity: 0.85 }}
.author {{ font: italic 500 13.5px {_SANS}; fill: #4b5563 }}
.author.upright {{ font-style: normal }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #151515; stroke: #30363d }}
  .accent {{ fill: #3fb950 }}
  .q {{ fill: #f0f6fc }}
  .code {{ fill: #4ade80 }}
  .mark.code-d {{ fill: #86efac }}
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
.code {{ font: normal 700 14px {_MONO}; fill: #a21caf; text-decoration: underline dotted; text-underline-offset: 2px }}
.mark.code-d {{ font: normal 700 14px {_MONO}; fill: #c026d3; opacity: 0.78 }}
.author {{ font: 600 13px {_SANS}; fill: #57606a }}
@media (prefers-color-scheme: dark) {{
  .surface {{ fill: #0d1117; stroke: #30363d }}
  .divider {{ stroke: #21262d }}
  .pill {{ fill: #58a6ff }}
  .mark {{ fill: #58a6ff }}
  .mark-a {{ fill: #4ade80 }}
  .q {{ fill: #58a6ff }}
  .q.ans {{ fill: #e6edf3 }}
  .code {{ fill: #f0abfc }}
  .mark.code-d {{ fill: #e879f9 }}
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
.code {{ font: normal 700 13.5px {_MONO}; fill: #1d4ed8; text-decoration: underline dashed; text-underline-offset: 2px }}
.mark.code-d {{ font: normal 700 13.5px {_MONO}; fill: #2563eb; opacity: 0.78 }}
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
  .code {{ fill: #60a5fa }}
  .mark.code-d {{ fill: #93c5fd }}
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


def _render_line_spans(aq, line_tokens, is_rtl, prefix_html="", suffix_html="", *,
                       code_open="", code_close="", skip_first_open=False, skip_last_close=False):
    spans = [prefix_html] if prefix_html else []
    last_idx = len(line_tokens) - 1
    for t_idx, (is_code, part) in enumerate(line_tokens):
        if is_code:
            op = "" if (skip_first_open and t_idx == 0) else code_open
            cl = "" if (skip_last_close and t_idx == last_idx) else code_close
            op_html = f'<tspan class="mark code-d">{escape(op)}</tspan>' if op else ""
            cl_html = f'<tspan class="mark code-d">{escape(cl)}</tspan>' if cl else ""
            if is_rtl:
                spans.append(f'\u2066{op_html}<tspan class="code">{escape(part)}</tspan>{cl_html}\u2069')
            else:
                spans.append(f'{op_html}<tspan class="code">{escape(part)}</tspan>{cl_html}')
        elif is_rtl and aq._is_kaomoji_token(part):
            spans.append(f"\u2066{escape(part)}\u2069")
        else:
            spans.append(escape(part))
    if suffix_html:
        spans.append(suffix_html)
    return "".join(spans)


def _render_lines(aq, info, *, text_x, start_y, line_height, fit_px, font_px, cls_extra="",
                  open_mark="", close_mark="", first_data_attr="", code_open="", code_close=""):
    out = []
    is_rtl = info["is_rtl"]
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    cls_parts = ["q"] + ([cls_extra] if cls_extra else []) + (["upright"] if info["quote_upright"] else [])
    cls = " ".join(cls_parts)
    scale = font_px / 16.0
    delim_px = (len(code_open) + len(code_close)) * 8.0 * scale
    joins = set(info["joins"])
    for idx, line_tokens in enumerate(info["lines"]):
        y = start_y + idx * line_height
        pre = open_mark if idx == 0 else ""
        suf = close_mark if idx == len(info["lines"]) - 1 else ""
        code_count = sum(1 for is_code, _ in line_tokens if is_code)
        mark_px = (18.0 if pre else 0.0) + (12.0 if suf else 0.0) + code_count * delim_px
        body = _render_line_spans(
            aq, line_tokens, is_rtl, prefix_html=pre, suffix_html=suf,
            code_open=code_open, code_close=code_close,
            skip_first_open=(idx in joins), skip_last_close=((idx + 1) in joins),
        )
        fit = (f' textLength="{fit_px}" lengthAdjust="spacingAndGlyphs"'
               if aq._est_tokens_px(line_tokens) * scale + mark_px > fit_px else "")
        join = ' data-join="1"' if idx in joins else ""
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
            code_open="‹", code_close="›",
        ),
        _render_author(
            aq, info["clean_author"], prefix="- ", x=author_x, y=author_y,
            align=author_align, max_cols=54, max_px=540.0, font_px=14.5,
            upright=info["author_upright"],
        ),
        "</svg>",
    ]
    return _write_svg(elements, output_path)


def _render_editorial(aq, quote, author, output_path, *, slides=None):
    width = 600
    raw_slides = [(str(q), str(a)) for q, a in (slides or ()) if str(q).strip()][:EDITORIAL_SLIDE_COUNT]
    if not raw_slides:
        raw_slides = [(quote, author)]
    prepared = []
    for sq, sa in raw_slides:
        info = _prep(aq, sq, sa, max_chars=56, max_px=496.0)
        lh = 28 if info["tall"] else 26 if (info["is_rtl"] or info["quote_upright"]) else 24
        prepared.append((info, lh))

    n = len(prepared)
    start_y = 56
    max_body_h = max((len(info["lines"]) - 1) * lh for info, lh in prepared)
    author_y = start_y + max_body_h + 28
    dots_y = author_y + 24
    height = dots_y + 18
    chrome_rtl = prepared[0][0]["is_rtl"] if n == 1 else all(info["is_rtl"] for info, _ in prepared)
    bar_x = width - 22 if chrome_rtl else 18
    mark_x = width - 64 if chrome_rtl else 38
    dots_start = width - 104 if chrome_rtl else 42
    track_x = 42 if chrome_rtl else width - 154

    slide_groups = []
    for idx, (info, lh) in enumerate(prepared):
        text_x = width - 40 if info["is_rtl"] else 42
        inner = [
            *_render_lines(
                aq, info, text_x=text_x, start_y=start_y, line_height=lh, fit_px=520, font_px=16.5,
                code_open="«", code_close="»",
            ),
            _render_author(
                aq, info["clean_author"], prefix="— ", x=text_x, y=author_y,
                align=("right" if info["is_rtl"] else "left"), max_cols=54, max_px=516.0, font_px=13.5,
                upright=info["author_upright"],
            ),
        ]
        cls = f"slide s{idx}" if n > 1 else "slide-static"
        slide_groups.append(f'<g class="{cls}" data-slide="{idx}">' + "".join(inner) + "</g>")

    if n > 1:
        slot_s = 8
        total_s = slot_s * n
        slot_pct = 100.0 / n
        fade_pct = round(min(slot_pct * 0.12, (0.6 / total_s) * 100.0), 2)
        hold_end = round(slot_pct - 2.0 * fade_pct, 2)
        out_end = round(slot_pct - fade_pct, 2)
        in_start = round(100.0 - fade_pct, 2)
        delays = "\n".join(
            f".s{i}, .d{i} {{ animation-delay: {0 if i == 0 else -(total_s - i * slot_s)}s }}"
            for i in range(n)
        )
        hide_rest = ", ".join(f".s{i}, .d{i}" for i in range(1, n))
        carousel_css = (
            f".slide {{ animation: ed-slide {total_s}s ease-in-out infinite }}\n"
            f".dot-live {{ animation: ed-dot {total_s}s linear infinite }}\n"
            f"{delays}\n"
            f"@keyframes ed-slide {{\n"
            f"  0%, {hold_end}% {{ opacity: 1; transform: translateY(0) }}\n"
            f"  {out_end}% {{ opacity: 0; transform: translateY(-4px) }}\n"
            f"  {in_start}% {{ opacity: 0; transform: translateY(4px) }}\n"
            f"  100% {{ opacity: 1; transform: translateY(0) }}\n"
            f"}}\n"
            f"@keyframes ed-dot {{\n"
            f"  0%, {out_end}% {{ opacity: 1 }}\n"
            f"  {slot_pct:.2f}%, {in_start}% {{ opacity: 0 }}\n"
            f"  100% {{ opacity: 1 }}\n"
            f"}}\n"
            f"@media (prefers-reduced-motion: reduce) {{\n"
            f"  .prog, .slide, .dot-live {{ animation: none }}\n"
            f"  .s0, .d0 {{ opacity: 1; transform: none }}\n"
            f"  {hide_rest} {{ opacity: 0 }}\n"
            f"}}\n"
        )
        dots = (
            "".join(
                f'<circle cx="{dots_start + i * 12}" cy="{dots_y}" r="3" class="dot-off"/>'
                for i in range(EDITORIAL_SLIDE_COUNT)
            )
            + "".join(
                f'<circle cx="{dots_start + i * 12}" cy="{dots_y}" r="3" class="dot-on dot-live d{i}"/>'
                for i in range(n)
            )
        )
    else:
        carousel_css = "@media (prefers-reduced-motion: reduce) { .prog { animation: none } }\n"
        dots = "".join(
            f'<circle cx="{dots_start + i * 12}" cy="{dots_y}" r="3" class="{"dot-on" if i == 0 else "dot-off"}"/>'
            for i in range(EDITORIAL_SLIDE_COUNT)
        )

    lead = prepared[0][0]
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(lead["plain_title"])} — {escape(lead["clean_author"])}</title>',
        '<defs><linearGradient id="ed-bar" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#5b6ee1"/><stop offset="100%" stop-color="#a2aeeb"/>'
        '</linearGradient></defs>',
        f'<style>{_EDITORIAL_STYLE}{carousel_css}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12"/>',
        f'<rect x="{bar_x}" y="18" width="4" height="{height - 36}" rx="2" fill="url(#ed-bar)"/>',
        f'<g class="mark-art" transform="translate({mark_x} 16) scale(1.05)"><path d="{_OPEN_QUOTE_PATH}"/></g>',
        *slide_groups,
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
        *_render_lines(
            aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=520, font_px=15.5,
            code_open="[", code_close="]",
        ),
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
        *_render_lines(
            aq, info, text_x=text_x, start_y=start_y, line_height=line_height, fit_px=458, font_px=15.5,
            code_open="$ ", code_close="",
        ),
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
            open_mark='<tspan class="mark">? </tspan>', code_open="`", code_close="`",
        )
        a_lines = _render_lines(
            aq, a_info, text_x=a_x, start_y=a_start, line_height=lh, fit_px=484, font_px=15.5,
            cls_extra="ans", open_mark='<tspan class="mark mark-a">↳ </tspan>', first_data_attr='data-part="a"',
            code_open="`", code_close="`",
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
        lines_svg = _render_lines(
            aq, info, text_x=text_x, start_y=start_y, line_height=lh, fit_px=484, font_px=15.5,
            code_open="`", code_close="`",
        )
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
        *_render_lines(
            aq, info, text_x=text_x, start_y=start_y, line_height=lh, fit_px=470, font_px=14.5,
            code_open="<", code_close=">",
        ),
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


def render_styled_quote_svg(aq, quote, author, style, output_path, *, ai_svg=None, slides=None):
    """Render `(quote, author)` into one of the self-hosted quote card UI styles."""
    if style == "classic":
        return aq.render_quote_svg(quote, author, output_path)
    renderer = _RENDERERS.get(style)
    if renderer is None:
        raise ValueError(f"Unknown quote card style: {style!r}")
    if style == "xkcd":
        return renderer(aq, quote, author, output_path, ai_svg=ai_svg)
    if style == "editorial":
        return renderer(aq, quote, author, output_path, slides=slides)
    return renderer(aq, quote, author, output_path)
