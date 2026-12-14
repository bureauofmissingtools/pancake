// Only camera changes extend the gesture. Page arrivals, sort completions
// and the final high-resolution draw also request frames while stationary.
export class MotionQuality {
  constructor(invalidate) {
    this.invalidate = invalidate;
    this.level = 0;
  }

  update(view, now) {
    const previous = this.previous;
    this.previous = view;
    if (previous && (view.fov !== previous.fov ||
        view.position.some((x, i) => x !== previous.position[i]) ||
        view.quaternion.some((x, i) => x !== previous.quaternion[i]))) {
      if (this.settle) {
        clearTimeout(this.settle);
        // Allow time for the LoD change to take effect, then reduce work
        // if sustained motion misses a 60 Hz frame budget. Ignore pauses.
        const dt = now - this.lastMove;
        if (dt > 0 && dt < 70 && now - this.started > 180) {
          this.slow = Math.max(0, this.slow + (dt > 19 ? 2 : -1));
          if (this.slow >= 8 && this.level < 2) {
            this.level++;
            this.started = now;
            this.slow = 0;
          }
        }
      } else {
        this.started = now;
        this.slow = 0;
      }
      this.lastMove = now;
      this.settle = setTimeout(() => {
        this.settle = undefined;
        this.level = 0;
        this.invalidate();
      }, 160);
    }
    if (!this.settle) return { size: view.size, budget: undefined };
    const [width, height] = view.size;
    const fraction = .65 ** this.level;
    const scale = Math.min(1, Math.sqrt(1100000 * fraction / (width * height)));
    return {
      size: [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))],
      budget: Math.round(300000 * fraction),
    };
  }

  reset() {
    clearTimeout(this.settle);
    this.previous = undefined;
    this.settle = undefined;
    this.level = 0;
  }
}
