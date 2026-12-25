# Pancake UI responsiveness experiments

See the [audit and recommendations](audit.md) for results at `f90a7a70` and the [follow-up measurements](results.md) for the new viewer. These probes exercise the release application and public preview functions without adding instrumentation to the product.

## Reproduce on Linux

Run from `pancake/` inside the repository. Use the pinned Rust toolchain and the [desktop and browser build prerequisites](../../../pancake/DEVELOPING.md). Install Xvfb, xauth and Google Chrome. The scripts assume Python 3.13 and an otherwise quiet machine. Keep generated files under the ignored `artifacts/` directory. The complete fixture matrix needs about 4 GiB, separate from Cargo.

```bash
set -e
r=../research/experiments/ui-responsiveness
mkdir -p ../artifacts
d=$(mktemp -d ../artifacts/ui-audit.XXXXXXXX)
uv venv --python 3.13 "$d/env"
py="$d/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 pillow==13.0.0 python-xlib==0.33 inotify-simple==2.0.1 playwright==1.66.1
"$py" "$r/build-stages.py" "$d/stages"
bash scripts/build-web.sh
"$py" "$r/fixtures.py" "$d/large" 6000 4000 jpg
"$py" "$r/fixtures.py" "$d/portrait" 4000 6000 jpg
"$py" "$r/fixtures.py" "$d/tagged" 6000 4000 tagged
"$py" "$r/fixtures.py" "$d/tiff" 6000 4000 tif
"$py" "$r/fixtures.py" "$d/small" 1200 800 jpg
for count in 100 500 1000 4096; do
    "$py" "$r/fixtures.py" "$d/n$count" 1200 800 jpg --count "$count"
done
```

### Desktop

Use a private virtual display for every process. The probe sends XTest input to that display. It uses a temporary application profile, focuses the viewer, waits for the initial photograph and the first nine complete tiles, then allows 1.5 s for other work before each phase. Inputs after the first step are scheduled from the phase start, independently of completions. File opens arrive through inotify. XDamage notifications trigger reads of the center marker and tile markers. The probe checks the final marker before proceeding. A changed layout, color pipeline or display configuration may require recalibrating coordinates or tolerances in `scrub.py`.

```bash
run_trace() {
    xvfb-run -a -s '-screen 0 2560x1600x24' "$py" "$r/scrub.py" "$d/$1" "$2" "$3" \
        --scale "$4" --original-display "${DISPLAY-}" > "$d/$1-$2-$3-$4-$5.json"
}
for mode in key mouse; do
    for n in 1 2 3 4; do run_trace large "$mode" 33 1 "$n"; done
    for ms in 100 250; do run_trace large "$mode" "$ms" 1 1; done
    run_trace large "$mode" 33 2 1
    for stack in small portrait tagged tiff n100 n500 n1000 n4096; do
        run_trace "$stack" "$mode" 33 1 1
    done
    run_trace n4096 "$mode" 33 1 2
    run_trace n1000 "$mode" 17 1 1
done
"$py" "$r/summarize.py" "$d"/*.json > "$d/summary.csv"
```

Each JSON event holds elapsed milliseconds, kind and value. Frame indices start at zero. `input` is a requested position, `paint` a marker change and `tile` the first match for each tile. A null paint means no recognized frame. `open` records file access, including speculative work. It cannot identify a particular thread or count decodes reliably.

The CSV counts fresh matching transitions before the next input and the subset within 16.67 ms. Both counts exclude the last step, whose settle time is separate. A held marker means the final destination was already showing and no new transition was observed. The largest gap includes the wait from first input to first visible transition. Use monotone sweeps for latency. A repeated destination in the alternating phase cannot identify which request produced a paint.

### Stage measurements

```bash
frames=("$d"/{large,portrait,tagged,small}/00.jpg "$d/tiff/00.tif")
"$d/stages" "${frames[@]}" > "$d/native.csv"
"$py" "$r/worker.py" "${frames[@]}" > "$d/browser.csv"
```

The native probe links against the release GUI build's core library. To repeat the audit on `f90a7a70`, copy the probes to that checkout and pass `--baseline` to `build-stages.py`. The baseline used `Raster::source` for a viewer miss and full float decoding for a tile. The new probe calls `Source::open` independently for each stage so a shared tile and viewer decode in the running app can cost less than the sum. It emits file, stage, width, height and microseconds. The `fit` comparison supplies the photograph's physical bounds for these 3:2 and 2:3 fixtures. It only times sampling an already decoded image. The browser probe runs the packaged source worker in headless Chrome with requests fulfilled locally, and emits file, stage, zero-based run, width, height and milliseconds. For each file and stage discard the first of six trials and take the median of the other five. Neither probe measures presentation latency.

### Freshly opened stacks

The [cold measurements](cold.md) start the first input immediately after the first photograph appears. Use the same fixtures and Python environment above. Build each revision separately and pass its release binary to the same probe. Each launch uses a fresh application cache. The OS can still cache file data.

```bash
cargo build --locked --release -p pancake-gui
binary=target/release/pancake-gui
out=$(mktemp -d ../artifacts/cold.XXXXXXXX)
cold_trace() {
    xvfb-run -a -s '-screen 0 2560x1600x24' "$py" "$r/scrub.py" "$d/$1" "$2" "$3" \
        --cold --scale "$4" --binary "$binary" --original-display "${DISPLAY-}" > "$out/$1-$2-$3-$4-$5.json"
}
for n in {1..10}; do
    for mode in key mouse; do cold_trace large "$mode" 33 1 "$n"; done
done
for mode in key mouse; do
    for n in 1 2 3; do
        for stack in portrait tiff tagged small n4096; do cold_trace "$stack" "$mode" 33 1 "$n"; done
        cold_trace large "$mode" 33 2 "$n"
        cold_trace large "$mode" 17 1 "$n"
        cold_trace large "$mode" 100 1 "$n"
    done
done
"$py" "$r/summarize.py" "$out"/*.json > "$out/summary.csv"
bash scripts/build-web.sh
"$py" "$r/cold_worker.py" target/web/runtime/* "$d/large" 5 > "$out/worker.csv"
```

To record process memory on Linux, add `--rss` to a desktop invocation. Its final `rss` event contains the peak resident size in KiB for the GUI child.

The browser probe serves the built worker and Wasm on loopback. After the worker reports its version, it requests the first fitted image, eight neighbors and nine thumbnails. Each run starts a fresh worker. IDs 0–8 are fitted images and 100–108 are thumbnails. The probe verifies each RGBA buffer and its dimensions. It measures worker replies, excluding Slint and presentation.

To include GPU initialization and the normal desktop renderer, add `--default-renderer` to the cold command. This removes the forced Slint backend from the child environment. Keep those traces in a separate output directory. Use four launches per method at 33 ms and 1×, then three each at 17 ms and 1× and at 33 ms and 2×. Record the GPU, display server and driver environment when comparing machines.

### Default desktop presentation at 60 Hz

Use the [2× measurements](hidpi.md) to distinguish a direct GPU display from a shared-memory X server. The `60hz` interval uses 1/60 s deadlines. The probe sends input over a separate X connection so a slow pixel read cannot postpone the next scheduled input. It subscribes to damage on the mapped application window and samples that window. Run both binaries with the same version of the probe.

For the GPU run use a private, hardware-accelerated 2560×1600 compositor at 60 Hz. The example below assumes an isolated Sway session with one headless output, GLES2 rendering on the intended GPU, and Xwayland disabled in its configuration. Point `private_socket` to that session's Wayland socket. Use an unused X display number. Check the session's output mode with `swaymsg -t get_outputs` and verify direct rendering, DRI3 and the expected hardware adapter with `xdpyinfo` and `glxinfo -B` on a test Xwayland instance. Keep the interactive desktop separate from all injected input.

```bash
binary=target/release/pancake-gui
out=$(mktemp -d ../artifacts/hidpi.XXXXXXXX)
auth=$(mktemp)
xauth -f "$auth" add :483 . "$(mcookie)"
for n in {1..10}; do
    for mode in key mouse; do
        args=("$r/scrub.py" "$d/large" "$mode" 60hz --cold --scale 2 --default-renderer
              --rss --binary "$binary" --original-display "${DISPLAY-}")
        WAYLAND_DISPLAY="$private_socket" XAUTHORITY="$auth" \
            xinit "$(realpath -s "$py")" "${args[@]}" -- /usr/bin/Xwayland :483 \
            -nolisten tcp -auth "$auth" -noreset -geometry 2560x1600 > "$out/gpu-$mode-$n.json"
        xvfb-run -a -s '-screen 0 2560x1600x24' "$py" "${args[@]}" > "$out/shm-$mode-$n.json"
    done
done
rm "$auth"
"$py" "$r/summarize.py" "$out"/*.json > "$out/summary.csv"
```

Omit `--cold` for the alternating, forward and reverse control. Keep each build and control in its own output directory. The Xvfb half also works independently without a Wayland compositor. The `--default-renderer` flag applies to both displays. The application decides which renderer to use.
