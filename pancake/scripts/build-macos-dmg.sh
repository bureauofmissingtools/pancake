#!/usr/bin/env bash
# Build the Finder image and copy the app out of the verified read-only mount.
set -euo pipefail

app=${1:?Specify the staged app bundle}
package=${2:?Specify the output disk image}
installed=${3:?Specify the test installation path}
assets="$PWD/scripts/macos-dmg"
shortcut="Privacy & Security.inetloc"

python -B -m dmgbuild -s scripts/macos-dmg-settings.py -D "app=$app" \
    -D "assets=$assets" "Pancake Stacker" "$package"
hdiutil verify "$package"

mounted=$(mktemp -d "${RUNNER_TEMP:-$TMPDIR}/pancake-dmg.XXXXXX")
hdiutil attach -readonly -nobrowse -mountpoint "$mounted" "$package"
trap 'hdiutil detach "$mounted"' EXIT
visible=("$mounted"/*)
test "${#visible[@]}" -eq 3
test "$(readlink "$mounted/Applications")" = /Applications
test -s "$mounted/.background.tiff"
cmp "$assets/$shortcut" "$mounted/$shortcut"
plutil -lint "$mounted/$shortcut"

python -B - "$mounted/.DS_Store" "$app" "$assets" <<'PY'
import runpy
import sys
from ds_store import DSStore

store, app, assets = sys.argv[1:]
settings = runpy.run_path("scripts/macos-dmg-settings.py",
                          init_globals={"defines": {"app": app, "assets": assets}})
with DSStore.open(store, "r") as layout:
    (x, y), (width, height) = settings["window_rect"]
    bounds = f"{{{{{x}, {y}}}, {{{width}, {height}}}}}"
    if layout["."]["bwsp"]["WindowBounds"] != bounds:
        raise SystemExit("Incorrect initial Finder window size")
    if not layout["."]["icvp"].get("backgroundImageAlias"):
        raise SystemExit("Missing first-launch illustration")
    for name, position in settings["icon_locations"].items():
        if layout[name]["Iloc"] != position:
            raise SystemExit(f"Incorrect Finder position for {name}")
PY

ditto "$mounted/${app##*/}" "$installed"
