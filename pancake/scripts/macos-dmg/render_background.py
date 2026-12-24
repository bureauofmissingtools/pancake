"""Render the Finder background at 1x and 2x. Requires Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


HERE = Path(__file__).resolve().parent
FONTS = HERE.parents[1] / "crates/pancake-gui/assets/fonts"
WIDTH, HEIGHT = 800, 520
INK = "#202020"
SECONDARY = "#484848"


def render(scale):
    """Keep the three Finder icons and their labels clear of the artwork."""
    # Supersample the small controls so curves and hairlines survive at 1x.
    unit = 4
    image = Image.new("RGB", (WIDTH * unit, HEIGHT * unit), "#f5f5f5")
    draw = ImageDraw.Draw(image)

    def text(x, y, value, size, *, strong=False, anchor="lm", fill=INK):
        weight = "SemiBold" if strong else "Regular"
        font = ImageFont.truetype(str(FONTS / f"SpaceGrotesk-{weight}.ttf"), size * unit)
        draw.text((x * unit, y * unit), value, font=font, fill=fill, anchor=anchor)

    def box(bounds, fill, *, radius=6, outline=None, width=1):
        draw.rounded_rectangle(tuple(n * unit for n in bounds), radius=radius * unit,
                               fill=fill, outline=outline, width=width * unit)

    def line(points, *, width=1, fill=SECONDARY):
        draw.line([(x * unit, y * unit) for x, y in points],
                  fill=fill, width=width * unit, joint="curve")

    text(400, 36, "Drag Pancake Stacker to Applications", 26, strong=True, anchor="mm")
    line(((349, 114), (451, 114)), width=4)
    line(((435, 98), (451, 114), (435, 130)), width=4)
    line(((36, 220), (764, 220)), fill="#cccccc")
    text(400, 251, "If macOS blocks Pancake Stacker", 21, strong=True, anchor="mm")
    text(400, 279, "Double-click Privacy & Security below. Scroll to Security, click Open Anyway, then confirm.",
         15, anchor="mm", fill=SECONDARY)

    # Illustrate the Security section as it appears after a blocked launch.
    # Reference: https://support.apple.com/en-us/102445 (macOS Sequoia).
    shadow = Image.new("L", image.size)
    ImageDraw.Draw(shadow).rounded_rectangle((254 * unit, 316 * unit, 764 * unit, 492 * unit),
                                            radius=12 * unit, fill=46)
    image.paste("#000000", (0, 0, *image.size), shadow.filter(ImageFilter.GaussianBlur(7 * unit)))
    box((254, 310, 764, 486), "#fafafa", radius=12, outline="#bdbdbd")
    for x, color in ((275, "#ff5f57"), (294, "#febc2e"), (313, "#28c840")):
        box((x - 6, 324, x + 6, 336), color)
    line(((350, 324), (344, 330), (350, 336)), width=2)
    line(((369, 324), (375, 330), (369, 336)), width=2, fill="#aaaaaa")
    text(394, 329, "Privacy & Security", 16, strong=True)
    line(((255, 350), (763, 350)), fill="#d8d8d8")

    text(282, 368, "Security", 14, strong=True)
    box((272, 381, 746, 414), "#f0f0f0", outline="#e1e1e1")
    text(282, 397, "Allow applications from", 13)
    text(713, 397, "App Store & Known Developers", 13, anchor="rm")
    box((719, 389, 735, 406), "#dedede", radius=4)
    line(((724, 396), (727, 393), (730, 396)))
    line(((724, 399), (727, 402), (730, 399)))

    box((272, 422, 746, 469), "#f0f0f0", outline="#e1e1e1")
    text(282, 445, "“Pancake Stacker” was blocked to protect your Mac.", 12)
    box((622, 430, 738, 461), None, outline="#0064d8", width=2, radius=8)
    box((627, 435, 733, 456), "#ffffff", outline="#cccccc", radius=5)
    text(680, 445, "Open Anyway", 13, anchor="mm")
    return image.resize((WIDTH * scale, HEIGHT * scale), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    render(1).save(HERE / "first-launch.png", optimize=True)
    render(2).save(HERE / "first-launch@2x.png", optimize=True)
