"""Label review sheets at their intended inspection size, in reading order."""

from PIL import Image, ImageDraw, ImageFont


def grid(items, columns, size):
    w, h = size
    rows = (len(items) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * w, rows * (h + 18)), "#191919")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for i, (label, image) in enumerate(items):
        x, y = (i % columns) * w, (i // columns) * (h + 18)
        sheet.paste(image.resize(size, Image.Resampling.LANCZOS), (x, y))
        draw.text((x + 2, y + h), label, fill="white", font=font)
    return sheet


def stack(*sheets):
    out = Image.new("RGB", (max(s.width for s in sheets), sum(s.height for s in sheets)), "#191919")
    y = 0
    for sheet in sheets:
        out.paste(sheet, ((out.width - sheet.width) // 2, y))
        y += sheet.height
    return out


def save(sheet, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, compress_level=1)


def locator(image, region, native_size):
    out = image.copy()
    x, y = (p * n / d for p, n, d in zip(region["pixel"], out.size, native_size))
    w, h = (n / (2 * region["magnification"]) for n in out.size)
    ImageDraw.Draw(out).rectangle((x-w, y-h, x+w, y+h), outline="#ffce51", width=2)
    return out


def pages(directory, stem, items, size=(480, 384)):
    paths = []
    for i in range(0, len(items), 9):
        path = directory / f"{stem}-{i//9}.png"
        part = items[i:i+9]
        save(grid(part, min(3, len(part)), size), path)
        paths.append(path.name)
    return paths
