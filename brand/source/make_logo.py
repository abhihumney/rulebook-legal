"""Rulebook final logo kit generator.

Builds every master SVG from one geometry definition (no live text, strokes
expanded to fills, exact 45 degree insert leg). Run from anywhere:
    python3 brand/source/make_logo.py
Wordmark outlines are cached in brand/source/wordmark_fraunces.json (Fraunces
variable at opsz 144, wght 600, SOFT 0, WONK 0; shaped with HarfBuzz).
"""
import json, os

SOURCE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SOURCE)
OUT = os.path.join(ROOT, "logo")
os.makedirs(OUT, exist_ok=True)

INK = "#111110"
PAPER = "#F5F0E6"
REDLINE = "#E8432B"

# ------------------------------------------------------------------ geometry
# Main symbol, viewBox 0 0 256 256.
# Cap height 192 (y 28..220). Stem 48 wide. Bowl radius 62. Counter radius 23.
# The leg is a separate 45 degree stroke (48 wide horizontally), slid out:
# 14 unit gap under the bowl, 6 units past the baseline. "Under revision."
R_STEM_COUNTER = (
    "M36 28 H134 A62 62 0 0 1 134 152 H84 V220 H36 Z "
    "M84 68 H134 A23 23 0 0 1 134 114 H84 Z"
)
R_LEG = "M110 166 H158 L218 226 H170 Z"
R_ART = dict(x0=36, y0=28, x1=218, y1=226)  # ink bounds

# Small-size symbol for tiles / favicons: wider gap, shorter leg, centred.
S_STEM_COUNTER = (
    "M62 44 H130 A50 50 0 0 1 130 144 H100 V196 H62 Z "
    "M100 76 H130 A19 19 0 0 1 130 114 H100 Z"
)
S_LEG = "M106 160 H144 L196 212 H158 Z"


def n(v):
    """Round to at most 2 decimals without trailing zeros."""
    s = ("%.2f" % v).rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def write(name, content):
    path = os.path.join(OUT, name)
    with open(path, "w") as f:
        f.write(content)
    print("wrote", os.path.relpath(path, ROOT))


WM = json.load(open(os.path.join(SOURCE, "wordmark_fraunces.json")))
# WM: d, width, cap, xheight, ink=[x0, y0(top, negative), x1, y1(bottom, positive)] at size 100
W_INK_X0, W_INK_Y0, W_INK_X1, W_INK_Y1 = WM["ink"]
W_INK_W = W_INK_X1 - W_INK_X0
W_INK_H = W_INK_Y1 - W_INK_Y0


def wordmark_place(cx_left, baseline, scale, fill=INK, center_on_center=True):
    tx = cx_left - W_INK_X0 * scale
    return (f'<g transform="translate({n(tx)} {n(baseline)}) scale({n(scale)})">'
            f'<path fill="{fill}" d="{WM["d"]}"/></g>')


def ink_height_at(scale):
    return W_INK_H * scale


def ink_center_from_baseline(scale):
    """Distance from baseline (y) to ink vertical centre (positive = below baseline)."""
    return ((W_INK_Y0 + W_INK_Y1) / 2.0) * scale


def build_symbol():
    s = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" '
         'role="img" aria-labelledby="t"><title id="t">Rulebook symbol</title>'
         '<desc>A geometric R whose leg is an inserted redline stroke.</desc>\n'
         f'<path fill="{INK}" fill-rule="evenodd" d="{R_STEM_COUNTER}"/>\n'
         f'<path fill="{REDLINE}" d="{R_LEG}"/>\n</svg>\n')
    write("rulebook-symbol.svg", s)

    s = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" '
         'role="img" aria-labelledby="t"><title id="t">Rulebook symbol (reversed)</title>\n'
         f'<path fill="{PAPER}" fill-rule="evenodd" d="{R_STEM_COUNTER}"/>\n'
         f'<path fill="{REDLINE}" d="{R_LEG}"/>\n</svg>\n')
    write("rulebook-symbol-reversed.svg", s)


def build_tile():
    s = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" '
         'role="img" aria-labelledby="t"><title id="t">Rulebook app icon</title>\n'
         f'<rect x="0" y="0" width="256" height="256" rx="58" fill="{INK}"/>\n'
         f'<g transform="translate(18 18)">\n'
         f'  <path fill="{PAPER}" fill-rule="evenodd" d="{S_STEM_COUNTER}"/>\n'
         f'  <path fill="{REDLINE}" d="{S_LEG}"/>\n</g>\n</svg>\n')
    write("rulebook-app-icon.svg", s)

    s = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" '
         'role="img" aria-labelledby="t"><title id="t">Rulebook app icon (redline tile)</title>\n'
         f'<rect x="0" y="0" width="256" height="256" rx="58" fill="{REDLINE}"/>\n'
         f'<g transform="translate(18 18)">\n'
         f'  <path fill="{PAPER}" fill-rule="evenodd" d="{S_STEM_COUNTER}"/>\n'
         f'  <path fill="{PAPER}" d="{S_LEG}"/>\n</g>\n</svg>\n')
    write("rulebook-app-icon-redline.svg", s)

    # simplified small mark on transparent canvas (favicon / web icon source)
    s = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" '
         'role="img" aria-labelledby="t"><title id="t">Rulebook symbol (small size)</title>\n'
         f'<g transform="translate(18 18)">\n'
         f'  <path fill="{INK}" fill-rule="evenodd" d="{S_STEM_COUNTER}"/>\n'
         f'  <path fill="{REDLINE}" d="{S_LEG}"/></g>\n</svg>\n')
    write("rulebook-symbol-small.svg", s)


def build_wordmark():
    scale = 1.6
    pad = 48
    W = int(round(W_INK_W * scale + 2 * pad + 8))
    H = int(round(W_INK_H * scale + 2 * pad))
    tx_ink = (W - W_INK_W * scale) / 2
    baseline = pad - W_INK_Y0 * scale
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
         f'role="img" aria-labelledby="t"><title id="t">Rulebook wordmark</title>\n')
    s += wordmark_place(tx_ink, baseline, scale, INK) + "\n</svg>\n"
    write("rulebook-wordmark.svg", s)
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
         f'role="img" aria-labelledby="t"><title id="t">Rulebook wordmark (reversed)</title>\n')
    s += wordmark_place(tx_ink, baseline, scale, PAPER) + "\n</svg>\n"
    write("rulebook-wordmark-reversed.svg", s)


def build_horizontal():
    H = 256
    sym_h = 128.0
    sc = sym_h / (R_ART["y1"] - R_ART["y0"])
    art_w = (R_ART["x1"] - R_ART["x0"]) * sc
    left = 60.0
    gap = 42.0
    wm_scale = 62.0 / WM["cap"]  # cap height 62
    ww = W_INK_W * wm_scale
    W = int(round(left + art_w + gap + ww + 60))
    # centre the whole ink block horizontally in the rounded canvas
    slack = W - (left + art_w + gap + ww + 60)
    left += slack / 2.0
    sx = left - R_ART["x0"] * sc
    sy = (H - sym_h) / 2.0 - R_ART["y0"] * sc
    tx_ink = left + art_w + gap
    baseline = H / 2.0 - ink_center_from_baseline(wm_scale)
    for suffix, sym_fill, wm_fill, title in [
        ("", INK, INK, "Rulebook logo"),
        ("-reversed", PAPER, PAPER, "Rulebook logo (reversed)"),
    ]:
        s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
             f'role="img" aria-labelledby="t"><title id="t">{title}</title>\n')
        s += (f'<g transform="translate({n(sx)} {n(sy)}) scale({n(sc)})">\n'
              f'  <path fill="{sym_fill}" fill-rule="evenodd" d="{R_STEM_COUNTER}"/>\n'
              f'  <path fill="{REDLINE}" d="{R_LEG}"/>\n</g>\n')
        s += wordmark_place(tx_ink, baseline, wm_scale, wm_fill) + "\n</svg>\n"
        write(f"rulebook-horizontal{suffix}.svg", s)


def build_stacked():
    W = 480
    sym_h = 184.0
    sc = sym_h / (R_ART["y1"] - R_ART["y0"])
    art_w = (R_ART["x1"] - R_ART["x0"]) * sc
    top = 46.0
    sx = (W - art_w) / 2.0 - R_ART["x0"] * sc
    sy = top - R_ART["y0"] * sc
    wm_scale = 0.9  # cap 63
    ww = W_INK_W * wm_scale
    tx_ink = (W - ww) / 2.0
    gap = 54.0
    ink_top = top + sym_h + gap
    baseline = ink_top - W_INK_Y0 * wm_scale
    H = int(round(ink_top + W_INK_H * wm_scale + 46))
    for suffix, sym_fill, wm_fill, title in [
        ("", INK, INK, "Rulebook logo (stacked)"),
        ("-reversed", PAPER, PAPER, "Rulebook logo (stacked, reversed)"),
    ]:
        s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
             f'role="img" aria-labelledby="t"><title id="t">{title}</title>\n')
        s += (f'<g transform="translate({n(sx)} {n(sy)}) scale({n(sc)})">\n'
              f'  <path fill="{sym_fill}" fill-rule="evenodd" d="{R_STEM_COUNTER}"/>\n'
              f'  <path fill="{REDLINE}" d="{R_LEG}"/>\n</g>\n')
        s += wordmark_place(tx_ink, baseline, wm_scale, wm_fill) + "\n</svg>\n"
        write(f"rulebook-stacked{suffix}.svg", s)


if __name__ == "__main__":
    build_symbol()
    build_tile()
    build_wordmark()
    build_horizontal()
    build_stacked()
