"""Finder layout for the drag-to-Applications disk image and its Settings shortcut."""

from pathlib import Path

# dmgbuild supplies defines from its -D arguments.
app = Path(defines["app"])
assets = Path(defines["assets"])
shortcut = assets / "Privacy & Security.inetloc"
files = [str(app), str(shortcut)]
symlinks = {"Applications": "/Applications"}
hide_extensions = [shortcut.name]
format = "UDZO"

background = str(assets / "first-launch.png")
window_rect = ((100, 100), (800, 540))
default_view = "icon-view"
show_sidebar = False
show_toolbar = False
show_status_bar = False
show_pathbar = False
show_tab_view = False
show_icon_preview = False
icon_locations = {app.name: (200, 114), "Applications": (600, 114), shortcut.name: (132, 400)}
icon_size = 88
text_size = 14
