"""Compose a macro photography brief from a free-form prompt."""

import re


def profile(prompt):
    """Ask the image prior to show both sides of an even arrangement in profile."""
    counts = ("two", "four", "six", "eight", "ten", "twelve")
    half = ("one", "two", "three", "four", "five", "six")
    sizes = dict(zip(counts, half, strict=True))
    sizes.update({str(i * 2): word for i, word in enumerate(half, 1)})
    match = re.search(
        r"\b(" + "|".join(sizes) + r") ([a-z]+s)\b", prompt, re.IGNORECASE
    )
    if not match:
        return None
    count = sizes[match[1].lower()]
    return (
        f"{prompt} Exactly {count} of the {match[2]} on each side, evenly paired. "
        "Real specimen shown in near lateral profile from slightly above, broadside to the camera, "
        "the nearest side with every detail fully visible. Natural spacing and clear attachment points. "
        "Macro studio photograph, neutral gray backdrop, no stand, no ground, entire object in frame. "
        "Extreme sharpness throughout, fine surface texture in soft light."
    )


def study(prompt, default):
    if re.search(r"\b(interior|lining|inner|inside|concave)\b", prompt, re.IGNORECASE):
        return (
            f"{prompt} The single object is tilted toward the viewer to show the inside face. "
            "Looking across the inner surface at a shallow angle. Entire outline and rim clearly visible. "
            "A pristine real specimen from a scientific collection in exceptionally sharp focus. Soft daylight, neutral gray background."
        )
    return profile(prompt) or default


def elevated(prompt, default):
    """For groups, prefer an elevated view showing the entire arrangement."""
    if re.search(
        r"\b(rows|columns|lines|arrays|ranks|rings|groups) of\b", prompt, re.IGNORECASE
    ):
        return (
            f"{prompt} The whole layout is clearly visible in an elevated three-quarter view. "
            "Looking down across the broadest face of the object with the spacing of every "
            "element and the opposing edges plainly visible. Single real specimen centered "
            "against a light gray background with a clear margin, daylight, macro photography, "
            "sharp throughout. Fine natural imperfections."
        )
    return study(prompt, default)


def axial(prompt, default):
    if re.search(r"\b(interior|lining|inner|inside|concave)\b", prompt, re.IGNORECASE):
        return (
            f"{prompt} A single specimen, interior face pointing straight at the camera, "
            "in a flat lay viewed from directly overhead. Full outline with natural proportions. "
            "Museum collection macro photography with legible fine detail from edge to edge, isolated on neutral gray."
        )
    return default


def arrangement(prompt, default):
    """Keep the length of repeated elements visible in an oblique projection."""
    if not re.search(
        r"\b(rows|columns|arrays|lines|groups|ranks) of\b", prompt, re.IGNORECASE
    ):
        return default
    return (
        f"{prompt} A single real specimen floating freely with the longest side horizontal. "
        "Show the complete arrangement from a shallow three-quarter side angle. "
        "Make the length of each projecting element visible all the way from its attachment to its free end. "
        "Give each row a distinct silhouette. Realistic geometry, true colors and natural finish, "
        "focus-stacked macro photography in soft diffused light against uniform light gray. "
        "One complete object with a clear margin on all sides. No labels, support, ground or contact shadow."
    )


def pairs(text):
    """Read a count of individuals, ignoring counts of groups or dimensions."""
    words = ("four", "six", "eight", "ten", "twelve")
    counts = {w: k for k, w in enumerate(words, 2)}
    counts.update({str(2 * k): k for k in range(2, 7)})
    match = re.search(
        r"\b(" + "|".join(counts) + r") [a-z]+s\b(?! of\b)", text, re.IGNORECASE
    )
    return 0 if match is None else counts[match[1].lower()]
