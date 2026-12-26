"""Optional host-mediated study material. No general URL or file download tool."""

import base64
from io import BytesIO
import json
from urllib.parse import urlencode, urlsplit

from PIL import Image

AGENT = "Stackroom/1.0 (https://github.com/bureauofmissingtools/pancake)"


def read(client, url, limit, types):
    with client.stream("GET", url) as response:
        response.raise_for_status()
        if response.headers.get("Content-Type", "").split(";")[0] not in types:
            raise ValueError("Unexpected reference format")
        data = bytearray()
        for chunk in response.iter_bytes(65536):
            if len(data) + len(chunk) > limit:
                raise ValueError("Oversized reference")
            data.extend(chunk)
        return data


def thumbnail(client, url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {"upload.wikimedia.org", "thumb.wikimedia.org"}:
        raise ValueError("Unsupported thumbnail host")
    raw = read(client, url, 4 * 1024**2, {"image/jpeg", "image/png"})
    with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as image:
        if image.width * image.height > 8_000_000:
            raise ValueError("Oversized thumbnail")
        image.thumbnail((896, 896))
        out = BytesIO()
        image.convert("RGB").save(out, "JPEG", quality=90)
    return dict(type="input_image", image_url="data:image/jpeg;base64," +
                base64.b64encode(out.getvalue()).decode("ascii"))


def search(query):
    import httpx

    params = dict(action="query", format="json", generator="search", gsrsearch=query[:200],
                  gsrlimit=4, prop="pageimages|extracts", exintro=1, explaintext=1, exchars=450,
                  exlimit=4, pithumbsize=800)
    pieces = []
    # A separate, credential-free client. Never follow a redirect or fetch a model-supplied URL.
    with httpx.Client(headers={"User-Agent": AGENT}, timeout=10, follow_redirects=False) as client:
        try:
            data = read(client, "https://en.wikipedia.org/w/api.php?" + urlencode(params),
                        512 * 1024, {"application/json"})
            pages = json.loads(data).get("query", {}).get("pages", {})
        except (httpx.HTTPError, ValueError):
            return "Reference search unavailable. Continue from the studio sheet."
        for page in sorted(pages.values(), key=lambda p: p["index"]):
            pieces.append(dict(type="input_text", text=(
                f"Wikipedia: {page['title']} https://en.wikipedia.org/?curid={page['pageid']}\n"
                f"{page.get('extract', '')[:500]}")))
            if url := page.get("thumbnail", {}).get("source"):
                try:
                    pieces.append(thumbnail(client, url))
                except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
                    continue
    return pieces or "No references found."
