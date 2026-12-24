"""Time the packaged Wasm preview worker locally in headless Chrome."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# Use browser File objects and the same transferable messages as the Slint host.
BENCH = """
async input => {
    const worker = new Worker("/worker.js?sources");
    const rows = [];
    let id = 0;
    try {
        for (const file of input.files) {
            for (let run = 0; run < 6; run++) {
                for (const type of ["preview", "thumbnail"]) {
                    const start = performance.now();
                    const reply = await new Promise((resolve, reject) => {
                        worker.onmessage = ({data}) => {
                            if (data.type !== type || data.id !== id)
                                reject(Error(data.message || data.type));
                            else resolve(data);
                        };
                        worker.onerror = e => reject(Error(e.message));
                        worker.postMessage({type, id: ++id, file, target: "source",
                                            viewport: [1920, 1080]});
                    });
                    const elapsed = performance.now() - start;
                    if (reply.bytes.length !== reply.previewWidth * reply.previewHeight * 4)
                        throw Error("Invalid raster size");
                    rows.push([type, run, reply.previewWidth, reply.previewHeight, elapsed]);
                }
            }
        }
    } finally {
        worker.terminate();
    }
    return rows;
}
"""


def measure(files):
    (runtime,) = Path("target/web/runtime").iterdir()

    def serve(route):
        url = route.request.url
        if url == "http://localhost/":
            route.fulfill(content_type="text/html", body="<input type=file multiple>")
        elif url == "http://localhost/worker.js?sources":
            route.fulfill(content_type="text/javascript", path=runtime / "worker.js")
        elif url == "http://localhost/engine_bg.wasm":
            route.fulfill(
                content_type="application/wasm", path=runtime / "engine_bg.wasm"
            )
        else:
            route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.context.route("**/*", serve)
        page.goto("http://localhost/")
        inputs = page.locator("input")
        inputs.set_input_files(files)
        rows = inputs.evaluate(BENCH)
        for path, batch in zip(files, range(0, len(rows), 12), strict=True):
            for row in rows[batch : batch + 12]:
                print(path, *row, sep=",")
        browser.close()


if __name__ == "__main__":
    measure(sys.argv[1:])
