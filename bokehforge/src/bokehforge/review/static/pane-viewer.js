function clampCenter(value, ratio) {
  const edge = Math.min(0.5, ratio / 2);
  return Math.min(1 - edge, Math.max(edge, value));
}

// Store the center in image coordinates so the same patch stays in view
// across resizes, preview upgrades and frame changes. Null means fit.
export class PaneViewer {
  constructor(viewport, changed, requestNative) {
    this.viewport = viewport;
    this.center = null;
    this.changed = changed;
    this.requestNative = requestNative;
    new ResizeObserver(() => this.paint()).observe(viewport);

    viewport.addEventListener("click", event => {
      const button = event.target.closest(".pane-image-button");
      if (!button || button.ariaDisabled === "true" || (event.detail && this.dragged)) return;
      if (this.center) {
        this.center = null;
      } else {
        const { left, top, width, height } = button.querySelector("img").getBoundingClientRect();
        const u = event.detail ? (event.clientX - left) / width : 0.5;
        const v = event.detail ? (event.clientY - top) / height : 0.5;
        // At 2x the clicked point stays under the pointer.
        this.center = { u: (u + 0.5) / 2, v: (v + 0.5) / 2 };
      }
      this.commit(button);
    });

    viewport.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.button !== 0) return;
      this.dragged = false;
      const button = event.target.closest(".pane-image-button");
      if (!button || !this.center || button.ariaDisabled === "true") return;
      button.setPointerCapture(event.pointerId);
      const bounds = button.querySelector("img").getBoundingClientRect();
      this.pan = { button, id: event.pointerId, x: event.clientX, y: event.clientY, bounds };
    });
    viewport.addEventListener("pointermove", event => {
      if (event.pointerId !== this.pan?.id) return;
      const { button, x, y, bounds } = this.pan;
      const dx = event.clientX - x, dy = event.clientY - y;
      if (!this.dragged && Math.hypot(dx, dy) < 4) return;
      this.dragged = true;
      button.classList.add("dragging");
      this.move(button, bounds, dx, dy);
    });
    viewport.addEventListener("lostpointercapture", event => {
      if (event.pointerId !== this.pan?.id) return;
      this.pan.button.classList.remove("dragging");
      this.pan = null;
      if (this.dragged) this.changed();
    });
    viewport.addEventListener("keydown", event => {
      const button = event.target.closest(".pane-image-button");
      if (!button || !this.center || button.ariaDisabled === "true" ||
          !event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return;
      const delta = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[event.key];
      if (!delta) return;
      event.preventDefault();
      this.move(button, button.querySelector("img").getBoundingClientRect(), ...delta);
    });
  }

  move(button, bounds, dx, dy) {
    const rect = button.getBoundingClientRect();
    this.center = {
      u: (rect.left + rect.width / 2 - bounds.left - dx) / bounds.width,
      v: (rect.top + rect.height / 2 - bounds.top - dy) / bounds.height,
    };
    this.commit(button);
  }

  commit(button) {
    this.center = this.layout(button);
    this.paint(button);
    this.changed(this.pan ? "continuous" : "replace");
  }

  paint(except) {
    for (const host of this.viewport.querySelectorAll(".pane-image-button, .panel-hover")) {
      if (host !== except) this.layout(host);
    }
  }

  layout(host) {
    const image = host.querySelector("img");
    if (!image?.naturalWidth) return null;
    const { width, height } = host.getBoundingClientRect();
    if (!width || !height) return this.center;
    const zoomed = Boolean(this.center);
    const scale = Math.min(width / image.naturalWidth, height / image.naturalHeight) * (zoomed ? 2 : 1);
    const w = image.naturalWidth * scale, h = image.naturalHeight * scale;
    const u = clampCenter(this.center?.u ?? 0.5, width / w);
    const v = clampCenter(this.center?.v ?? 0.5, height / h);
    // The image and its heatmap share exactly the same rectangle.
    host.style.setProperty("--image-width", w + "px");
    host.style.setProperty("--image-height", h + "px");
    host.style.setProperty("--image-left", width / 2 - u * w + "px");
    host.style.setProperty("--image-top", height / 2 - v * h + "px");
    if (host instanceof HTMLButtonElement) {
      const entering = zoomed && host.ariaPressed !== "true";
      host.setAttribute("aria-pressed", String(zoomed));
      host.setAttribute("aria-label", "Zoom " + image.alt);
      if (zoomed) this.requestNative(host.parentElement, entering);
      host.title = zoomed ? host.dataset.previewOnly || "Drag or use Shift + arrows to pan. Click to fit."
        : "Click to zoom in";
    }
    return zoomed ? { u, v } : null;
  }
}
