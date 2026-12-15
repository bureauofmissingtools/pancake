"""Validate Stackroom prompts and save the reconstructed subject at macro scale."""

import json
import re

from .calibration import calibrate
from .publication import publish
from .runtime import EXPORT_SETTINGS, sha256

PROMPT_LIMIT = 8192
MEASURE = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*(mm|cm|µm|μm|um|millimet(?:er|re)s?|centimet(?:er|re)s?)\b", re.IGNORECASE,
)
EXAMPLE_PROMPTS = {
    "Jewel beetle": "A green 32 mm jewel beetle with a bronze-red stripe on each wing case, six articulated legs, and two antennae.",
    "Raspberry": "A ripe 21 mm red raspberry with fleshy drupelets and an exposed hollow at its base.",
    "Smoky quartz": "A 43 mm cluster of pale smoky quartz crystals on a rough mineral matrix, with uneven hexagonal tips and cloudy zones.",
    "Brass insert": "A 5.7 mm yellow-brass heat-set insert with two opposed knurl bands, a threaded through-bore, and edge chamfers.",
    "Pinecone": "A 59 mm dry open pinecone with overlapping woody scales, dark recesses, ridged grain, and asymmetric tips.",
    "Origami crane": "A 32 mm origami crane folded from burgundy paper, with a pointed beak, spread wings, and sharp, layered creases.",
    "Leaf with dew": "A 54 mm waxy camellia leaf with a prominent midrib, fine secondary veins, and clear water droplets.",
    "Bumblebee": "A 24 mm bumblebee with fuzzy yellow and black bands, six legs and translucent wings.",
    "Brass padlock": "A 35 mm brass padlock with a curved steel shackle and a keyway.",
    "Strawberry": "A 29 mm ripe strawberry with a green leafy cap and pale seeds.",
    "Glass perfume bottle": "A 42 mm translucent green glass perfume bottle with a faceted stopper.",
    "Pinecone (36 mm)": "A 36 mm dry brown pinecone with open woody scales.",
    "Wool mitten": "A 20 mm red knitted wool mitten with a ribbed cuff.",
    "Scallop shell": "A 31 mm striped sea scallop shell with radiating ribs and a pearly interior.",
    "Pink orchid": "A 46 mm pink orchid blossom with a speckled throat.",
    "Integrated circuit": "A 22 mm black integrated circuit in a rectangular package with two rows of silver pins.",
    "Volcanic rock": "A 33 mm chunk of porous black volcanic rock.",
}


def prompt_request(form):
    if not isinstance(form, dict) or form.keys() - {"prompt", "seed"} or not isinstance(form.get("prompt"), str):
        raise ValueError("Send a text prompt and, optionally, a seed.")
    prompt = form["prompt"].strip()
    if not prompt or len(prompt) > PROMPT_LIMIT:
        raise ValueError(f"Enter a prompt of 1 to {PROMPT_LIMIT} characters.")
    extent = 25.
    if match := MEASURE.search(prompt):
        number, unit = match.groups()
        unit = unit.casefold()
        factor = .001 if unit in {"µm", "μm", "um"} else 10 if unit.startswith("c") else 1
        extent = float(number) * factor
        if not .5 <= extent <= 300:
            raise ValueError("Describe a subject between 0.5 and 300 mm across.")
    subject = {"prompt": prompt, "label": " ".join(prompt.split())[:140], "extent_m": extent / 1000}
    if "seed" in form:
        seed = form["seed"]
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("Enter a seed from 0 to 4294967295.")
        subject["seed"] = seed
    return subject


def export_asset(folder, job):
    receipt = folder / "generation.json"
    native = folder / "native.ply"
    ply = folder / "source.ply"
    inference = json.loads(receipt.read_text(encoding="utf-8"))
    if inference.get("seed") != job["seed"] or inference.get("prompt") != job["prompt"]:
        raise ValueError("The generator receipt does not match this prompt.")
    if inference.get("ply_sha256") and inference["ply_sha256"] == sha256(ply):
        native.unlink(missing_ok=True)
        return
    # Older jobs can be interrupted after producing native.ply.
    if inference.get("source_ply_sha256") != sha256(native):
        raise ValueError("The generator receipt does not match this prompt and PLY.")
    extent_m = job["extent_m"]
    span, calibration = calibrate(native, ply, extent_m, job["seed"], EXPORT_SETTINGS, inference)
    publish(folder, job, inference, span, calibration, EXPORT_SETTINGS)
    native.unlink()
