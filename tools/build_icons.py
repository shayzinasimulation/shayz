#!/usr/bin/env python
"""
Build the whole shayz icon set from one pixel-art coin.

The mark is rebuilt from the source logo (a CryptoPunks-style coin) with a
hard-edged rasterizer: no anti-aliasing, and only ever scaled by INTEGER
factors with NEAREST so the pixels stay square at every output size. The
previous icons were bicubic downscales of the 1024px art, which is why they
looked soft and muddy — that is the bug this fixes.

Structure of the coin, in draw order:
  1. hard near-black outline, stair-stepped
  2. thin outer rim band, lit up-left / shaded down-right
  3. inner disc offset up-left, edged gold on the lit side, deep on the shaded
  4. vertical milled grain inside the inner disc (dropped at 16px, where
     alternating columns alias into noise)

Two cuts ship: a 16px cut with no grain, and a 32/48px cut with grain.
"""
import os
import sys
from PIL import Image, ImageDraw, ImageFont

# ── palette, sampled from the source art ───────────────────────────
OUTLINE = (11, 7, 5)
GOLD    = (243, 178, 74)
LIGHT   = (224, 136, 44)
MID     = (198, 112, 16)
DARK    = (158, 76, 12)
DEEP    = (104, 56, 14)
PAPER   = (245, 241, 229)
INK     = (35, 35, 35)
MUTED   = (95, 92, 85)
CLEAR   = (0, 0, 0, 0)


def coin(n, ow=None, r_in_frac=0.84, off_frac=0.05, shade=0.70, grain=2):
    """Rasterize the coin on an n x n integer grid. Returns RGBA."""
    if ow is None:
        ow = 1 if n <= 16 else max(2, round(n / 16))
    im = Image.new("RGBA", (n, n), CLEAR)
    px = im.load()
    c = n / 2.0
    r_out = c - 0.5
    r_body = r_out - ow
    off = n * off_frac
    icx, icy = c - off, c - off
    r_in = r_body * r_in_frac
    iw = max(1.0, n / 20.0)

    for y in range(n):
        for x in range(n):
            fx, fy = x + 0.5, y + 0.5
            dx, dy = fx - c, fy - c
            d = (dx * dx + dy * dy) ** 0.5
            if d > r_out:
                continue
            if d > r_body:                          # 1
                px[x, y] = OUTLINE + (255,)
                continue
            t = (dx + dy) / (r_body * 1.414)        # -1 lit .. +1 shaded
            idx = ((fx - icx) ** 2 + (fy - icy) ** 2) ** 0.5
            if idx > r_in:                          # 2
                col = LIGHT if t < 0.15 else DARK
            elif idx > r_in - iw:                   # 3
                col = GOLD if t < 0.05 else DEEP
            else:                                   # 4
                col = MID
                if t > shade:
                    col = DARK
                if grain and x % grain == 0:
                    col = LIGHT if col is MID else MID
            px[x, y] = col + (255,)
    return im


def nearest(im, f):
    return im.resize((im.size[0] * f, im.size[1] * f), Image.NEAREST)


def on_paper(art, size, frac=1.0):
    """
    Centre art on opaque paper at `size`, keeping INTEGER scale.

    `frac` caps how much of the canvas the mark may fill. Android maskable
    icons can be cropped to the inner ~80%, so anything serving purpose
    "maskable" must stay well inside that or the outline gets shaved off.
    """
    g = art.size[0]
    f = max(1, int((size * frac) // g))
    a = nearest(art, f)
    bg = Image.new("RGB", (size, size), PAPER)
    bg.paste(a, ((size - a.size[0]) // 2, (size - a.size[1]) // 2), a)
    return bg


def write_ico(path, images):
    """
    Write a multi-resolution .ico by hand.

    Pillow's ICO writer resamples one source image down to each requested
    size, which reintroduces exactly the blur we're removing. Here each entry
    is an independently rasterized pixel-art cut, stored as a PNG payload
    (valid in ICO since Vista and understood by every current browser).
    """
    import struct
    from io import BytesIO

    payloads = []
    for im in images:
        buf = BytesIO()
        im.save(buf, format="PNG", optimize=True)
        payloads.append((im.size[0], buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(payloads))
    offset = 6 + 16 * len(payloads)
    entries, blobs = b"", b""
    for size, data in payloads:
        entries += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,   # 0 encodes 256
            0 if size >= 256 else size,
            0, 0, 1, 32,
            len(data), offset,
        )
        blobs += data
        offset += len(data)

    with open(path, "wb") as fh:
        fh.write(header + entries + blobs)


def to_svg(art, box=32, cls=None):
    """
    Emit true pixel-art SVG with shape-rendering="crispEdges" so no renderer
    smooths it.

    Pixels are merged into maximal rectangles (grow right, then grow down while
    the whole span still matches) rather than one rect per row. On this mark
    that cuts the rect count by roughly 3x, which matters because this markup
    is inlined into the document for the loading screen.
    """
    px = art.load()
    n = art.size[0]
    seen = [[False] * n for _ in range(n)]
    runs = {}

    for y in range(n):
        for x in range(n):
            if seen[y][x]:
                continue
            c = px[x, y]
            if c[3] == 0:
                seen[y][x] = True
                continue
            # grow right
            w = 1
            while x + w < n and not seen[y][x + w] and px[x + w, y] == c:
                w += 1
            # grow down while the full span matches
            h = 1
            while y + h < n:
                if any(seen[y + h][x + i] or px[x + i, y + h] != c for i in range(w)):
                    break
                h += 1
            for dy in range(h):
                for dx in range(w):
                    seen[y + dy][x + dx] = True
            runs.setdefault("#%02X%02X%02X" % c[:3], []).append((x, y, w, h))

    order = ["#%02X%02X%02X" % c for c in (OUTLINE, DARK, DEEP, MID, LIGHT, GOLD)]
    keys = [k for k in order if k in runs] + [k for k in runs if k not in order]

    attrs = 'class="%s" ' % cls if cls else ""
    # A standalone favicon file declares intrinsic width/height as well as a
    # viewBox — some consumers refuse to scale an SVG that has no intrinsic
    # size. The inline curtain copy omits them, since CSS sizes it there.
    size = "" if cls else 'width="%d" height="%d" ' % (box, box)
    out = [
        '<svg %s%sxmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
        'shape-rendering="crispEdges" role="img" aria-label="shayz">'
        % (attrs, size, box, box),
        "  <title>shayz</title>",
        "  <!-- Pixel-art coin, rebuilt from the shayz logo. Pixels are merged",
        "       into maximal rectangles; crispEdges keeps the stair-steps hard at",
        "       any zoom. Do not 'optimise' this into smooth circles - staying",
        "       pixel art is the entire point. Regenerate, don't hand-edit. -->",
    ]
    for k in keys:
        out.append('  <g fill="%s">' % k)
        for (x, y, w, h) in runs[k]:
            parts = ['x="%d"' % x, 'y="%d"' % y]
            parts.append('width="%d"' % w)
            parts.append('height="%d"' % h)
            out.append("    <rect %s/>" % " ".join(parts))
        out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build_og(art, path):
    """1200x630 social card: the coin, the wordmark, one line of copy."""
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)

    # faint vertical slats, same light field as the site
    for x in range(0, W, 58):
        d.rectangle([x, 0, x + 3, H], fill=(241, 236, 222))

    a = nearest(art, 9)                       # 32 * 9 = 288
    im.paste(a, (108, (H - a.size[0]) // 2), a)

    # The card is drawn in the site's own faces. Those TTFs are NOT committed
    # (they're served from Google Fonts at runtime), so fetch them next to this
    # script before rebuilding og.png, or the card silently falls back to
    # Georgia and stops matching the site:
    #
    #   curl -s 'https://fonts.googleapis.com/css2?family=Instrument+Serif\
    #     &family=Instrument+Sans:wght@600' -A Mozilla/5.0 \
    #     | grep -oE 'https://[^)]*\.ttf'
    #
    # then save them as instrument-sans.ttf and instrument-serif.ttf here.
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        serif = ImageFont.truetype(os.path.join(here, "instrument-serif.ttf"), 132)
        sans = ImageFont.truetype(os.path.join(here, "instrument-sans.ttf"), 33)
    except OSError:
        print("  ! Instrument fonts not found next to this script — "
              "og.png is falling back to Georgia and will not match the site.")
        serif = ImageFont.truetype("/System/Library/Fonts/Supplemental/Georgia.ttf", 128)
        sans = ImageFont.load_default()

    tx = 108 + a.size[0] + 76
    # Instrument Serif has a deep 'y' descender; the tagline sits clear of it
    # rather than at a round number.
    d.text((tx, 206), "shayz", font=serif, fill=INK)
    d.text((tx + 5, 392),
           "crypto tools · on-device iOS AI",
           font=sans, fill=MUTED)
    im.save(path, optimize=True)


def main(icons_dir):
    m16 = coin(16, grain=0)                   # no grain: aliases at 16px
    m32 = coin(32, grain=2)
    m48 = coin(48, grain=2)
    m64 = coin(64, grain=2)

    # ── favicons: transparent, so the mark adapts to light/dark tab strips
    m16.save(f"{icons_dir}/favicon-16.png", optimize=True)
    m32.save(f"{icons_dir}/favicon-32.png", optimize=True)

    # A large transparent cut for Google Search, which recommends an icon
    # larger than 48x48 and rasterizes from whatever rel="icon" offers. 256 is
    # 32x8, so the integer upscale keeps every pixel square; transparency lets
    # it sit on both the light and dark SERP surfaces.
    nearest(m32, 8).save(f"{icons_dir}/favicon-256.png", optimize=True)

    # ── .ico with three real, separately-drawn sizes
    write_ico(f"{icons_dir}/favicon.ico", [m16, m32, m48])

    # Also at the site root. Browsers, crawlers and link-preview bots request
    # /favicon.ico directly without reading <link> tags, so this copy is not
    # redundant — and writing it here keeps it from going stale on a rebuild.
    root = os.path.dirname(os.path.abspath(icons_dir))
    write_ico(os.path.join(root, "favicon.ico"), [m16, m32, m48])

    # ── platform icons: opaque, padded so maskable crops stay safe.
    #    The 512 serves purpose "maskable" in the manifest, so it is held to
    #    75% of the canvas — inside Android's 80% safe circle.
    on_paper(m32, 180, frac=0.89).save(f"{icons_dir}/apple-touch-icon.png", optimize=True)
    on_paper(m32, 192, frac=0.84).save(f"{icons_dir}/android-chrome-192x192.png", optimize=True)
    on_paper(m64, 512, frac=0.75).save(f"{icons_dir}/android-chrome-512x512.png", optimize=True)

    with open(f"{icons_dir}/favicon.svg", "w") as fh:
        fh.write(to_svg(m32))

    build_og(m32, f"{icons_dir}/og.png")

    # curtain fragment for index.html: same art, indented to sit in the markup
    frag = to_svg(m32, cls="curtain__mark")
    body = "\n".join("  " + ln if ln.strip() else ln
                     for ln in frag.rstrip("\n").split("\n"))
    with open(os.path.join(os.path.dirname(os.path.abspath(icons_dir)),
                           "curtain_frag.svg"), "w") as fh:
        fh.write(body + "\n")
    print("built icons in", icons_dir)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "icons")
