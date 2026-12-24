"""Build deterministic RGB test frames with large, unique center marks."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import copyfile

import numpy as np
from PIL import Image, ImageCms


def marker(index):
    return 24 + 18 * index, 205, 73


def generate(directory, width, height, extension, count):
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("Choose an empty fixture directory.")
    rng = np.random.default_rng(47)
    texture = rng.integers(72, 160, (height, width), dtype=np.uint8)
    pixels = np.repeat(texture[:, :, None], 3, axis=2)
    options = {}
    if extension == "tagged":
        profile = bytearray(
            ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        )
        profile[24:36] = bytes.fromhex("07d0 0001 0001 0000 0000 0000")
        options["icc_profile"] = bytes(profile)
        extension = "jpg"
    for index in range(12):
        pixels[height // 3 : 2 * height // 3, width // 3 : 2 * width // 3] = marker(
            index
        )
        Image.fromarray(pixels).save(
            directory / f"{index:02d}.{extension}", quality=90, **options
        )

    for index in range(12, count):
        copyfile(
            directory / f"{index % 12:02d}.{extension}",
            directory / f"{index:02d}.{extension}",
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("width", type=int)
    parser.add_argument("height", type=int)
    parser.add_argument("extension", choices=["jpg", "tif", "tagged"])
    parser.add_argument(
        "--count", type=int, choices=[12, 100, 500, 1000, 4096], default=12
    )
    args = parser.parse_args()
    generate(**vars(args))
