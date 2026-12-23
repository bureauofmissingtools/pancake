//! Recover broad contrast from neighboring exposures that agree on the
//! pattern, even when no frame resolves a crisp edge.
//!
//! Work on one quarter of the width and height. The ordinary
//! Parfait blend supplies the fine detail, color and low-frequency tone.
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
        groups,
        dim,
        state.luma.clone().into_arg(),
        state.partial.clone().into_arg(),
        history.clone().into_arg(),
        state.weights.clone().into_arg(),
        cols,
        rows,
    );
    let (groups, dim) = elementwise(client, shape.area);
    apply::launch(
        client,
        groups,
        dim,
        state.weights.clone().into_arg(),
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
/// Limit the adjustment to the difference between two detail coefficients.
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
    for y in 0_usize..25 {
        for x in 0_usize..25 {
            let p = site(i, x, y, 12, cols, rows);
            if x >= 10 && x <= 14 && y >= 10 && y <= 14 {
                span = f32::max(span, history[6 * n + p] - history[5 * n + p]);
            }
            edge = f32::max(edge, history[7 * n + p]);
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

/// Bilinear expansion at cell centers. An achromatic offset normally
/// preserves chroma. At a gamut boundary mix toward white or black to
/// retain the requested luma without clipping or changing hue.
#[cube(launch, expand_only)]
fn apply(delta: &Tensor<f32>, image: &mut Tensor<f32>, width: usize, height: usize) {
    let i = ABSOLUTE_POS;
    if i >= width * height {
        terminate!();
    }
    let cols = width / 4;
    let rows = height / 4;
    let x = i % width;
    let y = i / width;
    if x / 4 >= cols || y / 4 >= rows {
        terminate!();
    }
    let mut change = 0.0_f32;
    for dy in 0_usize..2 {
        for dx in 0_usize..2 {
            let u = usize::min(((x + 2) / 4 + dx).saturating_sub(1), cols - 1);
            let v = usize::min(((y + 2) / 4 + dy).saturating_sub(1), rows - 1);
            let p = v * cols + u;
            let wx = (f32::cast_from((x + 2) % 4) + 0.5) * 0.25;
            let wy = (f32::cast_from((y + 2) % 4) + 0.5) * 0.25;
            let ax = if dx == 1 { wx } else { 1.0 - wx };
            let ay = if dy == 1 { wy } else { 1.0 - wy };
            change += ax * ay * delta[p];
        }
    }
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
