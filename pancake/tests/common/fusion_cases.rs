//! Independent numerical expectations for portable focus fusion and resizing.

use pancake::fusion::{ParfaitAccumulator, resize, sharpness};

/// Compare image sharpness to independent analytical squared Laplacian energy.
/// # Errors
/// Returns a runtime error or a result that differs from the analytic energy.
pub fn sharpness_contract(device: &cubecl::Device) -> Result<(), String> {
    let impulse = [0.0_f32, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0];
    let measured = sharpness(device, 3, 1, &impulse, 4096)?;
    close(&[measured], &[4.0])?;

    // Reflect-101 at both borders gives Laplacians [-4, 2, 2, 0].
    // Their squared energies sum to 24 over the four pixels.
    let corner = [1.0_f32, 0.0, 0.0, 0.0].map(|sample| [sample; 3]);
    let measured = sharpness(device, 2, 2, corner.as_flattened(), 4096)?;
    close(&[measured], &[6.0])
        .map_err(|_| format!("2×2 corner impulse energy expected 6, got {measured}"))?;

    let flat = sharpness(device, 3, 1, &[0.27; 9], 4096)?;
    close(&[flat], &[0.0])
}

/// Verify pixel-center interpolation, reduction footprints and channel order.
/// # Errors
/// Returns launch, readback or numerical contract failures.
pub fn resize_contract(device: &cubecl::Device) -> Result<(), String> {
    let source = [0.0_f32, 0.2, 0.4, 1.0, 0.2, 0.4, 0.0, 0.2, 0.4];
    let expanded = resize(device, [3, 1], [5, 1], &source, 4096)?;
    let expected = [
        0.0, 0.2, 0.4, 0.4, 0.2, 0.4, 1.0, 0.2, 0.4, 0.4, 0.2, 0.4, 0.0, 0.2, 0.4,
    ];
    close(&expanded, &expected)?;
    let reduced = resize(device, [3, 1], [1, 1], &source, 4096)?;
    close(&reduced, &[1.0 / 3.0, 0.2, 0.4])?;
    let tall = resize(device, [1, 1], [1, 3], &[0.11, 0.55, 1.2], 4096)?;
    close(&tall, &[0.11, 0.55, 1.2, 0.11, 0.55, 1.2, 0.11, 0.55, 1.2])?;
    let reduced_y = resize(device, [1, 3], [1, 1], &source, 4096)?;
    close(&reduced_y, &[1.0 / 3.0, 0.2, 0.4])?;
    let identical = resize(device, [3, 1], [3, 1], &source, 4096)?;
    close(&identical, &source)?;
    let grid = [
        0.0_f32, 0.0, 0.0, 1.0, 1.0, 1.0, 0.5, 0.5, 0.5, 0.25, 0.25, 0.25,
    ];
    let mixed = resize(device, [2, 2], [3, 1], &grid, 4096)?;
    close(
        &mixed,
        &[
            0.25, 0.25, 0.25, 0.4375, 0.4375, 0.4375, 0.625, 0.625, 0.625,
        ],
    )
}

/// Compare element counts and samples with an absolute f32 rounding budget.
/// # Errors
/// Returns a detailed error for an incorrect shape or sample.
fn close(actual: &[f32], expected: &[f32]) -> Result<(), String> {
    if actual.len() != expected.len()
        || actual
            .iter()
            .zip(expected)
            .any(|(a, b)| (*a - *b).abs() > 0.000_001)
    {
        return Err(format!("expected {expected:?}, got {actual:?}"));
    }
    Ok(())
}

/// Verify Parfait's range, sharp-edge profile, and handling of unsupported detail.
/// # Errors
/// Returns runtime failures or numerical contradictions on the analytical inputs.
pub fn parfait_contract(device: &cubecl::Device) -> Result<(), String> {
    if !matches!(
        ParfaitAccumulator::new(device, 1, 1, 63, 1024),
        Err(error) if error.contains("working-data budget")
    ) {
        return Err("Parfait accepted a budget that omits contextual scratch".into());
    }
    let mut flat = ParfaitAccumulator::new(device, 1, 1, 63, 4096)?;
    flat.add_frame(&[f32::MAX, -f32::MAX, 0.25])?;
    flat.add_frame(&[-f32::MAX, f32::MAX, 0.75])?;
    close(&flat.finish()?, &[0.0, 0.0, 0.5])?;

    let sharp = (0_u16..97)
        .flat_map(|x| [if x < 48 { 0.2 } else { 0.8 }; 3])
        .collect::<Vec<_>>();
    let blurred = (0_u16..97)
        .flat_map(|x| {
            let ramp = f32::from(x.saturating_sub(32).min(32)) * (0.6 / 32.0);
            [0.2 + ramp; 3]
        })
        .collect::<Vec<_>>();
    let mut edge = ParfaitAccumulator::new(device, 97, 1, 3, 65_536)?;
    edge.add_frame(&blurred)?;
    edge.add_frame(&sharp)?;
    let result = edge.finish()?;
    if result
        .iter()
        .zip(&sharp)
        .any(|(&actual, &target)| (actual - target).abs() > 0.002)
        || result
            .windows(2)
            .any(|values| matches!(values, [low, high] if *low > *high + 0.000_001))
    {
        return Err("Parfait broadened or duplicated an isolated focused edge".into());
    }

    let complementary = ParfaitAccumulator::new(device, 65, 9, 3, 65_536)?;
    supported_color_detail(complementary)?;
    weak_repeated_detail(device)
}

/// Exercise isolated-noise rejection and equally bright red and green fine texture.
/// # Errors
/// Returns a shape, runtime, or focus selection failure.
fn supported_color_detail(mut accumulator: ParfaitAccumulator) -> Result<(), String> {
    let red = [0.587_f32, 0.0, 0.08];
    let green = [0.0_f32, 0.299, 0.08];
    let blurred = [0.2935_f32, 0.1495, 0.08];
    let mut first = Vec::new();
    let mut second = Vec::new();
    for y in 0_usize..9 {
        for x in 0_usize..65 {
            let sharp = if x % 2 == 0 { red } else { green };
            first.extend(if x < 32 { sharp } else { blurred });
            second.extend(if x >= 32 {
                sharp
            } else if x == 8 && y == 4 {
                [0.0, 0.0, 1.0]
            } else {
                blurred
            });
        }
    }
    accumulator.add_frame(&first)?;
    accumulator.add_frame(&second)?;
    let result = accumulator.finish()?;
    let (pixels, _) = result.as_chunks::<3>();
    for (index, rgb) in pixels.iter().enumerate() {
        let x = index % 65;
        if x <= 15 || x >= 49 {
            let target = if x % 2 == 0 { red } else { green };
            if rgb.iter().zip(target).any(|(a, b)| (*a - b).abs() > 0.025) {
                return Err(format!(
                    "Parfait lost supported color detail at pixel {index}: {rgb:?}"
                ));
            }
        }
    }
    Ok(())
}

/// Stable fine detail of roughly six code steps should outweigh a flat peer.
/// # Errors
/// Returns launch, readback, or a loss of contrast in the repeating texture.
fn weak_repeated_detail(device: &cubecl::Device) -> Result<(), String> {
    let mut sharp = Vec::new();
    for _ in 0_usize..7 {
        for x in 0_usize..129 {
            sharp.extend([if x % 2 == 0 { 0.389 } else { 0.411 }; 3]);
        }
    }
    let flat = vec![0.4_f32; sharp.len()];
    let mut focus = ParfaitAccumulator::new(device, 129, 7, 3, 131_072)?;
    focus.add_frame(&flat)?;
    focus.add_frame(&sharp)?;
    let result = focus.finish()?;
    let (pixels, _) = result.as_chunks::<3>();
    let [dark, light] = pixels.get(451..453).ok_or("missing test texture")? else {
        return Err("expected a pair of test pixels".into());
    };
    let contrast = light[0] - dark[0];
    if contrast < 0.014 {
        return Err(format!(
            "Parfait discarded weak repeated contrast: {contrast}"
        ));
    }
    Ok(())
}

/// An isolated bright point must not bias the exposure of the surrounding background.
/// # Errors
/// Returns runtime failures or a background sample influenced by the point.
pub fn parfait_point_contract(device: &cubecl::Device) -> Result<(), String> {
    for window in [1, 3, 5, 63] {
        for (width, height, point_x, point_y) in [
            (127_usize, 127_usize, 63_usize, 63_usize),
            (127, 127, 1, 20),
            (127, 1, 63, 0),
            (1, 127, 0, 1),
        ] {
            let mut focus = ParfaitAccumulator::new(device, width, height, window, 2_097_152)?;
            let mut dark = Vec::new();
            let mut light = Vec::new();
            for y in 0..height {
                for x in 0..width {
                    let point = x == point_x && y == point_y;
                    dark.extend([if point { 0.29 } else { 0.08 }; 3]);
                    light.extend([if point { 0.25 } else { 0.18 }; 3]);
                }
            }
            focus.add_frame(&dark)?;
            focus.add_frame(&light)?;
            let result = focus.finish()?;
            let (pixels, _) = result.as_chunks::<3>();
            for (index, rgb) in pixels.iter().enumerate() {
                let x = index.checked_rem(width).ok_or("invalid test width")?;
                let y = index.checked_div(width).ok_or("invalid test width")?;
                if (x.abs_diff(point_x) > 3 || y.abs_diff(point_y) > 3)
                    && rgb.iter().any(|sample| (*sample - 0.13).abs() > 0.002)
                {
                    return Err(format!(
                        "Parfait window {window} spread a point to the background at {x},{y}: {rgb:?}"
                    ));
                }
            }
        }
    }
    Ok(())
}

/// A wide defocus skirt must not turn a smooth source ramp into a second contour.
/// # Errors
/// Returns runtime failures, a damaged true edge or an artificial transition.
pub fn parfait_transition_contract(device: &cubecl::Device) -> Result<(), String> {
    let mut sharp = Vec::new();
    let mut blurred = Vec::new();
    for _ in 0_usize..7 {
        for x in 0_u16..161 {
            sharp.extend([if x < 80 { 0.15 } else { 0.8 }; 3]);
            let ramp = f32::from(x.saturating_sub(16).min(128)) / 128.0;
            blurred.extend([ramp.mul_add(0.65, 0.15); 3]);
        }
    }
    let mut focus = ParfaitAccumulator::new(device, 161, 7, 3, 131_072)?;
    focus.add_frame(&blurred)?;
    focus.add_frame(&sharp)?;
    let result = focus.finish()?;
    let (pixels, _) = result.as_chunks::<3>();
    let row = pixels.get(483..644).ok_or("missing Parfait test row")?;
    for (x, pair) in row.windows(2).enumerate() {
        if let [left, right] = pair {
            let change = (right[0] - left[0]).abs();
            if x == 79 && change < 0.60 {
                return Err(format!("Parfait softened the real contour by {change}"));
            }
            if !(76..=83).contains(&x) && change > 0.02 {
                return Err(format!(
                    "Parfait added a false contour at column {x} with step {change}"
                ));
            }
        }
    }
    Ok(())
}

/// A wider foreground blur may contribute several times without becoming a second silhouette.
/// # Errors
/// Returns a failed launch, lost foreground contrast or excess spill onto the clean backdrop.
pub fn parfait_occlusion_contract(device: &cubecl::Device) -> Result<(), String> {
    let mut near = Vec::new();
    let mut far = Vec::new();
    for _ in 0_usize..7 {
        for x in 0_u16..193 {
            let background = 0.73;
            let subject = 0.18;
            near.extend([if x < 79 { subject } else { background }; 3]);
            // The near edge is resolved in one source and spreads into the
            // background when focus moves behind it.
            let t = f32::from(x.saturating_sub(136).min(16)) / 16.0;
            let transmission = t * t * 2.0_f32.mul_add(-t, 3.0);
            far.extend([transmission.mul_add(background - subject, subject); 3]);
        }
    }
    for inputs in [[&near, &far, &far, &far], [&far, &far, &far, &near]] {
        let mut focus = ParfaitAccumulator::new(device, 193, 7, 3, 131_072)?;
        for source in inputs {
            focus.add_frame(source)?;
        }
        let output = focus.finish()?;
        let row = output
            .as_chunks::<3>()
            .0
            .get(579..772)
            .ok_or("Missing silhouette test row.")?;
        let foreground = row.get(78).ok_or("Missing foreground sample.")?[0];
        let background = row.get(79).ok_or("Missing edge sample.")?[0];
        let spill = row
            .get(138..150)
            .ok_or("Missing backdrop sample.")?
            .iter()
            .map(|sample| (sample[0] - 0.73).abs())
            .fold(0.0_f32, f32::max);
        if background - foreground < 0.48 || spill > 0.07 {
            return Err(format!(
                "Defocus spilled by {spill} and the true edge goes from {foreground} to {background}."
            ));
        }
    }
    Ok(())
}

/// Keep the resolved pin and clear the wide echo from the defocused exposures.
/// # Errors
/// Returns a failed launch or a second edge from a defocused bright pin.
pub fn parfait_diffuse_pin_contract(device: &cubecl::Device) -> Result<(), String> {
    let (width, height) = (321, 9);
    let background = [0.076_f32, 0.078, 0.085];
    let mut sharp = Vec::new();
    for _ in 0..height {
        for column in 0_u16..321 {
            sharp.extend(if (92..114).contains(&column) {
                [0.84, 0.85, 0.86]
            } else {
                background
            });
        }
    }
    let mut focus = ParfaitAccumulator::new(device, width, height, 3, 262_144)?;
    for radius in [54_u16, 72, 89, 101, 116, 130, 143] {
        let mut blurred = Vec::new();
        for _ in 0..height {
            for column in 0_u16..321 {
                let distance = column.abs_diff(103);
                let start = radius.saturating_sub(25);
                let t = f32::from(distance.saturating_sub(start).min(50)) / 50.0;
                let transmission = t * t * 2.0_f32.mul_add(-t, 3.0);
                blurred.extend(background.into_iter().map(|backdrop| {
                    let sample = (1.0 - transmission).mul_add(0.44, backdrop);
                    (sample * 255.0).round() / 255.0
                }));
            }
        }
        focus.add_frame(&blurred)?;
    }
    focus.add_frame(&sharp)?;
    let output = focus.finish()?;
    let row = output
        .as_chunks::<3>()
        .0
        .chunks_exact(width)
        .nth(4)
        .ok_or("Missing pin test row.")?;
    let pin = row.get(103).ok_or("Missing resolved pin.")?[1];
    let spill = row
        .get(158..259)
        .ok_or("Missing clear backdrop beside pin.")?
        .iter()
        .map(|sample| (sample[1] - background[1]).abs())
        .fold(0.0_f32, f32::max);
    if pin < 0.80 || spill > 0.035 {
        return Err(format!(
            "Pin intensity {pin} with a {spill} secondary edge."
        ));
    }
    Ok(())
}

/// Keep the only clear backdrop beside a thin, dark silhouette.
/// # Errors
/// Returns a loss of contrast in the thin pin or shadow spill beside it.
pub fn parfait_shadow_skirt_contract(device: &cubecl::Device) -> Result<(), String> {
    let output = slanted_skirt(
        device,
        [118, 133, 144, 151, 160, 164, 168, 177, 184, 192, 200],
        40.0,
        -0.077,
        [0.002, 0.003, 0.008],
    )?;
    let row = output
        .as_chunks::<3>()
        .0
        .as_chunks::<321>()
        .0
        .get(8)
        .ok_or("Missing shadow test row.")?;
    let pin = row.get(103).ok_or("Missing resolved dark pin.")?[1];
    let spill = row
        .get(148..195)
        .ok_or("Missing clear shadow beside pin.")?
        .iter()
        .map(|sample| (sample[1] - 0.083).abs())
        .fold(0.0_f32, f32::max);
    if pin > 0.016 || spill > 0.034 {
        return Err(format!(
            "Dark pin intensity {pin} with a {spill} shadow skirt."
        ));
    }
    Ok(())
}

/// Keep a bright pin without admitting the long, low-curvature edge of its blur.
/// # Errors
/// Returns a loss of contrast in the pin or a false diffuse edge.
pub fn parfait_soft_ramp_contract(device: &cubecl::Device) -> Result<(), String> {
    let output = slanted_skirt(
        device,
        [148, 163, 174, 181, 190, 194, 198, 207, 214, 222, 230],
        28.0,
        0.38,
        [0.84, 0.85, 0.86],
    )?;
    let row = output
        .as_chunks::<3>()
        .0
        .as_chunks::<321>()
        .0
        .get(8)
        .ok_or("Missing bright ramp test row.")?;
    let pin = row.get(103).ok_or("Missing resolved bright pin.")?[1];
    let spill = row
        .get(227..264)
        .ok_or("Missing clear field beside bright pin.")?
        .iter()
        .map(|sample| (sample[1] - 0.083).abs())
        .fold(0.0_f32, f32::max);
    if pin < 0.82 || spill > 0.014 {
        return Err(format!(
            "Bright pin intensity {pin} with a {spill} diffuse ramp."
        ));
    }
    Ok(())
}

/// Render a slanted pin and quantized, wider defocused views of it.
/// # Errors
/// Returns a failed launch or readback.
fn slanted_skirt(
    device: &cubecl::Device,
    starts: [u16; 11],
    spread: f32,
    amplitude: f32,
    pin: [f32; 3],
) -> Result<Vec<f32>, String> {
    let (width, height) = (321, 17);
    let background = [0.080_f32, 0.083, 0.087];
    let mut sharp = Vec::new();
    let mut focus = ParfaitAccumulator::new(device, width, height, 3, 524_288)?;
    for start in starts {
        let mut blurred = Vec::new();
        for y in 0_u16..17 {
            let shift = (f32::from(y) - 8.0) * 0.20;
            for x in 0_u16..321 {
                let position = f32::from(x) - shift;
                let t = ((position - f32::from(start)) / spread).clamp(0.0, 1.0);
                let opening = ((position - 57.0) / 44.0).clamp(0.0, 1.0);
                let taper = |v: f32| v * v * 2.0_f32.mul_add(-v, 3.0);
                let shade = (1.0 - taper(t)) * taper(opening);
                blurred.extend(background.into_iter().map(|light| {
                    let sample = amplitude.mul_add(shade, light);
                    (sample * 255.0).round() / 255.0
                }));
            }
        }
        focus.add_frame(&blurred)?;
    }
    for y in 0_u16..17 {
        let shift = (f32::from(y) - 8.0) * 0.20;
        for x in 0_u16..321 {
            sharp.extend(if (91.0_f32..113.0_f32).contains(&(f32::from(x) - shift)) {
                pin
            } else {
                background
            });
        }
    }
    focus.add_frame(&sharp)?;
    focus.finish()
}

/// Use surrounding texture to preserve the interior of a resolved pore.
/// # Errors
/// Returns a failed launch or excessive fill of an otherwise coherent pore.
pub fn parfait_pore_contract(device: &cubecl::Device) -> Result<(), String> {
    let (width, height) = (147, 49);
    let mut textured = Vec::new();
    for y in 0_u16..49 {
        for x in 0_u16..147 {
            let horizontal = f32::from((x % 49).abs_diff(24));
            let vertical = f32::from(y.abs_diff(24));
            let distance = horizontal.hypot(vertical);
            let boundary = ((distance - 7.0) / 10.0).clamp(0.0, 1.0);
            textured.extend([boundary.mul_add(0.27, 0.14); 3]);
        }
    }
    let blurred = vec![0.30_f32; textured.len()];
    let mut focus = ParfaitAccumulator::new(device, width, height, 3, 1_048_576)?;
    for _ in 0_u8..3 {
        focus.add_frame(&blurred)?;
    }
    focus.add_frame(&textured)?;
    let result = focus.finish()?;
    let pore = result
        .as_chunks::<3>()
        .0
        .chunks_exact(width)
        .nth(24)
        .and_then(|row| row.get(73))
        .ok_or("Missing pore sample.")?[1];
    if pore > 0.22 {
        return Err(format!(
            "Pore interior was filled by defocused frames to {pore}."
        ));
    }
    Ok(())
}

/// A slowly varying color cast loses to a clear view of a low-detail backdrop.
/// # Errors
/// Returns a failed launch or a background affected by the broader color ramp.
pub fn parfait_background_contract(device: &cubecl::Device) -> Result<(), String> {
    let clear = [0.33, 0.45, 0.64];
    let mut blurred = Vec::new();
    let mut background = Vec::new();
    for _ in 0_usize..7 {
        for x in 0_u16..377 {
            let spread = f32::from(x) / 376.0;
            blurred.extend([
                0.32_f32.mul_add(spread, clear[0]),
                (-0.05_f32).mul_add(spread, clear[1]),
                (-0.31_f32).mul_add(spread, clear[2]),
            ]);
            background.extend(clear);
        }
    }
    let mut focus = ParfaitAccumulator::new(device, 377, 7, 3, 262_144)?;
    for frame in [&blurred, &background, &blurred] {
        focus.add_frame(frame)?;
    }
    let output = focus.finish()?;
    let sample = output
        .as_chunks::<3>()
        .0
        .get(1320)
        .ok_or("Missing background sample.")?;
    if sample
        .iter()
        .zip(clear)
        .any(|(sample, clear)| (sample - clear).abs() > 0.025)
    {
        return Err(format!(
            "The background retained diffuse color: {sample:?}."
        ));
    }
    Ok(())
}

/// A shallow skirt spread over multiple frames must not tint a clear dark backdrop.
/// # Errors
/// Returns a failed launch, a softened true edge, or color spill beyond it.
pub fn parfait_shallow_skirt_contract(device: &cubecl::Device) -> Result<(), String> {
    let (width, height) = (261, 11);
    let background = [0.16_f32, 0.17, 0.19];
    for foreground in [[0.30_f32, 0.23, 0.13], [0.04, 0.11, 0.25]] {
        let mut sharp = Vec::new();
        let mut blurred = Vec::new();
        for _ in 0..height {
            for x in 0_u16..261 {
                sharp.extend(if x < 62 { foreground } else { background });
                let remaining = 1.0 - f32::from(x.saturating_sub(112).min(124)) / 124.0;
                blurred.extend(
                    foreground
                        .into_iter()
                        .zip(background)
                        .map(|(subject, backdrop)| remaining.mul_add(subject - backdrop, backdrop)),
                );
            }
        }
        let mut focus = ParfaitAccumulator::new(device, width, height, 3, 262_144)?;
        for _ in 0_usize..12 {
            focus.add_frame(&blurred)?;
        }
        focus.add_frame(&sharp)?;
        let output = focus.finish()?;
        let row = output
            .as_chunks::<3>()
            .0
            .chunks_exact(width)
            .nth(5)
            .ok_or("Missing shallow-skirt row.")?;
        let [left, right] = row.get(61..63).ok_or("Missing silhouette.")? else {
            return Err("The silhouette should have two samples.".into());
        };
        let edge = (left[0] - right[0]).abs();
        let spill = row
            .get(136..181)
            .ok_or("Missing open backdrop.")?
            .iter()
            .flat_map(|pixel| pixel.iter().zip(background))
            .map(|(sample, expected)| (sample - expected).abs())
            .fold(0.0_f32, f32::max);
        if edge < 0.105 || spill > 0.018 {
            return Err(format!(
                "Parfait recovered a {edge} silhouette with {spill} spill on a clean backdrop."
            ));
        }
    }
    Ok(())
}

/// Transfer focus between two edges without introducing a boundary in their smooth gap.
/// # Errors
/// Returns a failed launch, a lost true edge, or an extra contour in the gap.
pub fn parfait_smooth_gap_contract(device: &cubecl::Device) -> Result<(), String> {
    let (width, height) = (295, 11);
    let mut near = Vec::new();
    let mut far = Vec::new();
    for _ in 0..height {
        for x in 0_u16..295 {
            // Each depth resolves one real edge. In the gap, a broad cast
            // changes brightness but neither view has an edge of its own.
            let diffuse = f32::from(x.saturating_sub(80).min(132)) / 132.0;
            let near_tone = diffuse.mul_add(0.10, 0.21);
            let far_tone = diffuse.mul_add(-0.08, 0.11);
            near.extend([if x < 71 { 0.86 } else { near_tone }; 3]);
            far.extend([if x >= 224 { 0.75 } else { far_tone }; 3]);
        }
    }
    let mut focus = ParfaitAccumulator::new(device, width, height, 3, 262_144)?;
    focus.add_frame(&near)?;
    focus.add_frame(&far)?;
    let output = focus.finish()?;
    let row = output
        .as_chunks::<3>()
        .0
        .chunks_exact(width)
        .nth(5)
        .ok_or("Missing smooth-gap row.")?;
    let mut worst = (0, 0.0_f32);
    for (x, pair) in row.windows(2).enumerate() {
        if let [left, right] = pair {
            let contrast = (left[0] - right[0]).abs();
            if (x == 70 || x == 223) && contrast < 0.6 {
                return Err(format!(
                    "Parfait softened the silhouette at {x} to {contrast}."
                ));
            }
            if (78..216).contains(&x) && contrast > worst.1 {
                worst = (x, contrast);
            }
        }
    }
    let (column, contrast) = worst;
    if contrast > 8.0 / 255.0 {
        return Err(format!(
            "Parfait drew a {contrast} contour in the gap at {column}."
        ));
    }
    Ok(())
}

/// Keep diffuse foreground color out of a gap next to sharp background texture.
/// # Errors
/// Returns a failed launch, damaged resolved texture, or color spill into the gap.
pub fn parfait_textured_occlusion_contract(device: &cubecl::Device) -> Result<(), String> {
    let (width, height) = (223, 13);
    let backdrop = [0.14_f32, 0.16, 0.19];
    let mut foreground = Vec::new();
    let mut textured_background = Vec::new();
    for row in 0_u16..13 {
        for column in 0_u16..223 {
            foreground.extend(if column < 72 {
                [0.80, 0.61, 0.46]
            } else {
                backdrop
            });
            let t = f32::from(column.saturating_sub(76).min(52)) / 52.0;
            if column >= 114 {
                // Farther into the frame this source resolves real texture.
                let sample = if (column / 2).saturating_add(row / 3).is_multiple_of(2) {
                    0.13
                } else {
                    0.78
                };
                textured_background.extend([sample; 3]);
            } else {
                // The foreground covers the gap with a broad colored skirt
                // while the background is being resolved.
                let spill = 1.0 - t;
                textured_background.extend([
                    spill.mul_add(0.32, backdrop[0]),
                    spill.mul_add(0.20, backdrop[1]),
                    spill.mul_add(0.07, backdrop[2]),
                ]);
            }
        }
    }
    let mut focus = ParfaitAccumulator::new(device, width, height, 3, 262_144)?;
    focus.add_frame(&textured_background)?;
    focus.add_frame(&foreground)?;
    let output = focus.finish()?;
    let row = output
        .as_chunks::<3>()
        .0
        .chunks_exact(width)
        .nth(6)
        .ok_or("Missing textured-occlusion row.")?;
    let [near, far] = row.get(71..73).ok_or("Missing resolved foreground edge.")? else {
        return Err("Expected two pixels at the foreground edge.".into());
    };
    let [dark, light] = row
        .get(151..153)
        .ok_or("Missing resolved background texture.")?
    else {
        return Err("Expected two pixels on the background.".into());
    };
    if near[0] - far[0] < 0.50 || (light[0] - dark[0]).abs() < 0.50 {
        return Err("Parfait softened one of the resolved surfaces.".into());
    }
    let residual = row
        .get(94..105)
        .ok_or("Missing open gap.")?
        .iter()
        .map(|value| (value[0] - backdrop[0]).abs())
        .fold(0.0_f32, f32::max);
    if residual > 0.045 {
        return Err(format!(
            "Sharp background texture carried a {residual} red skirt into the gap."
        ));
    }
    Ok(())
}

/// A Gaussian step sampled halfway between pixels, with no perfectly focused source.
fn partial_step(column: u16, sigma: f32, low: f32, span: f32) -> f32 {
    let offset = (f32::from(column) - 127.5) / (sigma * std::f32::consts::SQRT_2);
    let value = span.mul_add(0.5_f32.mul_add(libm::erff(offset), 0.5), low);
    (value * 65_535.0).round() / 65_535.0
}

/// Preserve one monotone transition and prefer the narrowest available edge.
/// # Errors
/// Returns a runtime error, a double contour or excessive blur in the result.
pub fn parfait_partial_focus_contract(device: &cubecl::Device) -> Result<(), String> {
    for (sigmas, low, span) in [
        (&[4.0_f32, 16.0][..], 0.04, 0.70),
        (&[5.0, 24.0], 0.20, 0.60),
        (&[6.0, 12.0], 0.20, 0.60),
        (&[5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 24.0], 0.20, 0.60),
    ] {
        let best = *sigmas.first().ok_or("Missing least blurred source.")?;
        for vertical in [false, true] {
            let (width, height) = if vertical { (9, 256) } else { (256, 9) };
            let mut focus = ParfaitAccumulator::new(device, width, height, 3, 262_144)?;
            let mut order = sigmas.to_vec();
            if vertical {
                order.reverse();
            }
            for sigma in order {
                let mut frame = Vec::new();
                for y in 0..height {
                    for x in 0..width {
                        let site = u16::try_from(if vertical { y } else { x })
                            .map_err(|error| error.to_string())?;
                        frame.extend([partial_step(site, sigma, low, span); 3]);
                    }
                }
                focus.add_frame(&frame)?;
            }
            let output = focus.finish()?;
            let mut previous = low;
            for column in 0_u16..256 {
                let index = usize::from(column);
                let pixel = if vertical {
                    index.saturating_mul(width)
                } else {
                    index
                };
                let sample = output
                    .as_chunks::<3>()
                    .0
                    .get(pixel)
                    .ok_or("Missing edge pixel.")?[0];
                let target = partial_step(column, best, low, span);
                if sample < previous - 0.002 || (sample - target).abs() > 0.035 {
                    return Err(format!(
                        "Soft edge {sigmas:?} at {column}: {previous} to {sample}, expected {target}"
                    ));
                }
                previous = sample;
            }
        }
    }
    Ok(())
}

/// Fuse a profile and its competing observation in both scan directions.
/// # Errors
/// Returns a bad shape, readback failure or missing center row.
fn competing_profiles(
    device: &cubecl::Device,
    first: impl Fn(u16) -> f32,
    second: impl Fn(u16) -> f32,
    repetitions: usize,
    reverse: bool,
) -> Result<Vec<f32>, String> {
    let profile = |sample: &dyn Fn(u16) -> f32| {
        (0_u16..384)
            .map(|x| [sample(x); 3])
            .collect::<Vec<_>>()
            .repeat(9)
    };
    let a = profile(&first);
    let b = profile(&second);
    let mut focus = ParfaitAccumulator::new(device, 384, 9, 3, 524_288)?;
    if !reverse {
        focus.add_frame(a.as_flattened())?;
    }
    for _ in 0..repetitions {
        focus.add_frame(b.as_flattened())?;
    }
    if reverse {
        focus.add_frame(a.as_flattened())?;
    }
    let result = focus.finish()?;
    let row = result
        .as_chunks::<3>()
        .0
        .as_chunks::<384>()
        .0
        .get(4)
        .ok_or("Missing profile.")?;
    Ok(row.iter().map(|rgb| rgb[0]).collect())
}

/// A defocused sinusoid keeps its phase but loses contrast. Measure the signed
/// projection on its original phase so noise or an unrelated edge cannot pass.
/// # Errors
/// Returns a failed launch or an excessive loss of the best available contrast.
pub fn soft_texture(device: &cubecl::Device) -> Result<(), String> {
    for period in [12.0_f32, 16.0, 24.0, 48.0, 96.0] {
        let wave = |x: u16| (std::f32::consts::TAU * f32::from(x) / period).cos();
        for reverse in [true, false] {
            let profile = competing_profiles(
                device,
                |x| 0.04_f32.mul_add(wave(x), 0.42),
                |x| 0.001_f32.mul_add(wave(x), 0.42),
                19,
                reverse,
            )?;
            let mut projection = 0.0_f32;
            let mut target = 0.0_f32;
            for x in 96_u16..288 {
                let sample = *profile.get(usize::from(x)).ok_or("Missing sample.")?;
                // Averaging away just the crests can preserve the overall
                // phase while creating a second peak on each side.
                if (sample - 0.04_f32.mul_add(wave(x), 0.42)).abs() > 0.015 {
                    return Err(format!(
                        "Distorted period {period} at {x}, reverse={reverse}"
                    ));
                }
                projection = (sample - 0.42).mul_add(wave(x), projection);
                target = (0.04 * wave(x)).mul_add(wave(x), target);
            }
            let transfer = projection / target;
            if !(0.7..=1.001).contains(&transfer) {
                return Err(format!(
                    "Transferred {transfer} of period {period}, reverse={reverse}"
                ));
            }
        }
    }
    // An unrelated object crosses an already established flat backdrop.
    // Its soft pattern should not displace the entire surface.
    let transient = competing_profiles(
        device,
        |x| 0.04_f32.mul_add((std::f32::consts::TAU * f32::from(x) / 48.0).cos(), 0.22),
        |_| 0.42,
        19,
        true,
    )?;
    if transient
        .iter()
        .skip(96)
        .take(192)
        .any(|v| (v - 0.42).abs() > 0.01)
    {
        return Err("A transient pattern displaced the background.".into());
    }
    Ok(())
}

/// The strongest broad pattern is only a few codes above a sloped backdrop.
/// Cover both focus directions and a warm subject with no blue headroom.
/// # Errors
/// Returns an excessive loss of the known signal, or a fusion error.
pub fn faint_surface(device: &cubecl::Device) -> Result<(), String> {
    let pattern = |x: f32, y: f32| {
        let along = 0.091_f32.mul_add(x, 0.044 * y);
        let across = 0.052_f32.mul_add(y, -0.108 * x);
        2.2_f32.mul_add(along.cos(), 1.2 * across.sin())
    };
    let backdrop = |x: f32| 0.02_f32.mul_add(x, 110.0);
    let samples =
        (0_u16..155).flat_map(|y| (0_u16..207).map(move |x| (f32::from(x), f32::from(y))));
    for reverse in [true, false] {
        let mut focus = ParfaitAccumulator::new(device, 207, 155, 3, 4_194_304)?;
        for index in 0_u16..12 {
            let step = if reverse {
                11_u16.saturating_sub(index)
            } else {
                index
            };
            let amplitude = [1.0, 0.92, 0.62, 0.35]
                .get(usize::from(step))
                .copied()
                .unwrap_or(0.08);
            let pixels = samples
                .clone()
                .map(|(x, y)| {
                    let grain = 2.2_f32
                        .mul_add(x, (-0.7_f32).mul_add(y, f32::from(step)))
                        .sin();
                    let v = (f32::mul_add(amplitude, pattern(x, y), backdrop(x)) + grain) / 255.0;
                    // A changing dark border must not bias interior brightness.
                    if reverse && x < 4.0 && step <= 1 {
                        [0.0; 3]
                    } else if reverse {
                        [v; 3]
                    } else {
                        [v + 0.3, v, 0.0]
                    }
                })
                .collect::<Vec<_>>();
            focus.add_frame(pixels.as_flattened())?;
        }
        let image = focus.finish()?;
        let mut projection = 0.0;
        let mut energy = 0.0;
        let mut bias = 0.0;
        for ((x, y), rgb) in samples.clone().zip(image.as_chunks::<3>().0) {
            if (64.0..159.0).contains(&x) && (48.0..107.0).contains(&y) {
                let signal = pattern(x, y);
                if !rgb.iter().all(|v| (0.0..=1.0).contains(v)) {
                    return Err(format!("Out-of-range surface {rgb:?}"));
                }
                // Measure luma. Preserving hue at the blue limit redistributes
                // the offset between the red and green channels.
                let luma = 0.299_f32.mul_add(rgb[0], 0.587_f32.mul_add(rgb[1], 0.114 * rgb[2]));
                let (scale, tint) = if reverse {
                    (1.0, 0.0)
                } else {
                    (0.886, 0.299 * 0.3 * 255.0)
                };
                let value = luma.mul_add(255.0, -f32::mul_add(scale, backdrop(x), tint));
                let expected = signal * scale;
                bias += value - expected;
                projection = value.mul_add(expected, projection);
                energy = expected.mul_add(expected, energy);
            }
        }
        let gain = projection / energy;
        bias /= 95.0 * 59.0;
        if !(0.85..=1.03).contains(&gain) || bias.abs() > 0.25 {
            return Err(format!(
                "Faint surface gain {gain}, bias {bias}, reverse={reverse}"
            ));
        }
    }
    Ok(())
}

/// A stack of diffuse observations must not tint the clear side of a modest edge.
/// # Errors
/// Returns an excessive mixture of the defocused foreground.
pub fn skirt_mass(device: &cubecl::Device) -> Result<(), String> {
    for reverse in [true, false] {
        let v = competing_profiles(
            device,
            |x| if x < 156 { 0.42 } else { 0.30 },
            |x| {
                0.06_f32.mul_add(
                    libm::erff((156.0 - f32::from(x)) / (80.0 * std::f32::consts::SQRT_2)),
                    0.36,
                )
            },
            24,
            reverse,
        )?;
        let spill = v
            .get(186..221)
            .ok_or("Missing backdrop.")?
            .iter()
            .map(|s| (s - 0.30).abs())
            .fold(0.0_f32, f32::max);
        if spill > 2.0 / 255.0 {
            return Err(format!(
                "Diffuse votes shifted a clear background by {spill}."
            ));
        }
    }
    // The fallback must still protect a smooth, quantized ramp if both
    // observations are defocused and no clear background edge exists.
    let quantized = |x, sigma| (255.0 * partial_step(x, sigma, 0.05, 0.90)).round() / 255.0;
    let profile = competing_profiles(
        device,
        |x| quantized(x, 6.0),
        |x| quantized(x, 32.0),
        1,
        false,
    )?;
    for pair in profile.windows(2) {
        if let [a, b] = pair
            && a - b > 2.0 / 255.0
        {
            return Err(format!("Weak-only transition reversed from {a} to {b}."));
        }
    }
    // A sharp step just inside a wide probe is not a shared slope.
    let subtle = competing_profiles(
        device,
        |x| partial_step(x, 1.0, 0.46, 0.08),
        |x| partial_step(x, 32.0, 0.46, 0.08),
        1,
        false,
    )?;
    for pair in subtle.windows(2) {
        if let [a, b] = pair
            && a - b > 2.0 / 255.0
        {
            return Err(format!(
                "A shallow ramp picked up a false step from {a} to {b}."
            ));
        }
    }
    Ok(())
}

/// Protect both a clean gap and the first oscillations of a separate surface.
/// # Errors
/// Returns a lost texture or contaminated gap.
pub fn nearby_texture(device: &cubecl::Device) -> Result<(), String> {
    let v = competing_profiles(
        device,
        |x| if x < 150 { 0.15 } else { 0.68 },
        |x| {
            let stripe = if x < 170 {
                0.0
            } else if !(x / 2).is_multiple_of(2) {
                -0.085
            } else {
                0.085
            };
            let alpha = 0.5_f32.mul_add(
                libm::erff((f32::from(x) - 149.5) / (10.0 * std::f32::consts::SQRT_2)),
                0.5,
            );
            alpha.mul_add(0.53 + stripe, 0.15)
        },
        1,
        false,
    )?;
    let mut error = 0.0;
    for (x, s) in v
        .get(170..186)
        .ok_or("Missing stripes.")?
        .iter()
        .enumerate()
    {
        let target = if (x / 2).is_multiple_of(2) {
            0.595
        } else {
            0.765
        };
        error += (target - s).abs();
    }
    if error / 16.0 > 0.05
        || v.get(155..166)
            .ok_or("Missing gap.")?
            .iter()
            .any(|s| (s - 0.68).abs() > 0.025)
    {
        return Err(format!(
            "Occluded texture error {} or foreground spill.",
            error / 16.0
        ));
    }
    Ok(())
}

/// Independent focused silhouettes on the same backdrop with a small exposure offset.
/// # Errors
/// Returns a brightness seam across the open background.
pub fn backdrop_offset(device: &cubecl::Device) -> Result<(), String> {
    for reverse in [false, true] {
        let v = competing_profiles(
            device,
            |x| if x < 120 { 0.9 } else { 0.30 },
            |x| if x >= 250 { 0.88 } else { 0.33 },
            1,
            reverse,
        )?;
        let gap = v.get(137..234).ok_or("Missing gap.")?;
        let range = gap.iter().copied().fold(0.0_f32, f32::max)
            - gap.iter().copied().fold(1.0_f32, f32::min);
        if range > 0.015 {
            return Err(format!("Backdrop exposure seam spans {range}."));
        }
    }
    // A shared, steep slope between two resolved edges must not pick
    // up a second step where a wide exposure probe clears the edge.
    let ramp = |x: u16| {
        (f32::from(x) - 192.0)
            .clamp(-40.0, 40.0)
            .mul_add(0.005, 0.32)
    };
    let profile = competing_profiles(
        device,
        |x| if x < 160 { ramp(x) - 0.32 } else { ramp(x) },
        |x| ramp(x) + 0.03 + if x > 244 { 0.30 } else { 0.0 },
        1,
        false,
    )?;
    for pair in profile
        .get(167..228)
        .ok_or("Missing exposure slope.")?
        .windows(2)
    {
        if let [a, b] = pair
            && ((b - a) - 0.005).abs() > 1.0 / 255.0
        {
            return Err(format!(
                "Exposure compensation interrupted a smooth slope at {a} to {b}."
            ));
        }
    }
    Ok(())
}

/// Two displaced copies of the same edge should make just one sharp transition.
/// # Errors
/// Returns a double edge or a diffuse instead of resolved contour.
pub fn competing_contours(device: &cubecl::Device) -> Result<(), String> {
    for reverse in [false, true] {
        let v = competing_profiles(
            device,
            |x| partial_step(x, 0.85, 0.15, 0.55),
            |x| partial_step(x.saturating_sub(4), 0.85, 0.15, 0.55),
            1,
            reverse,
        )?;
        // The two copies are equally sharp. Compare the entire result
        // to the first sampled profile, including the flat plateaus.
        // Rounding a mixture on a plateau can change one 16-bit code.
        for x in 0_u16..384 {
            let site = if reverse { x.saturating_sub(4) } else { x };
            let expected = partial_step(site, 0.85, 0.15, 0.55);
            let actual = *v.get(usize::from(x)).ok_or("Missing contour.")?;
            if (actual - expected).abs() > 1.0 / 65_535.0 {
                return Err(format!(
                    "Displaced edge at {x} produced {actual}, expected {expected}."
                ));
            }
        }
    }
    Ok(())
}

/// A steep segment of a broad asymmetric defocus ramp is not a displaced
/// copy of the edge. Keep later observations eligible to sharpen its shoulder.
/// # Errors
/// Returns a launch failure or an overconfident intermediate observation.
pub fn asymmetric_ramp(device: &cubecl::Device) -> Result<(), String> {
    let mut focus = ParfaitAccumulator::new(device, 384, 9, 3, 524_288)?;
    for ramp in [
        &[128_u8, 173, 197, 211, 220, 226, 231, 233, 237, 238, 240][..],
        &[105, 105, 105, 115, 189, 221, 233, 239],
        &[105, 105, 105, 105, 109, 189, 238],
    ] {
        let row = (0_usize..384)
            .map(|x| {
                let value = if x < 187 {
                    105
                } else {
                    ramp.get(x.saturating_sub(187)).copied().unwrap_or(241)
                };
                [f32::from(value) / 255.0; 3]
            })
            .collect::<Vec<_>>();
        focus.add_frame(row.repeat(9).as_flattened())?;
    }
    let rgb = focus.finish()?;
    let sample = rgb.as_chunks::<3>().0.get(191).ok_or("Missing shoulder.")?[0];
    if sample > 165.0 / 255.0 {
        return Err(format!(
            "An intermediate ramp captured the later edge at {sample}."
        ));
    }
    Ok(())
}

/// A colored outline need not form a perfect step. Its clear side should
/// stay neutral even when many distant planes spread color across it.
/// # Errors
/// Returns a failed launch or a contaminated background in either order.
pub fn broad_color_spill(device: &cubecl::Device) -> Result<(), String> {
    let backdrop = [0.30_f32, 0.305, 0.32];
    let profile = |sigma: f32| {
        (0_u16..512)
            .map(|x| {
                let t = (199.5 - f32::from(x)) / (sigma * std::f32::consts::SQRT_2);
                let alpha = 0.5_f32.mul_add(libm::erff(t), 0.5);
                [
                    alpha.mul_add(0.12, backdrop[0]),
                    alpha.mul_add(-0.05, backdrop[1]),
                    alpha.mul_add(-0.17, backdrop[2]),
                ]
            })
            .collect::<Vec<_>>()
            .repeat(9)
    };
    let clear = profile(0.85);
    let diffuse = profile(80.0);
    for reverse in [false, true] {
        let mut focus = ParfaitAccumulator::new(device, 512, 9, 3, 524_288)?;
        let clear_index: usize = if reverse { 24 } else { 0 };
        for i in 0_usize..=24 {
            let frame = if i == clear_index { &clear } else { &diffuse };
            focus.add_frame(frame.as_flattened())?;
        }
        let image = focus.finish()?;
        let row = image
            .as_chunks::<3>()
            .0
            .as_chunks::<512>()
            .0
            .get(4)
            .ok_or("Missing color profile.")?;
        let spill = row
            .get(220..270)
            .ok_or("Missing background.")?
            .iter()
            .flat_map(|rgb| rgb.iter().zip(backdrop))
            .map(|(value, expected)| (value - expected).abs())
            .fold(0.0_f32, f32::max);
        if spill > 2.0 / 255.0 {
            return Err(format!(
                "Defocused color spilled by {spill} (reverse={reverse})."
            ));
        }
    }
    // The wider observation may be the only one showing faint background
    // texture. Preserve the modulation even if its mean is tinted.
    let mut striped = diffuse;
    for (x, rgb) in striped.iter_mut().enumerate() {
        if x % 512 >= 216 {
            let level = if (x / 2).is_multiple_of(2) { 4.0 } else { -4.0 };
            for channel in rgb {
                *channel += level / 255.0;
            }
        }
    }
    for reverse in [false, true] {
        let mut focus = ParfaitAccumulator::new(device, 512, 9, 3, 524_288)?;
        let order = if reverse {
            [&striped, &clear]
        } else {
            [&clear, &striped]
        };
        for frame in order {
            focus.add_frame(frame.as_flattened())?;
        }
        let image = focus.finish()?;
        let row = image
            .as_chunks::<3>()
            .0
            .as_chunks::<512>()
            .0
            .get(4)
            .ok_or("Missing texture profile.")?;
        let mut contrast = 0.0;
        for [a, b, c, d] in row
            .get(232..264)
            .ok_or("Missing faint stripes.")?
            .as_chunks::<4>()
            .0
        {
            contrast += a[0] + b[0] - c[0] - d[0];
        }
        if contrast / 16.0 < 7.0 / 255.0 {
            return Err(format!(
                "Lost faint texture beside a colored edge (reverse={reverse})."
            ));
        }
    }
    Ok(())
}
