#!/usr/bin/env python3
"""Generate a flat, deterministic app logo PNG (no network, no AI).

The output is a square RGBA image suitable as the master artwork before
converting to a multi-size .ico with make_icon.py.

Examples:
    python make_logo.py --text BIS --out logo.png
    python make_logo.py --text "報" --shape circle --from "#123B6D" --to "#2F80ED" --out logo.png
    python make_logo.py --text BIS --shape none --out logo-mark.png
"""

import argparse
import math
import os
import sys

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:
    sys.exit("Pillow is required: pip install pillow")


FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msjhbd.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]

LATIN_FIRST_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\seguisb.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]

HEX = "#"


def parse_color(value):
    value = value.strip()
    if value.lower() in ("none", "transparent"):
        return None
    if value.startswith(HEX):
        value = value[1:]
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) != 6:
        raise argparse.ArgumentTypeError(f"invalid color: {value!r}")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def needs_cjk(text):
    return any(
        0x2E80 <= ord(ch) <= 0x9FFF
        or 0xF900 <= ord(ch) <= 0xFAFF
        or 0xFF00 <= ord(ch) <= 0xFFEF
        for ch in text
    )


def load_font(size, explicit=None, text=""):
    candidates = [explicit] if explicit else []
    order = FONT_CANDIDATES if needs_cjk(text) else LATIN_FIRST_CANDIDATES
    candidates += order
    for path in candidates:
        if path and os.path.exists(path):
            return ImageFont.truetype(path, size, index=0)
    raise SystemExit(
        "No bold font found. Pass --font C:\\Windows\\Fonts\\msjhbd.ttc "
        "(CJK) or segoeuib.ttf (Latin)."
    )


def shape_mask(size, shape, radius_ratio, supersample=4):
    """Draw the background shape at 4x then downscale for smooth edges."""
    big = size * supersample
    mask = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(mask)
    pad = int(big * 0.02)
    box = (pad, pad, big - 1 - pad, big - 1 - pad)

    if shape == "rounded":
        d.rounded_rectangle(box, radius=int(big * radius_ratio), fill=255)
    elif shape == "circle":
        d.ellipse(box, fill=255)
    elif shape == "hexagon":
        cx = big / 2
        cy = big / 2
        r = (big - 2 * pad) / 2
        pts = [
            (cx + r * math.cos(math.radians(60 * i - 30)),
             cy + r * math.sin(math.radians(60 * i - 30)))
            for i in range(6)
        ]
        d.polygon(pts, fill=255)
    else:
        raise SystemExit(f"unknown shape: {shape}")

    return mask.resize((size, size), Image.LANCZOS)


def gradient(size, top, bottom):
    ramp = Image.linear_gradient("L").resize((size, size), Image.BILINEAR)
    return ImageOps.colorize(ramp, black=top, white=bottom).convert("RGBA")


def fit_font(text, max_w, max_h, explicit_font):
    size = int(max_h)
    for _ in range(40):
        font = load_font(size, explicit_font, text)
        tmp = ImageDraw.Draw(Image.new("L", (8, 8)))
        bbox = tmp.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        if w <= max_w and h <= max_h:
            return font, bbox
        size = int(size * 0.92)
        if size < 8:
            break
    return load_font(max(8, size), explicit_font, text), None


def draw_glyph(base, text, color, explicit_font, width_ratio=0.66, height_ratio=0.52):
    size = base.size[0]
    font, bbox = fit_font(text, int(size * width_ratio), int(size * height_ratio), explicit_font)
    if bbox is None:
        d = ImageDraw.Draw(Image.new("L", (8, 8)))
        bbox = d.textbbox((0, 0), text, font=font)

    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    x = (size - w) / 2 - bbox[0]
    # Optical vertical centering: keep the cap-height center, not the em box.
    y = (size - h) / 2 - bbox[1]
    d.text((x, y), text, font=font, fill=color + (255,))
    return layer


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", default="APP", help="1-3 characters / letters (default: APP)")
    p.add_argument("--shape", default="rounded", choices=["rounded", "circle", "hexagon", "none"])
    p.add_argument("--from", dest="color_from", type=parse_color, default=parse_color("#173A6B"))
    p.add_argument("--to", dest="color_to", type=parse_color, default=parse_color("#2F80ED"))
    p.add_argument("--glyph", type=parse_color, default=parse_color("#FFFFFF"))
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--radius", type=float, default=0.22, help="corner radius ratio for rounded shape")
    p.add_argument("--font", default=None, help="explicit .ttf/.ttc path")
    p.add_argument("--gloss", action="store_true", help="subtle top highlight")
    p.add_argument("--out", default="logo.png")
    args = p.parse_args()

    if args.size < 256:
        sys.exit("--size must be >= 256 (the 256px ICO layer needs real pixels)")

    text = args.text.strip()[:3]
    if not text:
        sys.exit("--text cannot be empty")

    if args.shape == "none":
        canvas = Image.new("RGBA", (args.size, args.size), (0, 0, 0, 0))
        canvas = Image.alpha_composite(canvas, draw_glyph(canvas, text, args.color_from, args.font, 0.86, 0.62))
        out = canvas
    else:
        mask = shape_mask(args.size, args.shape, args.radius)
        bg = gradient(args.size, args.color_from, args.color_to)
        canvas = Image.new("RGBA", (args.size, args.size), (0, 0, 0, 0))
        canvas.paste(bg, (0, 0), mask)

        if args.gloss:
            ramp = Image.linear_gradient("L").resize((args.size, args.size), Image.BILINEAR)
            alpha = ramp.point(lambda v: max(0, 55 - int(v * 0.5)))
            highlight = Image.new("RGBA", (args.size, args.size), (255, 255, 255, 255))
            highlight.putalpha(alpha)
            highlight = highlight.filter(ImageFilter.GaussianBlur(args.size * 0.02))
            highlight = Image.composite(
                highlight, Image.new("RGBA", canvas.size, (0, 0, 0, 0)), mask
            )
            canvas = Image.alpha_composite(canvas, highlight)

        glyph = draw_glyph(canvas, text, args.glyph, args.font)
        out = Image.alpha_composite(canvas, glyph)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    out.save(args.out, "PNG")
    print(f"logo: {args.out} ({out.size[0]}x{out.size[1]})")
    print(f"next: python scripts/make_icon.py -i {args.out} -o <same-dir>/icon.ico")


if __name__ == "__main__":
    main()
