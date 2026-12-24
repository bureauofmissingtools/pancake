"""Time the first browser preview band including thumbnail contention."""

import csv
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

BENCH = """
async input => {
    const worker = new Worker("/worker.js");
    try {
        return await new Promise((resolve, reject) => {
            const files = [...input.files];
            const previews = files.map((file, id) =>
                ({type: "preview", id, sourceId: id, file, viewport: [913, 480]}));
            const seen = new Map();
            let start;
            worker.onerror = e => reject(Error(e.message));
            worker.onmessage = ({data}) => {
                if (data.type === "version") {
                    start = performance.now();
                    worker.postMessage({...previews[0], target: "source"});
                    worker.postMessage({type:"warm-previews", requests:previews.slice(1)});
                    files.forEach((file, id) =>
                        worker.postMessage({type:"thumbnail", id:100+id, sourceId:id, file}));
                } else if (data.type.endsWith("-error")) {
                    reject(Error(data.message));
                } else if (data.bytes) {
                    const [w, h] = data.type === "preview" ? [720, 480] : [158, 106];
                    if (data.previewWidth !== w || data.previewHeight !== h
                        || data.bytes.length !== w * data.previewHeight * 4)
                        reject(Error("Wrong display raster"));
                    seen.set(data.id, [data.id, performance.now()-start]);
                    if (seen.size === 18) resolve([...seen.values()]);
                }
            };
        });
    } finally {
        worker.terminate();
    }
}
"""


def measure(runtime, directory, runs):
    class Runtime(BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.split("?")[0]
            if name == "/":
                content = b"<input type=file multiple>"
                mime = "text/html"
            elif name == "/worker.js":
                content = (runtime / "worker.js").read_bytes()
                mime = "text/javascript"
            elif name == "/engine_bg.wasm":
                content = (runtime / "engine_bg.wasm").read_bytes()
                mime = "application/wasm"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Runtime) as server,
        sync_playwright() as playwright,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        inputs = page.locator("input")
        inputs.set_input_files(sorted(directory.glob("*.jpg"))[:9])
        output = csv.writer(sys.stdout)
        output.writerow(["run", "id", "ms"])
        for run in range(runs):
            for index, elapsed in inputs.evaluate(BENCH, timeout=30000):
                output.writerow([run, index, elapsed])
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    measure(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
