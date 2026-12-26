"""Optional host-mediated study material. No general URL or file download tool."""

import base64
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
import json
from urllib.parse import urlencode, urlsplit

from PIL import Image

AGENT = "Stackroom/1.0 (https://github.com/bureauofmissingtools/pancake)"


def read(url, limit, types, hosts):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in hosts:
        raise ValueError("Unsupported reference host")
    # Never forward the SDK credentials or follow a redirect to another host.
    connection = HTTPSConnection(parsed.netloc, timeout=10)
    try:
        connection.request("GET", parsed.path + ("?" + parsed.query if parsed.query else ""),
                           headers={"User-Agent": AGENT})
        with connection.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() not in types:
                raise ValueError("Unexpected reference response")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Oversized reference")
            return data
    finally:
        connection.close()


def thumbnail(url):
    raw = read(url, 4 * 1024**2, {"image/jpeg", "image/png"},
               {"upload.wikimedia.org", "thumb.wikimedia.org"})
    with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as image:
        if image.width * image.height > 8_000_000:
            raise ValueError("Oversized thumbnail")
        image.thumbnail((896, 896))
        out = BytesIO()
        image.convert("RGB").save(out, "JPEG", quality=90)
    return dict(type="input_image", image_url="data:image/jpeg;base64," +
                base64.b64encode(out.getvalue()).decode("ascii"))


def search(query):
    params = dict(action="query", format="json", generator="search", gsrsearch=query[:200],
                  gsrlimit=4, prop="pageimages|extracts", exintro=1, explaintext=1, exchars=450,
                  exlimit=4, pithumbsize=800)
    pieces = []
    try:
        data = read("https://en.wikipedia.org/w/api.php?" + urlencode(params),
                    512 * 1024, {"application/json"}, {"en.wikipedia.org"})
        pages = json.loads(data).get("query", {}).get("pages", {})
    except (HTTPException, OSError, ValueError):
        return "Reference search unavailable. Continue from the studio sheet."
    for page in sorted(pages.values(), key=lambda p: p["index"]):
        pieces.append(dict(type="input_text", text=(
            f"Wikipedia: {page['title']} https://en.wikipedia.org/?curid={page['pageid']}\n"
            f"{page.get('extract', '')[:500]}")))
        if url := page.get("thumbnail", {}).get("source"):
            try:
                pieces.append(thumbnail(url))
            except (HTTPException, OSError, ValueError, Image.DecompressionBombError):
                continue
    return pieces or "No references found."
