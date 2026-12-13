"""Generate the P³ brand kit: monogram, lockups, favicon and app icon SVGs (text outlined)."""
import os
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'brand')
os.makedirs(os.path.join(OUT, 'logo'), exist_ok=True)
os.makedirs(os.path.join(OUT, 'icons'), exist_ok=True)

V, VL, VD, BG, SURF, TXT, INK = '#805DDF', '#B39FFF', '#5A3DB0', '#0C0C10', '#15151A', '#F0F0F3', '#0C0C10'

# ---- monogram geometry (units): P on a 5x7 module grid, superscript 3 on a 3x5 grid
P = ["XXXX.", "X...X", "X...X", "XXXX.", "X....", "X....", "X...."]
T3 = ["XXX", "..X", ".XX", "..X", "XXX"]
M, PITCH, RX = 10, 12, 2.8          # P modules
SM, SP, SRX = 4.6, 5.6, 1.3         # superscript modules
GAP_SUP = 3
MW = 5 * PITCH - 2 + GAP_SUP + 3 * SP - 1   # 76.8
MH = 7 * PITCH - 2                           # 82

def mark(ox, oy, s, cp, c3):
    out = []
    for j, r in enumerate(P):
        for i, c in enumerate(r):
            if c == 'X':
                out.append(f'<rect x="{ox+i*PITCH*s:.2f}" y="{oy+j*PITCH*s:.2f}" width="{M*s:.2f}" height="{M*s:.2f}" rx="{RX*s:.2f}" fill="{cp}"/>')
    sx = ox + (5 * PITCH - 2 + GAP_SUP) * s
    for j, r in enumerate(T3):
        for i, c in enumerate(r):
            if c == 'X':
                out.append(f'<rect x="{sx+i*SP*s:.2f}" y="{oy+j*SP*s:.2f}" width="{SM*s:.2f}" height="{SM*s:.2f}" rx="{SRX*s:.2f}" fill="{c3}"/>')
    return '\n  '.join(out)

def svg(w, h, body, bg=None, title='Piko Picture Pipeline'):
    b = f'<rect width="{w}" height="{h}" fill="{bg}"/>\n  ' if bg else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" role="img" aria-label="{title}">\n  <title>{title}</title>\n  {b}{body}\n</svg>\n'

def write(path, s):
    with open(os.path.join(OUT, path), 'w') as f:
        f.write(s)

VARIANTS = {  # name: (P colour, superscript colour, text colour)
    'color-on-dark': (V, VL, TXT),
    'color-on-light': (V, VD, INK),
    'white': ('#FFFFFF', '#FFFFFF', '#FFFFFF'),
    'black': ('#000000', '#000000', '#000000'),
}

# ---- monogram (tight box + square with padding)
for name, (cp, c3, _) in VARIANTS.items():
    write(f'logo/p3-mark-{name}.svg', svg(MW, MH, mark(0, 0, 1, cp, c3)))
    pad = 100
    write(f'logo/p3-mark-square-{name}.svg', svg(pad, pad, mark((pad - MW) / 2, (pad - MH) / 2, 1, cp, c3)))

# ---- wordmark: Unbounded 500, outlined
font = instancer.instantiateVariableFont(TTFont(os.path.join(HERE, 'fonts/Unbounded-normal.woff2')), {'wght': 500})
gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font['hmtx']
upm = font['head'].unitsPerEm
kern = {}
try:  # pair kerning from GPOS (format 1 pairs only; enough for this string)
    for lk in font['GPOS'].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = getattr(st, 'ExtSubTable', st)
            if getattr(st, 'Format', None) == 1 and hasattr(st, 'PairSet'):
                for g1, ps in zip(st.Coverage.glyphs, st.PairSet):
                    for pv in ps.PairValueRecord:
                        if pv.Value1 and getattr(pv.Value1, 'XAdvance', 0):
                            kern[(g1, pv.SecondGlyph)] = pv.Value1.XAdvance
except Exception:
    pass

def text_path(text, size, tracking=-0.01):
    k = size / upm
    x, d, prev = 0.0, [], None
    for ch in text:
        g = cmap[ord(ch)]
        if prev and (prev, g) in kern:
            x += kern[(prev, g)] * k
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (k, 0, 0, -k, x, 0)))
        d.append(pen.getCommands())
        x += hmtx[g][0] * k + tracking * size
        prev = g
    asc = font['OS/2'].sCapHeight * k
    return ' '.join(p for p in d if p), x - tracking * size, asc

TEXT_SIZE = 30
tp, tw, cap = text_path('Piko Picture Pipeline', TEXT_SIZE)
for name, (cp, c3, tc) in VARIANTS.items():
    s = 0.80                      # mark height = 0.80 * 82 ≈ 66
    mh, mw = MH * s, MW * s
    gap = 28
    W, H = mw + gap + tw, mh
    base = H / 2 + cap / 2        # text centred on the mark's height
    body = mark(0, 0, s, cp, c3) + f'\n  <path transform="translate({mw+gap:.2f} {base:.2f})" fill="{tc}" d="{tp}"/>'
    write(f'logo/p3-lockup-{name}.svg', svg(round(W, 2), round(H, 2), body))

# ---- favicon: hand-tuned for a 16 px grid (solid 2 px modules, no gaps)
FP = ["XXX.", "X..X", "X..X", "XXX.", "X...", "X..."]
fav = [f'<rect width="16" height="16" rx="3.5" fill="{V}"/>']
for j, r in enumerate(FP):
    for i, c in enumerate(r):
        if c == 'X':
            fav.append(f'<rect x="{2+i*2}" y="{2+j*2}" width="2" height="2" fill="#FFFFFF"/>')
fav.append('<rect x="11" y="2" width="3" height="3" rx="0.6" fill="#D9CCFF"/>')
write('icons/favicon.svg', svg(16, 16, '\n  '.join(fav)))

# ---- app icon (iOS masks the corners itself): graphite field + colour mark
s = 7.2
write('icons/app-icon.svg', svg(1024, 1024, mark((1024 - MW * s) / 2, (1024 - MH * s) / 2, s, V, VL), bg=SURF))
print('ok', round(tw, 1), len(kern))
