"""Render the Finder background at 1x and 2x. Requires Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


HERE = Path(__file__).resolve().parent
FONTS = HERE.parents[1] / "crates/pancake-gui/assets/fonts"
WIDTH, HEIGHT = 800, 540
INK = "#202020"
SECONDARY = "#484848"
ACCENT = "#0064d8"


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
    steps = (
        (24, "Double-click this shortcut"),
        (308, "Scroll down to Security"),
        (578, "Click Open Anyway"),
    )
    for number, (x, label) in enumerate(steps, start=1):
        box((x, 282, x + 24, 306), ACCENT, radius=12)
        text(x + 12, 293, str(number), 15, strong=True, anchor="mm", fill="#ffffff")
        text(x + 32, 293, label, 15, strong=True)

    # Illustrate the Security section as it appears after a blocked launch.
    # Reference: https://support.apple.com/en-us/102445 (macOS Sequoia).
    shadow = Image.new("L", image.size)
    ImageDraw.Draw(shadow).rounded_rectangle((254 * unit, 336 * unit, 764 * unit, 512 * unit),
                                            radius=12 * unit, fill=46)
    image.paste("#000000", (0, 0, *image.size), shadow.filter(ImageFilter.GaussianBlur(7 * unit)))
    box((254, 330, 764, 506), "#fafafa", radius=12, outline="#bdbdbd")
    for x, color in ((275, "#ff5f57"), (294, "#febc2e"), (313, "#28c840")):
        box((x - 6, 344, x + 6, 356), color)
    line(((350, 344), (344, 350), (350, 356)), width=2)
    line(((369, 344), (375, 350), (369, 356)), width=2, fill="#aaaaaa")
    text(394, 349, "Privacy & Security", 16, strong=True)
    line(((255, 370), (763, 370)), fill="#d8d8d8")

    text(282, 388, "Security", 14, strong=True)
    box((272, 401, 746, 434), "#f0f0f0", outline="#e1e1e1")
    text(282, 417, "Allow applications from", 13)
    text(713, 417, "App Store & Known Developers", 13, anchor="rm")
    box((719, 409, 735, 426), "#dedede", radius=4)
    line(((724, 416), (727, 413), (730, 416)))
    line(((724, 419), (727, 422), (730, 419)))

    box((272, 442, 746, 489), "#f0f0f0", outline="#e1e1e1")
    text(282, 465, "“Pancake Stacker” was blocked to protect your Mac.", 12)
    box((622, 450, 738, 481), None, outline=ACCENT, width=2, radius=8)
    box((627, 455, 733, 476), "#ffffff", outline="#cccccc", radius=5)
    text(680, 465, "Open Anyway", 13, anchor="mm")
    return image.resize((WIDTH * scale, HEIGHT * scale), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    render(1).save(HERE / "first-launch.png", optimize=True)
    render(2).save(HERE / "first-launch@2x.png", optimize=True)
