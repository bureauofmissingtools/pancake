"""CPU checks for the isolated prompt-to-splat worker's geometric and material fits."""

from pathlib import Path

import numpy as np
import pytest
import torch


@pytest.fixture(autouse=True)
def worker_imports(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[1] / "src/bokehforge/review/splat_models")
    )


def test_subdivision_preserves_moments_and_respects_opacity():
    from refine import subdivide

    x = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    scales = np.array([[0.01, 0.06, 0.03], [0.1, 0.2, 0.3]])
    opacity = np.array([0.95, 0.05])
    q = np.tile([1.0, 0.0, 0.0, 0.0], (2, 1))
    sh = np.ones((2, 9, 3))
    points, colors, a, logs, quat = subdivide(
        x, sh, opacity, np.log(scales), q, budget=5
    )
    assert len(points) == 5
    np.testing.assert_allclose(points[0], x[1])
    np.testing.assert_allclose(a[0], opacity[1])
    np.testing.assert_allclose(points[1:].mean(0), x[0], atol=1e-12)
    np.testing.assert_allclose(
        ((points[1:] - x[0]) ** 2 + np.exp(2 * logs[1:])).mean(0), scales[0] ** 2
    )
    assert np.all((a > 0) & (a < 1))
    assert colors.shape == (5, 9, 3) and quat.shape == (5, 4)
    assert len(subdivide(x, sh, opacity, np.log(scales), q, budget=4)[0]) == 2


def test_joint_camera_is_rigid_and_differentiable():
    from bundle import camera_update, soft_support

    twist = torch.tensor([0.01, 0.04, 0.11, 0.02, 0.03, 0.01], requires_grad=True)
    pose = camera_update(torch.eye(4), twist)
    r = pose[:3, :3]
    torch.testing.assert_close(r @ r.T, torch.eye(3))
    pose[1].sum().backward()
    assert torch.isfinite(twist.grad).all()
    pixels = np.full((40, 40, 3), 120, "uint8")
    pixels[4:36, 5:35] = 33
    pixels[15:25, 15:25] = 120
    mask = soft_support(pixels)
    assert mask[20, 20] == 0 and mask[10, 10] == 1 and 0 < mask[4, 22] < 1


def test_bilateral_completion_matches_covariance_and_radiance():
    from harmonics import basis, sampling_directions
    from scipy.spatial.transform import Rotation
    from symmetry import complete, paired

    assert paired("six protrusions")
    assert not paired("A 12 mm object with a curved handle")
    rng = np.random.default_rng(55)
    side = rng.uniform([0.001, -0.21, -0.26], [0.44, 0.21, 0.26], (3000, 3))
    side[:, 0] *= 1.0 + side[:, 1] + side[:, 2]
    xyz = np.concatenate([side, side * [-1, 1, 1]])
    n = len(xyz)
    rot = Rotation.random(n, random_state=rng).as_quat(scalar_first=True)
    logs = rng.normal(0, 0.1, (n, 3))
    sh = rng.normal(0, 0.1, (n, 9, 3))
    p, q, s, _a, c, stats = complete(
        xyz, rot, logs, np.ones(n), sh, np.array([1.0, 0, 0])
    )
    assert stats["applied"]
    np.testing.assert_allclose(p, xyz, atol=1e-5)
    mirror = np.diag([-1, 1, 1])
    u = Rotation.from_quat(q, scalar_first=True).as_matrix()
    cov = (u * np.exp(2 * s[:, None, :])) @ u.transpose(0, 2, 1)
    np.testing.assert_allclose(cov[3000:], mirror @ cov[:3000] @ mirror, atol=1e-5)
    d = sampling_directions(3)
    np.testing.assert_allclose(
        basis(d)[:, :9] @ c[3000:], basis(d @ mirror)[:, :9] @ sh[:3000], atol=1e-5
    )


def test_sheet_and_rod_fibers_are_suppressed():
    from filaments import coverage
    from framing import profile

    assert "three of the" in profile("A device with six prongs")
    assert not profile("A 12 mm compound shape")
    y, z = np.mgrid[-25:26, -25:26]
    sheet = np.column_stack([np.full(y.size, -60), y.ravel(), z.ravel()])
    cube = np.indices((45, 45, 45)).reshape(3, -1).T + [20, -22, -22]
    rod = np.column_stack([np.arange(-60, 60), np.full(120, 56), np.zeros(120)])
    xyz = np.concatenate([sheet, rod, cube])
    support = coverage(
        xyz, np.ones(len(xyz)), [1300, len(sheet) + 60, len(xyz) - len(cube) // 2]
    )
    assert support[0] < 0.1 and support[1] < 0.1 and support[2] > 0.95


def test_support_consensus_rejects_one_irregular_extra_only():
    from framing import pairs
    from repetition import prune

    assert pairs("eight wooden supports") == 0
    assert pairs("8 supports") == 4
    assert pairs("six groups of beads") == 0
    rng = np.random.default_rng(123)
    base = rng.uniform([-0.3, -0.5, 0.32], [0.3, 0.5, 0.5], (10000, 3))
    parts = [
        rng.uniform([0.22, y - 0.035, 0], [0.27, y + 0.035, 0.34], (3200, 3))
        for y in [-0.4, -0.15, 0.10, 0.35]
    ]
    extra = rng.uniform([0.13, 0.452, 0], [0.18, 0.48, 0.34], (1250, 3))
    axis = np.array([1.0, 0, 0])
    x = np.concatenate([base, *parts, extra])
    keep = prune(x, np.ones(len(x)), axis, 0.0, 4)
    assert keep[: -len(extra)].all()
    assert keep[-len(extra) :].mean() < 0.5
    assert prune(x, np.ones(len(x)), axis, 0.0, 5).all()
    y = x[: -len(extra)]
    assert prune(y, np.ones(len(y)), axis, 0.0, 4).all()


def test_panel_projection_preserves_visible_mean():
    from harmonics import basis, sampling_directions
    from studio import project

    views = sampling_directions(64).astype("f")
    normal = views[:24].copy()
    visibility = np.maximum(0, normal @ views.T)
    rgb = np.full((len(normal), 3), 0.6, "f")
    opening = np.ones(len(normal))
    c = project(normal, opening, rgb, views, visibility, "Brass")
    y = basis(-views)
    signal = y @ c
    weighted = (signal * visibility[:, :, None]).sum(1) / visibility.sum(
        1, keepdims=True
    )
    np.testing.assert_allclose(weighted, 0, atol=1e-6)
    assert np.std(signal) > 0.018
    assert np.std(
        y @ project(normal, opening, rgb, views, visibility, "Matte")
    ) < 0.5 * np.std(signal)


def test_dense_correspondences_keep_distinct_materials():
    from correspondence import transfer

    keys = torch.eye(2).repeat_interleave(10, dim=0)
    rgb = torch.tensor([[0.83, 0.33, 0.18], [0.35, 0.35, 0.35]]).repeat_interleave(
        10, dim=0
    )
    ref = keys, rgb, torch.ones(len(keys))
    query = torch.tensor([[1.0, 0.0], [0.0, 1.0], [0.0, 0.0]])
    input_rgb = torch.full((3, 3), 0.62)
    diff, w = transfer(ref, (query, input_rgb, torch.ones(3)))
    assert w[0] > 0.9 and w[1] > 0.9 and w[2] == 0
    assert diff[0, 0] - diff[0, 1] > 0.42
    assert diff[1].std() < 1e-6
    absent = (keys, rgb, torch.zeros(len(keys)))
    assert transfer(absent, ref)[1].sum() == 0


def test_registration_preserves_unsupported_silhouette():
    from fresco import target

    image = np.random.default_rng(14).random((128, 128, 3), dtype=np.float32)
    mask = np.zeros((128, 128), "f")
    mask[20:100, 30:90] = 1
    same, weight = target(image, mask, image)
    np.testing.assert_allclose(same, image, atol=1e-5)
    assert np.mean(weight[26:94, 36:84]) > 0.99
    new, weight = target(image, mask, 1 - image)
    np.testing.assert_array_equal(new[mask == 0], image[mask == 0])
    assert weight.max() <= 1 and weight.min() >= 0


def test_lens_aligns_a_rectangular_image_without_stretching():
    import lens
    from PIL import Image

    mask = np.zeros((lens.SIDE, lens.SIDE), "f")
    mask[360:780, 160:1000] = 1.0
    source = np.full((900, 1500, 3), 166, "uint8")
    source[250:750, 175:1175] = 25
    result = lens.reframe(Image.fromarray(source), mask)
    assert result.shape == (*mask.shape, 3)
    assert np.mean((result[:, :, 0] < 0.3) != (mask > 0.5)) < 0.004


def test_visibility_drives_subdivision():
    from refine import subdivide

    xyz = np.eye(3)
    scales = np.full_like(xyz, 0.04)
    result = subdivide(
        xyz,
        np.zeros((3, 9, 3)),
        np.ones(3) * 0.7,
        np.log(scales),
        np.tile([1.0, 0, 0, 0], (3, 1)),
        budget=6,
        priority=np.array([0.0, 0.05, 0.0]),
    )
    assert len(result[0]) == 6
    np.testing.assert_allclose(result[0][-4:].mean(0), xyz[1], atol=1e-7)


def test_motion_ignores_flat_and_occluded_regions():
    from aperture import motion

    rgb = np.ones((128, 128, 3), "f") * 0.7
    mask = np.ones((128, 128), "f")
    np.testing.assert_allclose(motion(rgb, rgb, mask), 0)
    noise = np.random.default_rng(4).random(rgb.shape, dtype=np.float32)
    hidden = motion(noise, np.roll(noise, 3, 0), mask * 0)
    np.testing.assert_allclose(hidden, 0)


def test_extinction_includes_dark_inclusions_and_handles_dense_columns():
    from extinction import column, material, optical_depth

    xyz = np.indices((70, 70, 1)).reshape(3, -1).T.astype("f")
    alpha = np.full(len(xyz), 0.9, "f")
    dc = np.ones_like(xyz) * 0.6
    dc[:600] = -1.7
    assert material(xyz, alpha, dc, "polished wood") is None
    support, t = material(xyz, alpha, dc, "thin translucent paper")
    assert support[:600].mean() > 0.8 and t[:600].max() < 0.1 and t[600:].mean() > 0.7
    assert material(xyz, alpha, dc, "clear glass")[1].max() < 0.25
    p = torch.tensor([[0.5, 0.5, 1.0], [3.0, 3.0, 2.0]])
    depth = torch.arange(4, dtype=torch.float32).reshape(2, 2)
    torch.testing.assert_close(
        column(p, (torch.eye(4)[None], torch.eye(3)[None]), depth),
        torch.tensor([0.0, 3.0]),
    )
    tau = torch.tensor([0.0, 0.1, 1.0, 15.0, 32.0])
    torch.testing.assert_close(optical_depth(1 - torch.exp(-0.08 * tau), 0.08), tau)
    assert torch.isfinite(optical_depth(torch.ones(1), 1.0)).all()


@pytest.mark.parametrize("degree", [2, 3])
def test_angular_irradiance_reverses_with_the_surface(degree):
    from bounce import irradiance, modulation
    from harmonics import basis, sampling_directions

    n = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, -1.0]])
    directions = sampling_directions(48)
    vis = np.array([directions[:, 2] > 0.0])
    flux = irradiance(n, vis, np.array([0, 0]), directions)
    np.testing.assert_allclose(flux, [[1, 0], [0, 1]], atol=1e-6)
    coeff = modulation(n, flux, degree)
    np.testing.assert_allclose(coeff[1], coeff[0], atol=1e-6)
    gains = coeff @ basis(-n)[:, : coeff.shape[1]].T
    np.testing.assert_allclose(gains, [[1, 0.13], [1, 0.13]], atol=1.0e-6)


def test_surface_camera_preference():
    from anchor import preference, scatter

    mass = torch.tensor([[9.0, 9.0, 1.0], [0.0, 0.0, 0.0]])
    quality = preference(mass)
    assert quality[0, 2] < 0.2
    assert torch.equal(quality[0, :2], torch.ones(2))
    assert torch.equal(quality[1], torch.ones(3))
    values = torch.zeros(2, 3, 4)
    values[0, 0, :] = 4
    values[0, 1, 3] = 4
    torch.testing.assert_close(scatter(values), torch.tensor([0.5, 0.0]))


def test_smooth_registration_keeps_interior_detail_and_protects_silhouettes():
    from fresco import aligned

    support = np.zeros((180, 180), "f")
    support[35:145, 35:145] = 1
    frame = 0.6 - 0.35 * support[..., None] * np.ones(3, "f")
    detail = 0.07 * np.sin(np.indices(support.shape)[0] * 1.4).astype("f")
    edit = frame + (detail * support)[..., None]
    out, w = aligned(frame, support, edit, frame, np.zeros_like(support))
    assert w[60:120, 60:120].mean() > 0.7
    assert out[60:120, 60:120, 0].std() > 0.031
    np.testing.assert_array_equal(out[support == 0], frame[support == 0])
    assert not w[support == 0].any()


def test_slopes_match_tilted_plane_perspective():
    from chisel import penalty, slopes

    r = torch.arange(64) + 0.5 - 32
    pose = (
        None,
        torch.tensor([[[120, 0, 32], [0, 120, 32], [0, 0, 1]]], dtype=torch.float32),
    )
    normal = torch.tensor([0.35, 0.22, 0.9]).expand(64, 64, 3)
    target = slopes(normal, pose)
    plane = 1 / (0.9 - 0.35 * r[None] / 120 + 0.22 * r[:, None] / 120)
    assert (
        penalty(plane, pose, target, 2)
        < penalty(torch.ones_like(plane), pose, target, 2) * 0.45
    )
    assert penalty(plane, pose, target, 4) < penalty(1 / plane, pose, target, 4) * 0.24


def test_photo_stages_use_the_same_subject_and_each_generated_pose(tmp_path):
    import base64
    import io
    import json
    from types import SimpleNamespace

    from photography import MODEL, SIZE, run
    from PIL import Image

    request = tmp_path / "request.json"
    payload = {"job": {"prompt": "A test subject", "seed": 123}}
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6)).save(buffer, format="PNG")
    response = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(buffer.getvalue()))],
        usage=SimpleNamespace(model_dump=lambda **_: {"input_tokens": 80, "output_tokens": 1234}),
    )
    calls = []

    def generate(**kwargs):
        assert kwargs["model"] == MODEL and kwargs["size"] == SIZE
        assert kwargs["n"] == 1 and "A test subject" in kwargs["prompt"]
        calls.append("studio")
        return response

    interrupted = False

    def edit(**kwargs):
        nonlocal interrupted
        reference, pose = kwargs["image"]
        assert Path(reference.name) == tmp_path / "studio.png"
        assert Path(pose.name) == tmp_path / f"guide-{len(calls) - 1}.png"
        assert kwargs["model"] == MODEL and "A test subject" in kwargs["prompt"]
        assert reference.read() and pose.read()
        if len(calls) == 4 and not interrupted:
            interrupted = True
            raise ConnectionError("interrupted edit")
        calls.append("view")
        return response

    client = SimpleNamespace(images=SimpleNamespace(generate=generate, edit=edit))
    run(client, request, "studio", payload)
    payload = json.loads(request.read_text())
    assert payload["job"]["image_api"]["actual_size"] == [8, 6]
    assert payload["job"]["image_api"]["usage"]["output_tokens"] == 1234
    assert payload["job"]["seed"] == 123
    for i in range(8):
        (tmp_path / f"guide-{i}.png").write_bytes(buffer.getvalue())
    # Re-enter after the studio image and three edits have been committed.
    run(client, request, "studio", payload)
    with pytest.raises(ConnectionError, match="interrupted edit"):
        run(client, request, "views", payload)
    (tmp_path / "edit-3.pending").write_bytes(b"interrupted")
    run(client, request, "views", payload)
    assert not (tmp_path / "edit-3.pending").exists()
    assert calls == ["studio"] + ["view"] * 8
    assert len(list(tmp_path.glob("edit-*.png"))) == 8


def test_cache_detects_interrupted_setup_and_missing_weights(tmp_path, monkeypatch):
    from runtime import (
        IMAGE_PACKAGES,
        NORMAL_FILES,
        NORMAL_REPO,
        TRIPO_COMPONENTS,
        TRIPO_REPO,
        ModelRuntime,
    )

    hub = tmp_path / "shared hub"
    for repo, names in ((NORMAL_REPO, NORMAL_FILES), (TRIPO_REPO, TRIPO_COMPONENTS)):
        for name in names:
            path = hub / repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")

    def lookup(repo, *, revision, local_files_only, token):
        assert local_files_only and token is False
        return str(hub / repo)

    monkeypatch.setattr("huggingface_hub.snapshot_download", lookup)
    runtime = ModelRuntime(tmp_path / "store")
    monkeypatch.delenv("BOKEHFORGE_GSPLAT_EXTENSION", raising=False)
    assert runtime.needs_setup()
    for missing in runtime.missing():
        path = Path(missing)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    runtime.prepared_extension.parent.mkdir(parents=True)
    runtime.prepared_extension.touch()
    assert runtime.needs_setup()
    runtime.client_python.parent.mkdir(parents=True)
    runtime.client_python.touch()
    runtime.client_stamp.write_text(" ".join(IMAGE_PACKAGES))
    for name in ("openai", "agents", "PIL"):
        path = runtime.client / "lib/python3.12/site-packages" / name / "__init__.py"
        path.parent.mkdir(parents=True)
        path.touch()
    assert not runtime.needs_setup()
    for marker in (runtime.pending_models, runtime.pending_python):
        marker.touch()
        assert runtime.needs_setup()
        marker.unlink()
    other = ModelRuntime(tmp_path / "other store")
    assert other.snapshots() == runtime.snapshots()
    assert other.code != runtime.code
    assert runtime.job_settings()["weights"] == str(hub / TRIPO_REPO)
    (hub / NORMAL_REPO / "model_index.json").unlink()
    assert runtime.needs_setup()


def test_fourth_order_highlights_move_while_preserving_visible_mean():
    from harmonics import fourth_order_basis, sampling_directions
    from material import response

    views = sampling_directions(96).astype("f")
    normals = views[:4]
    weights = np.maximum(normals @ views.T, 0)
    weights[-1] = 0
    design = fourth_order_basis(-views).astype("f")
    fit = response(
        normals, np.tile([0.5, 0.7, 0.2], (4, 1)).astype("f"),
        np.full(4, 0.21, "f"), np.ones(4, "f"), views, weights,
        metallic=False, film=True, design=design,
    )
    assert fit.shape == (4, 25, 3) and np.any(fit[:, 16:])
    delta = design @ fit
    assert np.isfinite(delta).all()
    assert np.max(np.ptp(delta, axis=1)) > 0.1
    np.testing.assert_allclose((delta * weights[:, :, None]).sum(1), 0, atol=1e-5)


def test_hollow_preserves_rim_and_closed_end():
    from volume import hollow

    # A cylinder with dense interior support at the opening.
    angle = np.arange(32) * (2 * np.pi / 32)
    ring = np.column_stack([20 * np.cos(angle), 20 * np.sin(angle)])
    rim = np.column_stack([np.tile(ring, (201, 1)), np.repeat(np.arange(201), 32)])
    center = np.zeros((201, 3))
    center[:, 2] = np.arange(201)
    points = np.vstack([rim, center, center[:16]])
    count = len(points)
    scene = (points, np.zeros((count, 9, 3)), np.ones(count), np.zeros_like(points),
             np.tile([1, 0, 0, 0], (count, 1)))
    assert hollow(scene, "solid rod") is scene
    result = hollow(scene, "tube with an open end")
    kept = result[0]
    assert all(len(array) == len(kept) for array in result)
    np.testing.assert_array_equal(kept[:len(rim)], rim)
    assert not np.any((kept == center[0]).all(1))
    assert np.any((kept == center[-1]).all(1))


def test_blender_studio_favors_diffuse_pigment():
    from photography import studio_prompt

    assert "directional lighting" in studio_prompt("a brass bead")
    text = studio_prompt("a brass bead", blender=True)
    assert "a brass bead" in text and "diffuse light tent" in text
    assert "directional lighting" not in text
