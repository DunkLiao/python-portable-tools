#!/usr/bin/env python3
"""Convert a square-ish logo (PNG/JPG) into a multi-resolution Windows .ico.

Examples:
    python make_icon.py -i assets/logo.png -o assets/icon.ico
    python make_icon.py -i logo.png -o icon.ico --pad 6 --sizes 16,24,32,48,64,128,256
    python make_icon.py -i logo.png -o icon.ico --pngset assets/icons

Why not hand a PNG straight to PyInstaller: the .ico must carry several
layers or Windows scales a single bitmap badly in Explorer / taskbar.
"""

import argparse
import os
import sys

try:
    from PIL import Image, ImageChops
except ImportError:
    sys.exit("Pillow is required: pip install pillow")

DEFAULT_SIZES = [16, 24, 32, 48, 64, 128, 256]


def parse_hex(value):
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) != 6:
        raise argparse.ArgumentTypeError(f"invalid color: {value!r}")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def alpha_bbox(img):
    if img.mode not in ("RGBA", "LA"):
        return None
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] == 255:
        return None
    return alpha.getbbox()


def solid_bbox(img):
    """Trim a solid background by comparing against the top-left pixel."""
    rgb = img.convert("RGB")
    corner = Image.new("RGB", img.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, corner).convert("L")
    mask = diff.point(lambda v: 255 if v > 12 else 0)
    return mask.getbbox()


def square_pad(img, pad_ratio):
    w, h = img.size
    side = int(round(max(w, h) * (1 + 2 * pad_ratio)))
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, ((side - w) // 2, (side - h) // 2), img if img.mode == "RGBA" else None)
    return canvas


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-i", "--input", required=True)
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--sizes", default=",".join(map(str, DEFAULT_SIZES)))
    p.add_argument("--pad", type=float, default=4.0, help="percent padding per side (default 4)")
    p.add_argument("--bg", type=parse_hex, default=None, help="flatten onto this color instead of keeping alpha")
    p.add_argument("--pngset", default=None, help="also export PNGs of every size into this folder")
    args = p.parse_args()

    if not os.path.exists(args.input):
        sys.exit(f"input not found: {args.input}")

    img = Image.open(args.input).convert("RGBA")
    if img.size[0] < 256 or img.size[1] < 256:
        print(f"warning: source is {img.size[0]}x{img.size[1]}; 256px ICO layer will be upscaled")

    bbox = alpha_bbox(img) or solid_bbox(img)
    if bbox:
        img = img.crop(bbox)

    img = square_pad(img, args.pad / 100.0)

    if args.bg is not None:
        flat = Image.new("RGBA", img.size, args.bg + (255,))
        img = Image.alpha_composite(flat, img)

    sizes = sorted({int(s) for s in args.sizes.split(",") if s.strip()})
    if max(sizes) < 256:
        print("warning: include 256 in --sizes; Explorer large icons will look soft")

    out_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(out_dir, exist_ok=True)
    img.save(args.output, format="ICO", sizes=[(s, s) for s in sizes])

    # Verify by reopening: catches plugin fallbacks that silently write 1 layer.
    with Image.open(args.output) as check:
        got = sorted(s[0] for s in check.info.get("sizes", []))
        if not got:
            got = [check.size[0]]
        missing = [s for s in sizes if s not in got]
        if missing:
            sys.exit(f"ICO verification failed, missing layers: {missing} (got {got})")

    print(f"icon: {args.output}")
    print(f"layers: {', '.join(str(s) for s in got)}")

    if args.pngset:
        os.makedirs(args.pngset, exist_ok=True)
        stem = os.path.splitext(os.path.basename(args.input))[0]
        for s in sizes:
            img.resize((s, s), Image.LANCZOS).save(os.path.join(args.pngset, f"{stem}-{s}.png"))
        print(f"png set: {args.pngset}")

    print("check 16px by eye before shipping: shape must still read, not a blob.")


if __name__ == "__main__":
    main()
