"""Measure native input to visible frame on a private 2560x1600 X display."""

import json
import os
import resource
import select
import subprocess
import tempfile
import time
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fixtures import marker
from inotify_simple import INotify, flags
from Xlib import XK, X, display
from Xlib.ext import damage, xtest


def identify(data):
    blue, green, red = data[:3]
    for index in range(12):
        if max(abs(x - y) for x, y in zip((red, green, blue), marker(index))) <= 4:
            return index
    return None


class Trace:
    """Record X server repaints and file opens, blocking until an event or input deadline."""

    def __init__(self, directory, scale):
        self.scale = scale
        self.d = display.Display()
        self.sender = display.Display()
        self.root = self.d.screen().root
        self.d.damage_query_version()
        self.damage_event = self.d.query_extension("DAMAGE").first_event
        self.damage = None
        self.root.change_attributes(event_mask=X.SubstructureNotifyMask)
        self.d.sync()
        self.watch = INotify()
        self.watch.add_watch(directory, flags.OPEN)
        self.events = []
        self.window = None
        self.frame = None
        self.tiles = set()
        # A reused private display may still point at the preceding hover target.
        self.move(450, 320)
        self.sender.sync()
        self.start = time.perf_counter()

    def log(self, kind, index):
        now = round(1000 * (time.perf_counter() - self.start), 3)
        self.events.append([now, kind, index])

    def paint(self):
        s = self.scale
        data = self.window.get_image(450 * s, 320 * s, 1, 1, X.ZPixmap, 0xFFFFFFFF).data
        frame = identify(data)
        if frame != self.frame:
            self.log("paint", frame)
            self.frame = frame
        if len(self.tiles) < 9:
            strip = self.window.get_image(
                183 * s, 653 * s, 873 * s, 1, X.ZPixmap, 0xFFFFFFFF
            ).data
            for index in range(9):
                offset = 4 * 109 * index * s
                if (
                    index not in self.tiles
                    and identify(strip[offset : offset + 4]) == index
                ):
                    self.tiles.add(index)
                    self.log("tile", index)

    def listen(self, deadline, ready=None):
        while True:
            if ready and ready():
                return
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                if ready:
                    raise RuntimeError(
                        f"Missing paint or unexpected layout: {self.events}"
                    )
                return
            if not self.d.pending_events():
                inputs, _, _ = select.select([self.d, self.watch], [], [], remaining)
                if self.watch in inputs:
                    for event in self.watch.read():
                        if event.name:
                            self.log("open", event.name)
                if self.d not in inputs:
                    continue
            event = self.d.next_event()
            if event.type == X.MapNotify:
                geo = event.window.get_geometry()
                if geo.width > 500 and self.window is None:
                    self.log("map", [geo.width, geo.height])
                    event.window.set_input_focus(X.RevertToParent, X.CurrentTime)
                    self.d.flush()
                    self.window = event.window
                    self.damage = self.window.damage_create(damage.DamageReportNonEmpty)
                    self.d.flush()
            elif event.type == self.damage_event:
                self.d.damage_subtract(self.damage)
                self.d.flush()
                self.paint()

    def move(self, x, y):
        xtest.fake_input(
            self.sender, X.MotionNotify, x=x * self.scale, y=y * self.scale
        )
        self.sender.flush()

    def key(self, direction):
        code = self.sender.keysym_to_keycode(XK.string_to_keysym(direction))
        xtest.fake_input(self.sender, X.KeyPress, code)
        xtest.fake_input(self.sender, X.KeyRelease, code)
        self.sender.flush()

    def send(self, mode, interval, indices, last):
        # Keep XGetImage stalls off the input clock. One deadline per input.
        start = time.perf_counter()
        for step, index in enumerate(indices):
            remaining = start + step * interval / 1000 - time.perf_counter()
            if remaining > 0:
                time.sleep(remaining)
            self.log("input", index)
            if mode == "key":
                self.key("Right" if index > last else "Left")
            else:
                self.move(183 + 109 * index, 653)
            last = index
        return last

    def run(self, mode, interval, cold, executor):
        self.listen(
            self.start + 30, lambda: self.frame == 0 and (cold or len(self.tiles) == 9)
        )
        self.move(450, 320)
        xtest.fake_input(self.sender, X.ButtonPress, 1)
        xtest.fake_input(self.sender, X.ButtonRelease, 1)
        self.sender.flush()
        last = 0
        phases = [
            ("adjacent", [1, 0] * 5),
            ("forward", range(1, 9)),
            ("reverse", range(7, -1, -1)),
        ]
        if cold:
            phases = [("forward", range(1, 9))]
        else:
            self.listen(time.perf_counter() + 1.5)
        for label, indices in phases:
            self.log("phase", label)
            start = time.perf_counter()
            task = executor.submit(self.send, mode, interval, indices, last)
            self.listen(start + (len(indices) - 1) * interval / 1000)
            last = task.result()
            self.listen(time.perf_counter() + 5, lambda goal=last: self.frame == goal)
            if not cold:
                self.listen(time.perf_counter() + 1.5)
        self.log("phase", "end")
        if cold:
            self.listen(self.start + 30, lambda: len(self.tiles) == 9)
        return sorted(self.events, key=lambda event: event[0])


def measure(args):
    files = sorted(args.directory.resolve().glob("*"))
    if len(files) < 12 or os.environ.get("DISPLAY") == args.original_display:
        raise ValueError("Use the generated stack and a dedicated X display.")
    with tempfile.TemporaryDirectory() as home:
        env = dict(
            os.environ,
            HOME=home,
            XDG_CONFIG_HOME=home,
            XDG_DATA_HOME=home,
            XDG_CACHE_HOME=home,
            SLINT_BACKEND="winit-software",
            SLINT_SCALE_FACTOR=str(args.scale),
        )
        if args.default_renderer:
            env.pop("SLINT_BACKEND")
        env.pop("WAYLAND_DISPLAY", None)
        trace = Trace(args.directory, args.scale)
        with (
            ThreadPoolExecutor(max_workers=1) as executor,
            subprocess.Popen([args.binary, *files], env=env) as app,
        ):
            try:
                return trace.run(
                    args.mode,
                    1000 / 60 if args.interval == "60hz" else int(args.interval),
                    args.cold,
                    executor,
                )
            finally:
                app.terminate()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("mode", choices=["key", "mouse"])
    parser.add_argument("interval", choices=["60hz", "17", "33", "50", "100", "250"])
    parser.add_argument("--scale", type=int, default=1, choices=[1, 2])
    parser.add_argument(
        "--cold",
        action="store_true",
        help="Sweep immediately after the first photograph paints.",
    )
    parser.add_argument(
        "--rss",
        action="store_true",
        help="Report the child peak resident size in KiB in a final rss event.",
    )
    parser.add_argument(
        "--default-renderer",
        action="store_true",
        help="Allow the GUI to select its normal rendering backend.",
    )
    parser.add_argument("--binary", default="target/release/pancake-gui")
    parser.add_argument("--original-display", required=True)
    args = parser.parse_args()
    events = measure(args)
    if args.rss:
        events.append(
            [
                events[-1][0],
                "rss",
                resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            ]
        )
    print(json.dumps(events))
