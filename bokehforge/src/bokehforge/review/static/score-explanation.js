const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
const points = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function damage(value) {
  return value > 0 && value < 0.0001 ? value.toExponential(1) : number.format(value);
}

function familyRow([id, family]) {
  const row = element("details", undefined, "damage-family");
  row.dataset.viewDetail = "family:" + id;
  const summary = element("summary");
  const values = [
    [family.label, ""],
    [damage(family.burden), "Observed damage"],
    [percent.format(family.weight), "Weight"],
    [damage(family.weighted_damage), "Contribution"],
  ];
  for (const [value, label] of values) {
    const cell = element("span", value);
    if (label) cell.setAttribute("aria-label", label + " " + value);
    summary.append(cell);
  }
  const pool = element("dl", undefined, "damage-pool");
  for (const component of Object.values(family.pool)) {
    const line = element("div");
    line.append(element("dt", component.label),
      element("dd", damage(component.value) + " × " + percent.format(component.weight) +
        " = " + damage(component.contribution)));
    pool.append(line);
  }
  row.append(summary, element("p", family.description), pool);
  return row;
}

export function scoreExplanationKey(context) {
  const { params, benchmark } = context ?? {};
  const explanation = benchmark?.explanation;
  return explanation && params?.rev && params.rev === benchmark.artifact_revision
    ? JSON.stringify([params.run, params.scene, params.stacker, params.rev, explanation.reference_id,
      benchmark.profile, benchmark.inspection_map_sha256]) : "";
}

export class ScoreExplanation {
  constructor(root, viewChanged) {
    this.root = root;
    root.append(document.querySelector("#score-explanation-template").content.cloneNode(true));
    this.key = "";
    this.expanded = new Set();
    root.addEventListener("toggle", ({ target }) => {
      if (!(target instanceof HTMLDetailsElement) || !root.contains(target)) return;
      const id = target.dataset.viewDetail;
      if (!id || this.expanded.has(id) === target.open) return;
      if (target.open) this.expanded.add(id);
      else this.expanded.delete(id);
      viewChanged();
    }, true);
  }

  expandedDetails() {
    return [...this.expanded].sort();
  }

  setExpandedDetails(ids) {
    this.expanded = new Set(ids);
    this.applyExpandedDetails();
  }

  applyExpandedDetails() {
    for (const panel of this.root.querySelectorAll("details[data-view-detail]")) {
      panel.open = this.expanded.has(panel.dataset.viewDetail);
    }
  }

  update(context) {
    const key = scoreExplanationKey(context);
    if (key === this.key) return;
    this.key = key;
    this.root.hidden = !key;
    if (key) {
      const { explanation, alignment } = context.benchmark;
      this.showSummary(explanation, explanation.placements[0], alignment);
    }
  }

  showSummary(explanation, placement, alignment) {
    const comparison = placement?.comparison;
    const families = Object.entries(comparison?.families ?? {});
    const summary = this.root.querySelector("[data-alignment-summary]");
    if (!placement) {
      summary.textContent = "The scorer could not place the delivery on the reference.";
    } else {
      const alternatives = explanation.placements.length;
      const coverage = "Reference area " + percent.format(placement.geometric_coverage);
      const resolution = "resolution cap " + percent.format(placement.resolution_cap);
      const quality = "overlap quality " + points.format(placement.overlap_score);
      const confidence = "match confidence " + percent.format(explanation.confidence);
      summary.textContent = [coverage, resolution, quality, confidence].join(" · ") +
        (alternatives > 1 ? " · Showing the leading of " + alternatives + " placements" : "") +
        (explanation.alignment_status === "uncertain" ? " · Native placement inferred from limited detail" : "");
    }
    this.root.querySelector("[data-alignment-details]").hidden = !alignment;
    this.root.querySelector("[data-alignment-evidence]").textContent = JSON.stringify(alignment, null, 2) ?? "";
    for (const id of ["columns", "method", "curve"]) {
      this.root.querySelector("[data-damage-" + id + "]").hidden = !comparison;
    }
    this.root.querySelector("[data-damage-curve]").textContent = comparison
      ? "Weighted damage " + damage(comparison.weighted_damage) +
        " · Overlap quality = 100 × exp(−" + number.format(explanation.damage_scale) + " × weighted damage)" +
        (comparison.inspection_mix == null ? "" : " · Inspection mix " + percent.format(comparison.inspection_mix))
      : "";
    this.root.querySelector("[data-damage-families]").replaceChildren(...families.map(familyRow));
    this.applyExpandedDetails();
  }

}
