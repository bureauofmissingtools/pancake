//! Recover broad contrast from neighboring exposures that agree on the
//! pattern, even when no frame resolves a crisp edge.
//!
//! Work on one quarter of the width and height. The ordinary
//! Parfait blend supplies the fine detail, color and low-frequency tone.
//! Normalize the surface estimate before expansion and limit excess
//! grain only on changing, locally unstructured backgrounds.
//! History planes 0–1 hold the previous coefficient and detection band,
//! 2–4 the winning agreement, coefficient and cross product, and 5–7
//! the temporal minimum, maximum and peak edge (including missing data).

use super::{FocusState, ImageShape, contrast_gate, covered, elementwise, texture::tone};
use cubecl::{prelude::*, std::tensor::TensorHandle};

/// Count the eight scalar planes in both preflight and allocation.
/// Narrow images rely entirely on the full-resolution profile tests.
pub(in crate::fusion::focus) const fn elements([width, height]: [usize; 2]) -> usize {
    let (cols, rows) = (width / 4, height / 4);
    if cols < 16 || rows < 16 {
        return 0;
    }
    cols.saturating_mul(rows).saturating_mul(8)
}

/// Persistent bracket evidence costs at most two bytes per input pixel.
pub(in crate::fusion::focus) fn allocate(
    client: &Client,
    shape: ImageShape,
) -> Option<TensorHandle> {
    let count = elements([shape.width, shape.height]);
    (count != 0).then(|| TensorHandle::empty(client, [count], f32::cube_type()))
}

/// The original four full-resolution scratch tensors are free after blending.
pub(in crate::fusion::focus) fn accumulate(
    state: &FocusState,
    shape: ImageShape,
    source: &TensorHandle,
    coverage: Option<&TensorHandle>,
    first: bool,
) {
    let Some(history) = &state.surface else {
        return;
    };
    let (cols, rows) = (shape.width / 4, shape.height / 4);
    let client = &state.client;
    let (groups, dim) = elementwise(client, cols.saturating_mul(rows));
    prepare(state, shape, source, coverage);
    measure::launch(
        client,
        groups.clone(),
        dim,
        state.luma.clone().into_arg(),
        state.energy.clone().into_arg(),
        history.clone().into_arg(),
        cols,
        rows,
        u32::from(first),
    );
    choose::launch(
        client,
        groups,
        dim,
        state.luma.clone().into_arg(),
        state.partial.clone().into_arg(),
        state.energy.clone().into_arg(),
        history.clone().into_arg(),
        cols,
        rows,
        u32::from(first),
    );
}

/// Estimate only the missing contrast against the finished base. Reading
/// the output after these launches also synchronizes the correction.
pub(in crate::fusion::focus) fn restore(state: &FocusState, shape: ImageShape) {
    let Some(history) = &state.surface else {
        return;
    };
    let (cols, rows) = (shape.width / 4, shape.height / 4);
    let client = &state.client;
    let (groups, dim) = elementwise(client, cols.saturating_mul(rows));
    prepare(state, shape, &state.image, None);
    difference::launch(
        client,
        groups.clone(),
        dim,
        state.luma.clone().into_arg(),
        state.partial.clone().into_arg(),
        history.clone().into_arg(),
        state.weights.clone().into_arg(),
        cols,
        rows,
    );
    reconstruct::launch(
        client,
        groups,
        dim,
        state.weights.clone().into_arg(),
        state.luma.clone().into_arg(),
        cols,
        rows,
    );
    let (groups, dim) = elementwise(client, shape.area);
    residual::launch(
        client,
        groups.clone(),
        dim,
        state.image.clone().into_arg(),
        state.partial.clone().into_arg(),
        state.energy.clone().into_arg(),
        state.weights.clone().into_arg(),
        shape.width,
        shape.height,
    );
    balance::launch(
        client,
        groups.clone(),
        dim,
        state.partial.clone().into_arg(),
        state.energy.clone().into_arg(),
        state.weights.clone().into_arg(),
        shape.width,
        shape.height,
    );
    apply::launch(
        client,
        groups,
        dim,
        state.luma.clone().into_arg(),
        state.weights.clone().into_arg(),
        state.scores.clone().into_arg(),
        state.image.clone().into_arg(),
        shape.width,
        shape.height,
    );
}

/// Remove regional illumination from every donor before selection.
fn prepare(
    state: &FocusState,
    shape: ImageShape,
    source: &TensorHandle,
    coverage: Option<&TensorHandle>,
) {
    let (cols, rows) = (shape.width / 4, shape.height / 4);
    let client = &state.client;
    let (groups, dim) = elementwise(client, cols.saturating_mul(rows));
    reduce::launch(
        client,
        groups.clone(),
        dim,
        source.clone().into_arg(),
        state.luma.clone().into_arg(),
        coverage
            .map(|c| c.clone().binding().into_buffer_arg())
            .into(),
        shape.width,
        shape.height,
    );
    smooth::launch(
        client,
        groups.clone(),
        dim,
        state.luma.clone().into_arg(),
        state.energy.clone().into_arg(),
        cols,
        rows,
        1_u32,
    );
    smooth::launch(
        client,
        groups,
        dim,
        state.energy.clone().into_arg(),
        state.partial.clone().into_arg(),
        cols,
        rows,
        0_u32,
    );
}

/// Mean luma of each complete 4×4 block in display codes. A missing sample
/// disqualifies its cell across the whole bracket.
#[cube(launch, expand_only)]
fn reduce(
    source: &Tensor<f32>,
    cells: &mut Tensor<f32>,
    coverage: ComptimeOption<Box<[u32]>>,
    width: usize,
    height: usize,
) {
    let i = ABSOLUTE_POS;
    let cols = width / 4;
    let size = cols * (height / 4);
    if i >= size {
        terminate!();
    }
    let base = (i / cols) * 4 * width + (i % cols) * 4;
    let mut sum = 0.0_f32;
    let mut invalid = 0.0_f32;
    for y in 0_usize..4 {
        for x in 0_usize..4 {
            let p = base + y * width + x;
            if covered(&coverage, p) {
                sum += tone(source, p);
            } else {
                invalid = 1.0;
            }
        }
    }
    cells[i] = sum * (255.0_f32 / 16.0_f32);
    cells[size + i] = invalid;
}

/// Sample a neighborhood with clamped borders.
#[cube(expand_only)]
fn site(i: usize, dx: usize, dy: usize, radius: usize, cols: usize, rows: usize) -> usize {
    let x = usize::min((i % cols + dx).saturating_sub(radius), cols - 1);
    let y = usize::min((i / cols + dy).saturating_sub(radius), rows - 1);
    y * cols + x
}

/// A short binomial average minus a wider box isolates the soft band.
/// Retain the preceding band in scratch so pair selection has no races.
#[cube(launch, expand_only)]
fn measure(
    cells: &Tensor<f32>,
    bands: &mut Tensor<f32>,
    history: &mut Tensor<f32>,
    cols: usize,
    rows: usize,
    first: u32,
) {
    let i = ABSOLUTE_POS;
    let n = cols * rows;
    if i >= n {
        terminate!();
    }
    let sample = cells[i];
    let mut short = 0.0_f32;
    for y in 0_usize..3 {
        for x in 0_usize..3 {
            short +=
                cells[site(i, x, y, 1, cols, rows)] * f32::cast_from((1 + x % 2) * (1 + y % 2));
        }
    }
    short /= 16.0;
    let mut wide = 0.0_f32;
    for y in 0_usize..7 {
        for x in 0_usize..7 {
            wide += cells[site(i, 2 * x, 2 * y, 6, cols, rows)];
        }
    }
    let band = short - wide / 49.0;
    let edge = f32::max(cells[n + i] * 255.0, (short - sample).abs());
    bands[i] = band;
    if first != 0 {
        bands[n + i] = 0.0;
        history[5 * n + i] = sample;
        history[6 * n + i] = sample;
        history[7 * n + i] = edge;
    } else {
        bands[n + i] = history[n + i];
        history[5 * n + i] = f32::min(sample, history[5 * n + i]);
        history[6 * n + i] = f32::max(sample, history[6 * n + i]);
        history[7 * n + i] = f32::max(edge, history[7 * n + i]);
    }
    history[n + i] = band;
}

/// A large signed cross product requires both strength and phase agreement.
/// Pick the higher-energy observation of the best supported adjacent pair.
#[cube(launch, expand_only)]
fn choose(
    cells: &Tensor<f32>,
    low: &Tensor<f32>,
    bands: &Tensor<f32>,
    history: &mut Tensor<f32>,
    cols: usize,
    rows: usize,
    first: u32,
) {
    let i = ABSOLUTE_POS;
    let n = cols * rows;
    if i >= n {
        terminate!();
    }
    let mut power = 0.0_f32;
    let mut cross = 0.0_f32;
    let mut previous = 0.0_f32;
    let mut center_a = 0.0_f32;
    let mut center_b = 0.0_f32;
    let mut center_cross = 0.0_f32;
    for y in 0_usize..11 {
        for x in 0_usize..11 {
            let p = site(i, 2 * x, 2 * y, 10, cols, rows);
            let a = bands[p];
            let b = bands[n + p];
            power += a * a;
            cross += a * b;
            previous += b * b;
            if x >= 3 && x <= 7 && y >= 3 && y <= 7 {
                center_a += a * a;
                center_b += b * b;
                center_cross += a * b;
            }
        }
    }
    let coefficient = cells[i] - low[i];
    if first != 0 {
        history[2 * n + i] = 0.0_f32;
        history[3 * n + i] = 0.0_f32;
        history[4 * n + i] = 0.0;
    } else {
        if cross > history[4 * n + i] {
            history[3 * n + i] = if power >= previous {
                coefficient
            } else {
                history[i]
            };
            history[4 * n + i] = cross;
            // The inner patch must agree independently. A strong edge
            // near the rim cannot vouch for a moving center.
            let outer = cross * cross / (power * previous + 0.001);
            let positive = f32::max(0.0, center_cross);
            let inner = positive * positive / (center_a * center_b + 0.001);
            history[2 * n + i] =
                contrast_gate(outer, 0.78, 0.87) * contrast_gate(inner, 0.64, 0.79);
        }
    }
    history[i] = coefficient;
}

/// Guard silhouettes and incompatible poses in the complete bracket.
/// Planes 0 and 1 store the weighted contrast deficit and its weight.
/// Plane 2 stores grain eligibility. Planes 3 and 4 store a separate
/// confidence and weighted deficit for strongly attenuated highlights.
/// Plane 5 limits shadow darkening after spatial reconstruction.
#[cube(launch, expand_only)]
fn difference(
    base: &Tensor<f32>,
    low: &Tensor<f32>,
    history: &Tensor<f32>,
    delta: &mut Tensor<f32>,
    cols: usize,
    rows: usize,
) {
    let i = ABSOLUTE_POS;
    let n = cols * rows;
    if i >= n {
        terminate!();
    }
    let mut span = 0.0_f32;
    let mut edge = 0.0_f32;
    let mut texture = 0.0_f32;
    for y in 0_usize..25 {
        for x in 0_usize..25 {
            let p = site(i, x, y, 12, cols, rows);
            if x >= 10 && x <= 14 && y >= 10 && y <= 14 {
                span = f32::max(span, history[6 * n + p] - history[5 * n + p]);
            }
            // Stay one fixed distance from a contour at any angle.
            let dx = f32::cast_from(x) - 12.0;
            let dy = f32::cast_from(y) - 12.0;
            let distance = dx * dx + dy * dy;
            if distance <= 144.0 {
                edge = f32::max(edge, history[7 * n + p]);
            }
            if distance <= 16.0 {
                // Protect faint, densely textured areas that would otherwise
                // resemble a noisy flat patch in a single small window.
                let a = base[site(p, 2, 1, 1, cols, rows)] + base[site(p, 0, 1, 1, cols, rows)]
                    - 2.0 * base[p];
                let b = base[site(p, 1, 2, 1, cols, rows)] + base[site(p, 1, 0, 1, cols, rows)]
                    - 2.0 * base[p];
                texture += (1.0 - distance / 16.0) * f32::min(48.0, a * a + b * b);
            }
        }
    }
    // Do not borrow contrast on a constant backdrop. Large changes
    // suggest an occlusion. Stay clear of resolved outlines in any frame.
    let varying = contrast_gate(span * span, 0.5, 1.5);
    let stable = 1.0 - contrast_gate(span * span, 32.0, 54.0);
    let gentle = 1.0 - contrast_gate(edge * edge, 2.8, 5.0);
    let strength = history[4 * n + i] / 121.0;
    let support = contrast_gate(strength, 0.15, 0.46);
    let soft = 1.0 - contrast_gate(strength, 7.0, 9.0);
    let confidence = varying * stable * gentle * support * history[2 * n + i] * soft;
    delta[i] = f32::clamp(history[3 * n + i] - (base[i] - low[i]), -24.0, 24.0) * confidence;
    delta[n + i] = confidence;
    delta[2 * n + i] =
        (1.0 - ramp(texture / 25.0, 9.0, 22.0)) * contrast_gate(span * span, 0.05, 0.4);
    let highlight_weight = highlight(base, low, history, i, cols, rows, strength);
    let missing = history[3 * n + i] - f32::max(0.0, base[i] - low[i]);
    let available = history[6 * n + i] - base[i];
    // A dark band can come from a bright, defocused neighbor. Keep a
    // separate floor in scratch so smoothing cannot spread its undershoot.
    // The strongest negative correction is 24 codes. Allow the full
    // observed fall in shadows and release the bound as headroom grows.
    let headroom = f32::max(0.0, base[i] - 24.0);
    delta[5 * n + i] = f32::min(0.0, history[5 * n + i] - base[i]) - headroom;
    delta[3 * n + i] = highlight_weight;
    delta[4 * n + i] = highlight_weight * f32::clamp(f32::min(missing, available), 0.0, 54.0);
}

/// A soft highlight may remain visible but strongly diluted in the blend.
/// Require both the selected pair and the base to show a bright feature
/// with the same shape. Dark silhouettes cannot supply this evidence.
#[cube(expand_only)]
fn highlight(
    base: &Tensor<f32>,
    low: &Tensor<f32>,
    history: &Tensor<f32>,
    i: usize,
    cols: usize,
    rows: usize,
    strength: f32,
) -> f32 {
    let n = cols * rows;
    // Begin where the soft branch ends (9 codes RMS). The stronger
    // signal requires independent corroboration in the fused image.
    let pair = history[2 * n + i] * ramp(strength, 81.0, 196.0);
    let mut result = 0.0_f32;
    if pair > 0.0 {
        let mut donor = 0.0_f32;
        let mut current = 0.0_f32;
        let mut bright_donor = 0.0_f32;
        let mut bright_current = 0.0_f32;
        let mut cross = 0.0_f32;
        let mut edge = 0.0_f32;
        for y in 0_usize..21 {
            for x in 0_usize..21 {
                let p = site(i, x, y, 10, cols, rows);
                let ax = 1 + usize::min(x, 20 - x);
                let ay = 1 + usize::min(y, 20 - y);
                if ax >= 5 && ay >= 5 {
                    edge = f32::max(edge, history[7 * n + p]);
                }
                let tap = f32::cast_from(ax * ay) / 14641.0;
                let a = history[3 * n + p];
                let b = base[p] - low[p];
                donor += tap * a * a;
                current += tap * b * b;
                cross += tap * a * b;
                bright_donor += tap * a * f32::max(0.0, a);
                bright_current += tap * b * f32::max(0.0, b);
            }
        }
        let agreement = ramp(cross / f32::sqrt(donor * current + 0.1), 0.72, 0.82);
        let positive = ramp(bright_donor / (donor + 0.01), 0.58, 0.8)
            * ramp(bright_current / (current + 0.01), 0.5, 0.78);
        let weak = 1.0 - ramp(current / (donor + 0.01), 0.0875, 0.25);
        result = pair
            * (1.0 - ramp(edge, 6.0, 10.0))
            * agreement
            * positive
            * weak
            * ramp(bright_current, 4.0, 14.0);
    }
    result
}

/// Cubic smoothstep, with a constant extension at either end.
#[cube(expand_only)]
fn ramp(x: f32, left: f32, right: f32) -> f32 {
    let t = f32::clamp((x - left) / (right - left), 0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// Filter the numerator and its support separately. Only the low band
/// can extend across a confidence transition. Recover the shorter waves
/// where a whole neighborhood supports them.
#[cube(launch, expand_only)]
fn reconstruct(input: &Tensor<f32>, output: &mut Tensor<f32>, cols: usize, rows: usize) {
    let i = ABSOLUTE_POS;
    let n = cols * rows;
    if i >= n {
        terminate!();
    }
    let mut sum = 0.0_f32;
    let mut weight = 0.0_f32;
    let mut repeat = 0.0_f32;
    let mut amount = 0.0_f32;
    let mut count = 0.0_f32;
    for y in 0_usize..15 {
        for x in 0_usize..15 {
            let p = site(i, x, y, 7, cols, rows);
            let ax = 1 + usize::min(x, 14 - x);
            let ay = 1 + usize::min(y, 14 - y);
            let tap = f32::cast_from(ax * ay);
            let narrow = f32::cast_from(ax.saturating_sub(5) * ay.saturating_sub(5));
            repeat += f32::cast_from((ax - 1) * (ay - 1)) * input[3 * n + p];
            amount += narrow * input[4 * n + p];
            count += narrow * input[3 * n + p];
            sum += tap * input[p];
            weight += tap * input[n + p];
        }
    }
    // The radius-seven triangle sums to 64 per axis. Cap normalization
    // at 5x so isolated samples cannot fill a low-confidence region.
    let support = weight / 4096.0;
    let broad = sum / f32::max(weight, 819.2);
    // Relative to linear interpolation the cubic kernel adds 1/6 cell²
    // of variance per axis. Undo that diffusion only on supported detail.
    let mut correction = 0.0_f32;
    for k in 0_usize..2 {
        let u = site(i, 2 * k, 1, 1, cols, rows);
        let v = site(i, 1, 2 * k, 1, cols, rows);
        correction += (input[i] * input[n + u] - input[u] * input[n + i])
            + (input[i] * input[n + v] - input[v] * input[n + i]);
    }
    let local = input[i] - broad * input[n + i] + correction / 12.0;
    output[i] = f32::clamp(
        broad * ramp(support, 0.02, 0.65) + local * ramp(support, 0.58, 0.97),
        -24.0,
        24.0,
    );
    // Check support over a 13 × 13 patch, reconstruct the more localized
    // highlight over 5 × 5. Their triangle sums are 49² and 9².
    output[i] += ramp(repeat / 2401.0, 0.05, 0.45) * amount / f32::max(count, 20.25);
    output[i] = f32::max(output[i], input[5 * n + i]);
    output[n + i] = input[2 * n + i];
}

/// A sharp contour can give its frame almost all the weight out in the
/// surrounding defocus skirt. Separate the grain from the next coarser band.
#[cube(launch, expand_only)]
fn residual(
    image: &Tensor<f32>,
    fine: &mut Tensor<f32>,
    middle: &mut Tensor<f32>,
    protection: &mut Tensor<f32>,
    width: usize,
    height: usize,
) {
    let i = ABSOLUTE_POS;
    if i >= width * height {
        terminate!();
    }
    let mut small = 0.0_f32;
    let mut large = 0.0_f32;
    let mut square = 0.0_f32;
    for y in 0_usize..9 {
        for x in 0_usize..9 {
            let p = site(i, x, y, 4, width, height);
            let v = tone(image, p);
            let ax = 1 + usize::min(x, 8 - x);
            let ay = 1 + usize::min(y, 8 - y);
            let weighted = f32::cast_from(ax * ay) * v;
            large += weighted;
            square += weighted * v;
            small += f32::cast_from(ax.saturating_sub(2) * ay.saturating_sub(2)) * v;
        }
    }
    let mean = large / 625.0;
    let variance = (square / 625.0 - mean * mean) * 65025.0;
    protection[i] = ramp(variance, 16.0, 49.0);
    fine[i] = (tone(image, i) - small / 81.0) * 255.0;
    middle[i] = (small / 81.0 - large / 625.0) * 255.0;
}

/// Limit unstructured grain only. Preserve both resolved detail and
/// low-contrast texture with energy in the adjacent band.
#[cube(launch, expand_only)]
fn balance(
    fine: &Tensor<f32>,
    middle: &Tensor<f32>,
    change: &mut Tensor<f32>,
    width: usize,
    height: usize,
) {
    let i = ABSOLUTE_POS;
    if i >= width * height {
        terminate!();
    }
    let mut high = 0.0_f32;
    let mut mid = 0.0_f32;
    let mut horizontal = 0.0_f32;
    let mut vertical = 0.0_f32;
    let mut diagonal = 0.0_f32;
    let mut across = 0.0_f32;
    for y in 0_usize..11 {
        for x in 0_usize..11 {
            let p = site(i, x, y, 5, width, height);
            let tap = f32::cast_from((1 + usize::min(x, 10 - x)) * (1 + usize::min(y, 10 - y)));
            high += tap * fine[p] * fine[p];
            let a = usize::min(usize::max(p % width, 1), width - 2);
            let b = usize::min(usize::max(p / width, 1), height - 2);
            let q = b * width + a;
            horizontal += tap * fine[q - 1] * fine[q + 1];
            vertical += tap * fine[q - width] * fine[q + width];
            diagonal += tap * fine[q - width - 1] * fine[q + width + 1];
            across += tap * fine[q - width + 1] * fine[q + width - 1];
            mid += tap * middle[p] * middle[p];
        }
    }
    // Four directional correlations at a two-pixel lag keep repeating
    // stripes and oblique lines even when their RMS is below the noise.
    // The 11 × 11 triangle sums to 36².
    let grain = f32::sqrt(high / 1296.0);
    let signal = f32::sqrt(mid / 1296.0);
    let correlated = f32::max(
        f32::max(horizontal.abs(), vertical.abs()),
        f32::max(diagonal.abs(), across.abs()),
    );
    let detail = f32::max(ramp(grain, 4.5, 6.5), ramp(signal, 1.15, 2.5));
    let texture = ramp(correlated / (high + 12.96), 0.42, 0.68);
    let flat = 1.0 - ramp(signal - 0.31 * grain, 0.16, 0.61);
    // Retain a small noise floor instead of forcing a perfectly flat
    // field. The guard is read and replaced at the same site only.
    let reduce = f32::clamp((1.0 - 0.44 / f32::max(0.01, grain)) / 0.95, 0.0, 1.0);
    change[i] = -(1.0 - change[i])
        * (fine[i] + 0.20 * middle[i])
        * flat
        * (1.0 - detail)
        * (1.0 - texture)
        * reduce;
}

/// Separable triangular average on a two-cell stride. Normalize over
/// covered neighbors so a partial footprint cannot create a dark fringe.
#[cube(launch, expand_only)]
fn smooth(
    input: &Tensor<f32>,
    output: &mut Tensor<f32>,
    cols: usize,
    rows: usize,
    horizontal: u32,
) {
    let i = ABSOLUTE_POS;
    if i >= cols * rows {
        terminate!();
    }
    let mut sum = 0.0_f32;
    let mut total = 0.0_f32;
    let n = rows * cols;
    // A warped border can be dark even with no explicit coverage mask.
    // Keep the wide stencil one silhouette radius inside the frame. At
    // the boundary, limit it to the region already checked for edges.
    let distance = if horizontal != 0 {
        usize::min(i % cols, cols - 1 - i % cols)
    } else {
        usize::min(i / cols, rows - 1 - i / cols)
    };
    let radius = usize::min(32, usize::max(12, distance.saturating_sub(12)));
    for k in 0_usize..33 {
        let p = if horizontal != 0 {
            site(i, 2 * k, 32, 32, cols, rows)
        } else {
            site(i, 32, 2 * k, 32, cols, rows)
        };
        let offset = usize::max(k, 32 - k) - 16;
        let tap = (radius / 2 + 1).saturating_sub(offset);
        let weight = f32::cast_from(tap) * (1.0 - input[n + p]);
        sum += weight * input[p];
        total += weight;
    }
    output[i] = sum / f32::max(total, 1.0);
    output[n + i] = if total > 0.0 { 0.0_f32 } else { 1.0_f32 };
}

/// Cubic B-spline weight at a distance in cells.
#[cube(expand_only)]
fn spline(distance: f32) -> f32 {
    let a = f32::max(0.0, 2.0 - distance);
    let b = f32::max(0.0, 1.0 - distance);
    (a * a * a - 4.0 * b * b * b) / 6.0
}

/// Expand at cell centers without grid-aligned slope discontinuities.
/// At a gamut boundary mix toward white or black to retain the requested
/// luma without clipping or changing hue.
#[cube(launch, expand_only)]
fn apply(
    delta: &Tensor<f32>,
    noise: &Tensor<f32>,
    scores: &Tensor<f32>,
    image: &mut Tensor<f32>,
    width: usize,
    height: usize,
) {
    let i = ABSOLUTE_POS;
    if i >= width * height {
        terminate!();
    }
    if scores[i] == 0.0 {
        terminate!();
    }
    let cols = width / 4;
    let rows = height / 4;
    let x = i % width;
    let y = i / width;
    let mut change = 0.0_f32;
    let mut varying = 0.0_f32;
    let wx = (f32::cast_from((x + 2) % 4) + 0.5) * 0.25;
    let wy = (f32::cast_from((y + 2) % 4) + 0.5) * 0.25;
    for dy in 0_usize..4 {
        for dx in 0_usize..4 {
            let u = usize::min(((x + 2) / 4 + dx).saturating_sub(2), cols - 1);
            let v = usize::min(((y + 2) / 4 + dy).saturating_sub(2), rows - 1);
            let p = v * cols + u;
            let tap = spline((1.0 + wx - f32::cast_from(dx)).abs())
                * spline((1.0 + wy - f32::cast_from(dy)).abs());
            change += tap * delta[p];
            varying += tap * delta[cols * rows + p];
        }
    }
    change += varying * noise[i];
    if change != 0.0 {
        let offset = change / 255.0;
        let mut limit = 1.0_f32;
        let end = if offset > 0.0 { 1.0_f32 } else { 0.0_f32 };
        for c in 0_usize..3 {
            let value = image[3 * i + c];
            if value < 0.0 || value > 1.0 {
                terminate!();
            }
            limit = f32::min(limit, (end - value).abs());
        }
        if offset.abs() <= limit {
            for c in 0_usize..3 {
                image[3 * i + c] += offset;
            }
        } else {
            let luma = 0.299 * image[3 * i] + 0.587 * image[3 * i + 1] + 0.114 * image[3 * i + 2];
            let room = (end - luma).abs();
            let mix = f32::min(1.0, offset.abs() / f32::max(0.000_001, room));
            for c in 0_usize..3 {
                let value = image[3 * i + c];
                image[3 * i + c] = value + mix * (end - value);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{elementwise, reconstruct};
    use crate::fusion::{focus::upload, tensor::read_image};

    /// A halo from a neighboring patch must not force a flat field below its source floor.
    /// # Errors
    /// Returns a device error or a correction outside the observed tonal envelope.
    #[test]
    fn partial_support_limits_dark_restoration() -> Result<(), String> {
        let client = cubecl::Device::cpu()
            .map_err(|error| error.to_string())?
            .client();
        let area = 256;
        let mut values = vec![0.0; 6 * area];
        for (i, cell) in values.iter_mut().enumerate() {
            *cell = match i / area {
                0 => -18.0,
                1 => 1.0,
                5 if i % area < area / 2 => -1.0,
                5 => -24.0,
                _ => 0.0,
            };
        }
        let data = upload(&client, &values);
        let output = upload(&client, &vec![0.0; 2 * area]);
        let (groups, dim) = elementwise(&client, area);
        reconstruct::launch(
            &client,
            groups,
            dim,
            data.into_arg(),
            output.clone().into_arg(),
            16,
            16,
        );
        let samples = cubecl::future::block_on(read_image(&client, output, 2 * area))?;
        if samples.first() != Some(&-1.0) || samples.get(area - 1) != Some(&-18.0) {
            return Err("Restoration exceeded the source range or lost supported contrast.".into());
        }
        Ok(())
    }
}
