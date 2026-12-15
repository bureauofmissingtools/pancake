"""Photograph one subject, then edit its eight rendered poses in the isolated SDK runtime."""

import base64
import io
import json
import sys
from pathlib import Path

from framing import arrangement, axial, elevated, pairs
from PIL import Image
from runtime import VIEW_COUNT, atomic_json, stage

MODEL = "gpt-image-2.6"
SIZE = "2048x2048"


def portrait(prompt):

    default = (
        f"{prompt} Entire single real subject in a three-quarter view from just above. "
        "Separate the extremities clearly, with all points of attachment and identifying details visible. "
        "Natural proportions and true to life surface details. Diffuse studio light with soft shadows."
    )
    return axial(prompt, elevated(prompt, default)) + (
        " One focus-stacked macro photo. The whole specimen is suspended in empty space "
        "against solid light gray. Fill 80 percent of the image with wide clear margins. "
        "No contact shadow, props, supports, inset or labels. Every detail in focus. "
        "Follow the physical description exactly, including the counts and arrangement of parts."
    )


def studio_prompt(prompt, *, blender=False):
    text = portrait(prompt)
    text += (
        " Select a camera direction from which functional openings are easy to inspect. "
        "Where there is a natural opening, show its actual interior depth and visible rim. "
        "Show details of the underside where these are important to identification."
    )
    text = arrangement(prompt, text)
    text += (
        " Unless the description explicitly calls for disassembly, show a single fully assembled physical object. "
        "All constituent parts are joined, seated and fitted in their ordinary positions. "
        "Keep natural openings legible, with depth and shadow visible along their inner walls. "
        "Do not add labels, brand names or dimension markings."
    )
    if pairs(prompt):
        text += (
            " Use a clean broadside composition with a very slight diagonal perspective. "
            "Each member of the counted set must be fully visible along its length from its attachment to its tip. "
            "Stagger their silhouettes naturally so no two merge."
        )
    text += (
        " Orient any flared form with its broadest end uppermost and any narrowing base down. "
        "Keep the object intact, complete and uncut. No invented holes or punctures. "
        "If there is a real opening, make the depth inside legible with contact shadows. "
    )
    if blender:
        return text + (
            "Use a large, diffuse light tent with balanced fill from every side. "
            "Preserve surface pigment and fine relief, minimize sharp reflected light sources, "
            "clipped highlights and strong cast shadows. Retain the requested material."
        )
    return text + "Natural, directional lighting from the upper left showing fine relief."


def save(response, path):
    raw = base64.b64decode(response.data[0].b64_json, validate=True)
    with Image.open(io.BytesIO(raw)) as generated:
        image = generated.convert("RGB")
        pending = path.with_suffix(".pending")
        image.save(pending, format="PNG")
        pending.replace(path)
        return image.size


def studio(client, folder, job):
    stage("Generating the studio photograph")
    job["image_prompt"] = studio_prompt(job["prompt"], blender=job.get("asset_type") == "blender")
    usage = job.get("image_api", {}).get("usage")
    output = folder / "studio.png"
    if output.is_file():
        # The image can be committed just before a shutdown interrupts the receipt.
        with Image.open(output) as image:
            actual = image.size
    else:
        response = client.images.generate(
            model=MODEL,
            prompt=job["image_prompt"],
            size=SIZE,
            quality="high",
            output_format="png",
            n=1,
        )
        actual = save(response, output)
        data = getattr(response, "usage", None)
        usage = data.model_dump(mode="json", exclude_none=True) if data is not None else None
    job["image_api"] = {
        "model": MODEL,
        "requested_size": SIZE,
        "actual_size": actual,
        "quality": "high",
        "n": 1,
    }
    if usage is not None:
        job["image_api"]["usage"] = usage


def view_prompt(prompt):
    return (
        f"Subject: {prompt} The first image is a specimen reference. The second image shows its exact required pose. "
        "Turn the second image into one authentic, ultra sharp, focus-stacked macro photograph of the real object. "
        "Preserve the precise silhouette and placement of the second image pixel for pixel. Show the same specimen "
        "as the first image viewed from this new direction. Use its colors and physical materials. "
        "Recover sharp, fine texture on every surface. Retain the plain background and composition. No labels."
    )


def photograph(client, folder, job):
    prompt = view_prompt(job["prompt"])
    for i in range(VIEW_COUNT):
        # A restarted views process can continue at the first uncommitted edit.
        output = folder / f"edit-{i}.png"
        if output.is_file():
            continue
        stage(f"Photographing additional poses ({i + 1}/{VIEW_COUNT})")
        with (
            (folder / "studio.png").open("rb") as studio_image,
            (folder / f"guide-{i}.png").open("rb") as pose,
        ):
            response = client.images.edit(
                model=MODEL,
                image=[studio_image, pose],
                prompt=prompt,
                size=SIZE,
                quality="high",
                n=1,
            )
        save(response, output)


def main(request, mode):
    from openai import APIConnectionError, APIStatusError, OpenAI

    payload = json.loads(request.read_text(encoding="utf-8"))
    # An API error body may echo credentials. Keep it out of shared job logs.
    try:
        with OpenAI(max_retries=0, timeout=540) as client:
            run(client, request, mode, payload)
    except APIConnectionError:
        raise RuntimeError(
            "Could not reach the Images API. Check the OpenAI base URL in Advanced settings and the service on the Stackroom host."
        ) from None
    except APIStatusError as exc:
        raise RuntimeError(
            f"Images API returned HTTP {exc.status_code}. Check the endpoint, credentials and model access for {MODEL}."
        ) from None


def run(client, request, mode, payload):
    job = payload["job"]
    if mode == "studio":
        studio(client, request.parent, job)
        atomic_json(request, payload)
    elif mode == "views":
        photograph(client, request.parent, job)
    else:
        raise ValueError("Unknown image stage")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
