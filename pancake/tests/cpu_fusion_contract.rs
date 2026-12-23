//! CPU integration tests exercise exactly the same fusion kernels as physical GPUs.

#[path = "common/fusion_cases.rs"]
pub mod cases;

use pancake::fusion::{ParfaitAccumulator, resize};
use wgpu as _;

/// Execute real kernel launches and read back their numerical results.
/// # Errors
/// Returns runtime, shape or numerical contract failures.
#[test]
fn cpu_fusion_and_resize() -> Result<(), String> {
    let device = cubecl::Device::Cpu(cubecl::cpu::CpuDevice);
    cases::sharpness_contract(&device)?;
    cases::parfait_contract(&device)?;
    cases::resize_contract(&device)
}

/// Verify flat background exposure around an unsupported point.
/// # Errors
/// Returns runtime or numerical contract failures.
#[test]
fn parfait_does_not_spread_a_point_into_flat_background() -> Result<(), String> {
    cases::parfait_point_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Verify that contextual falloff does not make a false contour.
/// # Errors
/// Returns runtime or numerical contract failures.
#[test]
fn parfait_does_not_add_a_second_contour() -> Result<(), String> {
    let device = cubecl::Device::Cpu(cubecl::cpu::CpuDevice);
    cases::parfait_transition_contract(&device)?;
    cases::parfait_occlusion_contract(&device)?;
    cases::parfait_background_contract(&device)
}

/// Preserve the only clear observation beside a bright pin on a dark field.
/// # Errors
/// Returns a runtime error or a defocused echo beside the resolved pin.
#[test]
fn parfait_does_not_add_a_second_pin() -> Result<(), String> {
    cases::parfait_diffuse_pin_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Keep the tone inside a resolved low-contrast rim.
/// # Errors
/// Returns a runtime error or a filled pore interior.
#[test]
fn parfait_preserves_a_pore_interior() -> Result<(), String> {
    cases::parfait_pore_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Resolve a dark, thin foreground against a clear shadowed field.
/// # Errors
/// Returns a runtime error or shadow spill from the defocused foreground.
#[test]
fn parfait_keeps_a_clear_shadow_beside_a_pin() -> Result<(), String> {
    cases::parfait_shadow_skirt_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Preserve the resolved silhouette and suppress its defocused ramp.
/// # Errors
/// Returns a runtime error or measurable spill from the defocused ramp.
#[test]
fn parfait_rejects_a_diffuse_bright_ramp() -> Result<(), String> {
    cases::parfait_soft_ramp_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Preserve a clear backdrop when most source frames contain a diffuse skirt.
/// # Errors
/// Returns a runtime error or a tint outside a resolved edge.
#[test]
fn parfait_preserves_clear_backdrop() -> Result<(), String> {
    cases::parfait_shallow_skirt_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Preserve the smooth gap between two separately focused edges.
/// # Errors
/// Returns a runtime error or a contour in the gap.
#[test]
fn parfait_preserves_smooth_gap() -> Result<(), String> {
    cases::parfait_smooth_gap_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Keep resolved detail on both sides of a defocused foreground skirt.
/// # Errors
/// Returns a runtime error or texture borrowed across an occlusion.
#[test]
fn parfait_does_not_lend_focus_to_an_occlusion() -> Result<(), String> {
    cases::parfait_textured_occlusion_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Invalid shape, resource budget and sample count are recoverable errors.
/// # Errors
/// Returns a description if invalid data reached a runtime or was accepted.
#[test]
fn invalid_requests_do_not_produce_a_result() -> Result<(), String> {
    let unavailable = cubecl::Device::Hip(cubecl::device::AmdDevice::default());
    for (width, height, kernel, budget, diagnostic) in [
        (0, 1, 3, 4096, "dimensions"),
        (usize::MAX, 2, 3, 4096, "area"),
        (3, 1, 0, 4096, "kernel size"),
        (3, 1, 3, 1, "working-data budget"),
    ] {
        let result = ParfaitAccumulator::new(&unavailable, width, height, kernel, budget);
        if !matches!(result, Err(error) if error.contains(diagnostic)) {
            return Err(format!("invalid fusion request must report {diagnostic}"));
        }
    }
    let oversize = resize(&unavailable, [3, 1], [5, 1], &[0.0; 9], 1);
    if !matches!(oversize, Err(error) if error.contains("working-data budget")) {
        return Err("resize must reject an over-budget request before runtime setup".to_owned());
    }
    let cpu = cubecl::Device::Cpu(cubecl::cpu::CpuDevice);
    let mut accumulator = ParfaitAccumulator::new(&cpu, 3, 1, 3, 4096)?;
    if !matches!(accumulator.add_frame(&[0.2; 8]), Err(error) if error.contains("sample count"))
        || !matches!(accumulator.add_frame(&[f32::NAN; 9]), Err(error) if error.contains("nonfinite"))
    {
        return Err("invalid frame accepted".to_owned());
    }
    if !matches!(accumulator.finish(), Err(error) if error.contains("no frames")) {
        return Err("empty accumulator produced an image".to_owned());
    }
    Ok(())
}

/// Even a sweep stopping short of focus must not split an aligned contour.
/// # Errors
/// Returns a device failure, halo, or avoidable defocus.
#[test]
fn parfait_retains_partially_focused_edges() -> Result<(), String> {
    cases::parfait_partial_focus_contract(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// A broad texture survives even when the sweep never brings it fully into focus.
/// # Errors
/// Returns a lost signal or a device failure.
#[test]
fn parfait_keeps_soft_texture() -> Result<(), String> {
    cases::soft_texture(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Retain broad, faint contrast despite competing smoother observations.
/// # Errors
/// Returns a fusion failure or insufficient signal.
#[test]
fn parfait_keeps_faint_surfaces() -> Result<(), String> {
    cases::faint_surface(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Include the partial-focus scratch plane in both preflight and allocation.
/// # Errors
/// Returns an incorrect admission decision at either side of the exact limit.
#[test]
fn partial_focus_budget_matches_preflight() -> Result<(), String> {
    let device = cubecl::Device::Hip(cubecl::device::AmdDevice::default());
    for (height, cells) in [(9, 0), (64, 64 * 16), (67, 64 * 16)] {
        let estimate = pancake::job::MemoryEstimate::for_stack(
            [256, height],
            2,
            pancake::config::JobSettings::default(),
        )?;
        let bytes = 256 * height * 72 + cells * 8 * 4 + (3 + 257) * 8;
        if estimate.fusion_bytes != bytes
            || ParfaitAccumulator::new(&device, 256, height, 3, bytes.saturating_sub(1)).is_ok()
        {
            return Err("Parfait preflight and allocation disagree on scratch space.".into());
        }
        let _accumulator = ParfaitAccumulator::new(&device, 256, height, 3, bytes)?;
    }
    Ok(())
}

/// Run the shared skirt mass fixture on CPU.
/// # Errors
/// Returns an unexpected profile or launch error.
#[test]
fn residual_skirt_mass() -> Result<(), String> {
    cases::skirt_mass(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Run the shared nearby texture fixture on CPU.
/// # Errors
/// Returns an unexpected profile or launch error.
#[test]
fn residual_nearby_texture() -> Result<(), String> {
    cases::nearby_texture(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Run the shared backdrop offset fixture on CPU.
/// # Errors
/// Returns an unexpected profile or launch error.
#[test]
fn residual_backdrop_offset() -> Result<(), String> {
    cases::backdrop_offset(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Run the shared competing contours fixture on CPU.
/// # Errors
/// Returns an unexpected profile or launch error.
#[test]
fn residual_competing_contours() -> Result<(), String> {
    cases::competing_contours(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Verify late focus recovery on an asymmetric defocus ramp.
/// # Errors
/// Returns an unexpected shoulder or runtime error.
#[test]
fn residual_asymmetric_ramp() -> Result<(), String> {
    cases::asymmetric_ramp(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}

/// Check the background beside a moderately focused colored silhouette.
/// # Errors
/// Returns a runtime error or excessive foreground spill.
#[test]
fn parfait_limits_broad_color_spill() -> Result<(), String> {
    cases::broad_color_spill(&cubecl::Device::Cpu(cubecl::cpu::CpuDevice))
}
