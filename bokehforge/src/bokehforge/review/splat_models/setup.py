"""Prepare and run Stackroom's pinned prompt-to-splat generator."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.request import urlopen
from zipfile import ZipFile

from endpoint import DEFAULT_BASE_URL, client_environment
from filelock import FileLock, Timeout
from runtime import (
    IMAGE_PACKAGES,
    NORMAL_DIGESTS,
    NORMAL_FILES,
    NORMAL_REPO,
    NORMAL_REVISION,
    TRIPO_COMPONENTS,
    TRIPO_MODULES,
    TRIPO_REPO,
    TRIPO_REVISION,
    TRIPO_SOURCE,
    TRIPO_SOURCE_REVISION,
    ModelRuntime,
    atomic_json,
    cached_snapshot,
    retry,
    sha256,
    stage,
)


def install_weights(label, repo, revision, files, digests):
    from huggingface_hub import hf_hub_download, snapshot_download

    folder = cached_snapshot(repo, revision, files)
    if folder is None:
        stage(f"Downloading {label}")
        folder = Path(
            snapshot_download(
                repo,
                revision=revision,
                token=False,
                allow_patterns=[*files, "LICENSE*"],
            )
        )
    stage(f"Verifying {label} weights")
    for name, expected in digests.items():
        path = folder / name
        if path.is_file() and sha256(path) == expected:
            continue
        # A cached blob may have been truncated after download.
        stage(f"Repairing {label} weight file {name}")
        path = Path(
            hf_hub_download(
                repo, name, revision=revision, token=False, force_download=True
            )
        )
        if sha256(path) != expected:
            raise ValueError(f"Digest mismatch for {name}")


def prepare(runtime):
    install_weights(
        "Marigold",
        NORMAL_REPO,
        NORMAL_REVISION,
        NORMAL_FILES,
        NORMAL_DIGESTS,
    )
    install_weights(
        "TripoSplat",
        TRIPO_REPO,
        TRIPO_REVISION,
        TRIPO_COMPONENTS,
        TRIPO_COMPONENTS,
    )
    stage("Installing TripoSplat inference code")
    code = runtime.code
    code.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=code) as staging:
        for name, expected in TRIPO_MODULES.items():
            destination = code / name
            if destination.is_file() and sha256(destination) == expected:
                continue
            url = f"https://raw.githubusercontent.com/{TRIPO_SOURCE}/{TRIPO_SOURCE_REVISION}/{name}"
            pending = Path(staging) / name
            with urlopen(url, timeout=60) as response:
                pending.write_bytes(response.read())
            if sha256(pending) != expected:
                raise ValueError(f"Digest mismatch for {name}")
            pending.replace(destination)
    if missing := runtime.missing():
        raise FileNotFoundError(
            f"The pinned runtime is incomplete. Missing {missing[0]}"
        )
    print("Prepared the pinned Hugging Face snapshots and TripoSplat inference code")


# NVIDIA CUDA 12.5.1 redistributable manifest.
CUDA_COMPONENTS = {
    "nvcc": (
        "12.5.82",
        "ded05fe3c8d075c6c1bf892005d3c50bde3eceaa049b879fcdff6158e068e3be",
    ),
    "cudart": (
        "12.5.82",
        "2e92179494712a41e9ba979ac81909cccbc7cbbadac9c3e0fd217fd410270df5",
    ),
    "cccl": (
        "12.5.39",
        "837c4e27939478ffa3d2ad18f9a109b83c05afbe891769732c5c615e53081fc1",
    ),
}

UV_WHEEL = (
    "https://files.pythonhosted.org/packages/c2/d4/769cfcf65177efd076a2eae04bcf0c8dd472ec76c564d31e69f01e071964/"
    "uv-0.6.4-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
)
UV_DIGEST = "9bddf058398fc3ac5826294223869d0afb30f7494063d8117bd3402c993cfd12"


def download_checked(url, destination, digest, label):
    stage(label)
    with urlopen(url, timeout=60) as response, destination.open("wb") as output:
        size = int(response.headers.get("Content-Length", 0))
        last = monotonic()
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
            if size and monotonic() - last >= 1:
                stage(f"{label} ({output.tell() / size:.0%})")
                last = monotonic()
    if sha256(destination) != digest:
        raise ValueError(f"Digest mismatch for {destination.name}")


def package_installer(directory):
    if existing := shutil.which("uv"):
        return existing
    destination = directory / "uv-0.6.4"
    if not (destination / "uv").is_file():
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory) as work:
            work = Path(work)
            wheel = work / "uv.whl"
            download_checked(
                UV_WHEEL, wheel, UV_DIGEST, "Downloading the Python package installer"
            )
            staged = work / "installer"
            staged.mkdir()
            with ZipFile(wheel) as archive:
                for member in (
                    "uv-0.6.4.data/scripts/uv",
                    "uv-0.6.4.dist-info/licenses/LICENSE-APACHE",
                    "uv-0.6.4.dist-info/licenses/LICENSE-MIT",
                ):
                    with (
                        archive.open(member) as source,
                        (staged / Path(member).name).open("wb") as output,
                    ):
                        shutil.copyfileobj(source, output)
            (staged / "uv").chmod(0o755)
            staged.rename(destination)
    return str(destination / "uv")


def install_toolkit(destination):
    with TemporaryDirectory(prefix=".cuda-", dir=destination.parent) as work:
        work = Path(work)
        toolkit = work / "toolkit"
        for name, (version, digest) in CUDA_COMPONENTS.items():
            label = f"Downloading CUDA {name}"
            component = f"cuda_{name}"
            prefix = f"{component}-linux-x86_64-{version}-archive"
            url = f"https://developer.download.nvidia.com/compute/cuda/redist/{component}/linux-x86_64/{prefix}.tar.xz"
            archive = work / f"{prefix}.tar.xz"
            download_checked(url, archive, digest, label)
            with tarfile.open(archive) as release:
                release.extractall(work, filter="data")
            for part in ("bin", "include", "lib", "nvvm"):
                if (work / prefix / part).is_dir():
                    shutil.copytree(
                        work / prefix / part,
                        toolkit / part,
                        dirs_exist_ok=True,
                        symlinks=True,
                    )
        toolkit.rename(destination)


def check_cuda():
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(
            "Stackroom needs a CUDA-capable NVIDIA GPU and a working host driver."
        )
    major, minor = torch.cuda.get_device_capability()
    os.environ.setdefault("TORCH_CUDA_ARCH_LIST", f"{major}.{minor}")


def installer_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}


def install_python(runtime):
    python = runtime.managed_python
    runtime.pending_python.parent.mkdir(parents=True, exist_ok=True)
    runtime.pending_python.touch()
    uv = package_installer(runtime.pending_python.parent)
    stage("Installing the pinned CUDA Python environment")
    if not python.is_file():
        subprocess.run(
            [uv, "venv", "--python", "3.11.9", str(python.parent.parent)],
            env=installer_env(),
            check=True,
        )
    command = [
        uv,
        "pip",
        "sync",
        "--color",
        "never",
        "--python",
        str(python),
        str(Path(__file__).with_name("requirements-linux-cu124.txt")),
    ]
    with subprocess.Popen(
        command,
        env=installer_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        for line in process.stdout:
            message = line.strip()
            if re.fullmatch(
                r"(?:Downloading|Downloaded) [\w.-]+(?: \([\d.]+ [KMGT]?i?B\))?",
                message,
            ):
                stage(f"{message} for the CUDA Python environment")
            elif re.match(
                r"(?:Resolved|Prepared|Installed|Audited) \d+ packages?\b", message
            ):
                stage(message)
            print(line, end="", flush=True)
        if code := process.wait():
            raise subprocess.CalledProcessError(code, command)
    runtime.pending_python.unlink()


def install_client(runtime):
    """Keep the network client isolated from Torch and the CUDA package pins."""
    stage("Installing the OpenAI image client")
    uv = package_installer(runtime.client.parent)
    if not runtime.client_python.is_file():
        subprocess.run(
            [uv, "venv", "--python", sys.executable, str(runtime.client)],
            env=installer_env(),
            check=True,
        )
    command = [
        uv,
        "pip",
        "install",
        "--python",
        str(runtime.client_python),
        *IMAGE_PACKAGES,
    ]
    with subprocess.Popen(
        command,
        env=installer_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            if re.match(r"(Downloading|Downloaded|Installed|Resolved|Prepared) ", line):
                stage(line.strip())
        if code := process.wait():
            raise subprocess.CalledProcessError(code, command)
    subprocess.run(
        [runtime.client_python, "-c", "import agents, openai; from PIL import Image"],
        env=installer_env(),
        check=True,
    )
    runtime.client_stamp.write_text(" ".join(IMAGE_PACKAGES))


def bootstrap(runtime):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("Automatic generation setup requires a Linux x86-64 CUDA host.")
    if runtime.pending_python.exists() or (runtime.managed and runtime.missing()):
        install_python(runtime)
    if not runtime.python.is_file():
        raise FileNotFoundError(
            f"The configured CUDA Python executable is missing: {runtime.python}"
        )

    command = [
        str(runtime.python),
        str(Path(__file__).resolve()),
        str(runtime.archive),
        "--store",
        str(runtime.store),
        "--python",
        str(runtime.python),
    ]
    env = runtime.environment()
    stage("Checking the NVIDIA CUDA driver")
    probe = subprocess.run([*command, "--probe"], env=env, check=False)
    if (
        probe.returncode == 127
        and not runtime.managed
        and not runtime.managed_python.is_file()
    ):
        # A configured launcher may provide driver libraries and delegate to
        # the archive's managed Python. Keep it in use after repairing its target.
        install_python(runtime)
        stage("Rechecking the NVIDIA CUDA driver")
        probe = subprocess.run([*command, "--probe"], env=env, check=False)
    if probe.returncode:
        raise RuntimeError(
            f"The CUDA Python probe failed (exit {probe.returncode}). See the job log for the launcher or driver error."
        )
    if not runtime.client_ready():
        install_client(runtime)
    if runtime.missing() or runtime.pending_models.exists():
        runtime.pending_models.parent.mkdir(parents=True, exist_ok=True)
        runtime.pending_models.touch()
        env["HF_HUB_OFFLINE"] = os.environ.get("HF_HUB_OFFLINE", "0")
        # Hub uses tqdm for both HTTP and Xet byte callbacks. Enable these even on
        # the job pipe and terminate the stage before any terminal cursor escapes.
        env.update(
            HF_HUB_DISABLE_XET="1",
            HF_HUB_DOWNLOAD_TIMEOUT="90",
            TQDM_POSITION="-1",
            TQDM_MININTERVAL="1",
            TQDM_BAR_FORMAT="STACKROOM_STAGE {desc} ({n_fmt}/{total_fmt}{unit})\n",
        )
        subprocess.run([*command, "--models"], env=env, check=True)
        runtime.pending_models.unlink()
    if not runtime.environment().get("BOKEHFORGE_GSPLAT_EXTENSION"):
        if not runtime.cuda_home():
            runtime.toolkit.parent.mkdir(parents=True, exist_ok=True)
            install_toolkit(runtime.toolkit)
        stage("Preparing the gsplat CUDA extension")
        compile_command = [*command, "--compile"]
        env = {**runtime.environment(), "VERBOSE": "1", "NINJA_STATUS": "[%f/%t] "}
        with subprocess.Popen(
            compile_command,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as process:
            for line in process.stdout:
                if progress := re.match(r"\[(\d+/\d+)\] ", line):
                    stage(f"Compiling the gsplat CUDA extension ({progress.group(1)})")
                print(line, end="", flush=True)
            if code := process.wait():
                raise subprocess.CalledProcessError(code, compile_command)


def compile_extension(runtime):
    check_cuda()
    destination = runtime.prepared_extension
    destination.parent.mkdir(parents=True, exist_ok=True)
    # An interrupted build can leave a PyTorch lock. Keep each attempt isolated.
    with TemporaryDirectory(prefix=".building-", dir=destination.parent) as build:
        os.environ["TORCH_EXTENSIONS_DIR"] = build
        from gsplat.cuda._backend import _C

        if _C is None:
            raise RuntimeError("The gsplat CUDA extension could not be loaded.")
        Path(_C.__file__).replace(destination)


def ensure_setup(runtime):
    if not runtime.needs_setup():
        return
    try:
        runtime.archive.mkdir(parents=True, exist_ok=True)
        with FileLock(runtime.archive / ".stackroom-setup.lock", timeout=0):
            if runtime.needs_setup():
                stage("Setting up asset generation")
                bootstrap(runtime)
    except Timeout as exc:
        raise RuntimeError(
            "Another Stackroom job is setting up this model archive"
        ) from exc


def generate(runtime, request, *, studio_only=False):
    payload = json.loads(request.read_text(encoding="utf-8"))
    job = payload["job"]
    blender_job = job.get("asset_type") == "blender"
    if studio_only and not blender_job:
        raise ValueError("Studio scheduling requires a Blender request")
    if blender_job:
        from bokehforge.review.cycles import blender
        from bokehforge.review.splat_models import blend

        executable = shutil.which(blender())
        if not executable:
            raise RuntimeError("Install Blender on the Stackroom host or set BLENDER to its executable.")
    endpoint = payload.get(
        "openai_base_url", os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL
    )
    api_env = client_environment(os.environ, endpoint)

    if blender_job and (payload.get("studio_digest") or not payload.get("completed_steps")):
        import fcntl
        from bokehforge.review.splat_models import native_job

        if not payload.get("studio_digest"):
            runtime.archive.mkdir(parents=True, exist_ok=True)
            with (runtime.archive / ".stackroom-construction.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if not runtime.client_ready():
                    retry("Blender client setup", lambda: install_client(runtime))
            api_env.update(PYTHONUNBUFFERED="1", PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
            native_job.generate(runtime, request, payload, executable, api_env)
        if not studio_only:
            native_job.publish(request.parent, payload)
        return 0

    if blender_job and payload.get("construction"):
        # Resume previously validated array checkpoints without executing any old plan.
        from bokehforge.review.splat_models import assembly
        if not studio_only:
            assembly.pack(request.parent, payload, executable)
        return 0

    def prepare_job():
        ensure_setup(runtime)
        return runtime.job_settings()

    job["model_paths"] = retry("model setup", prepare_job)
    atomic_json(request, payload)
    api_env.update(PYTHONUNBUFFERED="1", PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
    gpu_env = runtime.environment()
    client = Path(__file__).with_name("photography.py").resolve()
    worker = Path(__file__).with_name("worker.py").resolve()
    steps = (
        ("studio", "studio photograph", runtime.client_python, client, api_env),
        ("shape", "3D reconstruction", runtime.python, worker, gpu_env),
        ("views", "pose photographs", runtime.client_python, client, api_env),
        ("fit", "surface fitting", runtime.python, worker, gpu_env),
    )
    if blender_job:
        # The native material will be shaded by Cycles. Stop before the
        # additional image edits and directional radiance fit for PLYs.
        steps = steps[:1 if studio_only else 2]
    # Commit a checkpoint only after the child has closed all its outputs.
    # The studio child adds the image prompt and API receipt to the request.
    for index, (mode, label, python, script, env) in enumerate(steps, 1):
        if index <= payload.get("completed_steps", 0):
            continue
        command = [python, script, request, mode]
        try:
            retry(label, partial(subprocess.run, command, env=env, check=True))
        except subprocess.CalledProcessError as exc:
            return exc.returncode
        payload = json.loads(request.read_text(encoding="utf-8"))
        payload["completed_steps"] = index
        atomic_json(request, payload)
    if studio_only:
        return 0
    if blender_job:
        blend.generate(request.parent, payload["job"], executable)
        return 0
    (request.parent / "scaffold.npz").unlink(missing_ok=True)
    for guide in request.parent.glob("guide-*.png"):
        guide.unlink()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--studio-only", action="store_true", help=argparse.SUPPRESS)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--generate", type=Path, metavar="REQUEST")
    for mode in ("models", "probe", "compile"):
        modes.add_argument(f"--{mode}", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    store = args.store or args.archive
    if store is None:
        parser.error("specify an archive or --store")
    runtime = ModelRuntime(store, archive=args.archive, python=args.python)
    if args.models:
        prepare(runtime)
    elif args.probe:
        check_cuda()
    elif args.compile:
        compile_extension(runtime)
    elif args.generate:
        return generate(runtime, args.generate.resolve(), studio_only=args.studio_only)
    else:
        ensure_setup(runtime)


if __name__ == "__main__":
    raise SystemExit(main())
