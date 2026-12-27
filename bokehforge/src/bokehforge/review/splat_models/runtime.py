"""Pin Stackroom's prompt-to-splat models and resolve the offline CUDA runtime."""

import importlib.util
import json
import os
import time
from hashlib import file_digest
from hashlib import sha256 as hash_bytes
from pathlib import Path

NORMAL_REPO = "prs-eth/marigold-normals-v1-1"
NORMAL_REVISION = "09cfdd258cb281fa006cf1afcd2284376d16687d"
NORMAL_DIGESTS = {
    "unet/diffusion_pytorch_model.fp16.safetensors": "e90ff52ea6b56275a633cab0138ef8448fb5cffc9c1f283fb13520233b46d947",
    "text_encoder/model.fp16.safetensors": "bc1827c465450322616f06dea41596eac7d493f4e95904dcb51f0fc745c4e13f",
    "vae/diffusion_pytorch_model.fp16.safetensors": "3e4c08995484ee61270175e9e7a072b66a6e4eeb5f0c266667fe1f45b90daf9a",
}
NORMAL_FILES = (
    *NORMAL_DIGESTS,
    "model_index.json",
    "scheduler/scheduler_config.json",
    "text_encoder/config.json",
    "unet/config.json",
    "vae/config.json",
    "tokenizer/merges.txt",
    "tokenizer/vocab.json",
    "tokenizer/special_tokens_map.json",
    "tokenizer/tokenizer_config.json",
)


TRIPO_REPO = "VAST-AI/TripoSplat"
TRIPO_REVISION = "56a96e603204ec410c4da60c13ea4fa09a2169a9"
TRIPO_SOURCE = "VAST-AI-Research/TripoSplat"
TRIPO_SOURCE_REVISION = "d8db9e018b413dd9c4a9fe22463781bf98e8e68d"
TRIPO_MODULES = {
    "LICENSE": "9bca624970eb854fb4391320d52f91af0b4965970b309abed48d7159f9a262b9",
    "model.py": "e8cb5aaa95c5cb4907b37621c3f8148965131b7703ed52178edffdeabdf5b623",
    "triposplat.py": "df17e9648f6e12988837311a207f06d24e302e5526632bc7d1596b68b8c89a35",
}
TRIPO_COMPONENTS = {
    "background_removal/birefnet.safetensors": "9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154",
    "clip_vision/dino_v3_vit_h.safetensors": "a29ef35101a16966972a0d50732a6f3a608ff7cfffb2afa9bbe9007cb842cc53",
    "diffusion_models/triposplat_fp16.safetensors": "c870b97ac1d6bc9177608a5ec625e19ef9f3c5019aa68f64b0fb7803abcd6d20",
    "vae/flux2-vae.safetensors": "d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5",
    "vae/triposplat_vae_decoder_fp16.safetensors": "ed0d0c3d43b599e326845d0ec70f3cf77be9a55e2d97627ac3b34d2830763cc8",
}
WEIGHTS = {NORMAL_REPO: NORMAL_REVISION, TRIPO_REPO: TRIPO_REVISION}
IMAGE_PACKAGES = ("openai==3.68.0", "openai-agents==0.30.0", "pillow==13.0.0")
VIEW_COUNT = 8
MAX_GAUSSIANS = 2_200_000
EXPORT_SETTINGS = {
    "foreground": "all",
    "foreground_matte": False,
    "minimum_opacity_logit": -5.4,
    "max_gaussians": MAX_GAUSSIANS,
    "max_sh_degree": 4,
    "maximum_relative_sigma": 0.072,
}


def stage(message):
    print(f"STACKROOM_STAGE {message}", flush=True)


def retry(label, operation, *, attempts=3, report=stage, wait=time.sleep):
    """Retry a failed step with bounded backoff. A server stop wakes the wait."""
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except Exception:
            if attempt == attempts:
                raise
            delay = 2 ** (attempt - 1)
            report(f"Retrying {label} in {delay}s (attempt {attempt + 1}/{attempts})")
            if wait(delay):
                raise


def atomic_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pending.replace(path)


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load_cached_extension():
    if path := os.environ.get("BOKEHFORGE_GSPLAT_EXTENSION"):
        import gsplat

        spec = importlib.util.spec_from_file_location("gsplat_cuda", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        gsplat.csrc = module


def cached_snapshot(repo, revision, files):
    """Ask the Hub for this revision, accepting only a complete local snapshot."""
    # The isolated image client also imports runtime, without the Hub dependency.
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        folder = Path(
            snapshot_download(
                repo, revision=revision, local_files_only=True, token=False
            )
        )
    except LocalEntryNotFoundError:
        return None
    # Snapshots can be partial when another application downloaded a subset.
    for name in files:
        path = folder / name
        if not path.is_file() or not path.stat().st_size:
            return None
    return folder


class ModelRuntime:
    def __init__(self, store, archive=None, python=None):
        config_path = store / "runtime.json"
        config = (
            json.loads(config_path.read_text(encoding="utf-8"))
            if config_path.is_file()
            else {}
        )
        root = (
            Path(archive or config.get("archive") or store / "models")
            .expanduser()
            .resolve()
        )
        base = root / "macro-splats/dependencies"
        follow = root / "macro-splat-followup/dependencies"
        self.store = store
        self.archive = root
        self.client = base / "stackroom-images"
        self.client_python = self.client / "bin/python"
        self.client_stamp = self.client / "ready"
        self.code = follow / "TripoSplat/code"
        self.managed = not (python or config.get("python"))
        self.managed_python = base / "model-env/bin/python"
        self.pending_python = base / ".stackroom-python-pending"
        self.python = Path(
            python or config.get("python") or self.managed_python
        ).expanduser()
        self.toolkit = base / "cuda-12.5.1"
        key = hash_bytes(str(self.python.absolute()).encode()).hexdigest()[:16]
        self.prepared_extension = (
            base / "stackroom-gsplat-1.5.2" / key / "gsplat_cuda.so"
        )
        self.pending_models = follow / ".stackroom-models-pending"
        cached_extension = base / "cuda-extensions/gsplat_cuda/gsplat_cuda.so"
        self.extension = config.get(
            "gsplat_extension", cached_extension if cached_extension.is_file() else None
        )

    def needs_setup(self):
        return bool(
            not self.client_ready()
            or self.missing()
            or self.pending_python.exists()
            or self.pending_models.exists()
            or not self.environment().get("BOKEHFORGE_GSPLAT_EXTENSION")
        )

    def cuda_home(self):
        home = os.getenv("CUDA_HOME") or os.getenv("CUDA_PATH")
        if home and (Path(home) / "bin/nvcc").is_file():
            return Path(home)
        if (self.toolkit / "bin/nvcc").is_file():
            return self.toolkit
        return None

    def client_ready(self):
        return (
            self.client_python.is_file()
            and self.client_stamp.is_file()
            and self.client_stamp.read_text() == " ".join(IMAGE_PACKAGES)
            and all(
                any(
                    self.client.glob(f"lib/python*/site-packages/{package}/__init__.py")
                )
                for package in ("openai", "agents", "PIL")
            )
        )

    def snapshots(self):
        return {
            "normals": cached_snapshot(NORMAL_REPO, NORMAL_REVISION, NORMAL_FILES),
            "weights": cached_snapshot(TRIPO_REPO, TRIPO_REVISION, TRIPO_COMPONENTS),
        }

    def missing(self):
        files = [self.python, *(self.code / name for name in TRIPO_MODULES)]
        missing = [
            str(path) for path in files if not path.is_file() or not path.stat().st_size
        ]
        missing.extend(name for name, path in self.snapshots().items() if path is None)
        return missing

    def job_settings(self):
        paths = self.snapshots()
        if None in paths.values():
            raise FileNotFoundError("The pinned Hugging Face snapshots are incomplete.")
        return {
            "code": str(self.code),
            **{name: str(path) for name, path in paths.items()},
        }

    def environment(self):
        env = {
            **os.environ,
            "HF_HUB_OFFLINE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONHASHSEED": "0",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "PYTHONPATH": "",
        }
        for key in tuple(env):
            if key.startswith("OPENAI_"):
                del env[key]
        env.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
        env.setdefault("MAX_JOBS", "3")
        env["PATH"] = str(self.python.parent) + os.pathsep + env.get("PATH", "")
        extension = env.pop("BOKEHFORGE_GSPLAT_EXTENSION", None) or self.extension
        if extension and Path(extension).expanduser().is_file():
            env["BOKEHFORGE_GSPLAT_EXTENSION"] = str(Path(extension).expanduser())
        elif self.prepared_extension.is_file():
            env["BOKEHFORGE_GSPLAT_EXTENSION"] = str(self.prepared_extension)
        if home := self.cuda_home():
            env["CUDA_HOME"] = str(home)
            includes = sorted(
                self.python.parent.parent.glob(
                    "lib/python*/site-packages/nvidia/*/include"
                )
            )
            if includes:
                env["CPATH"] = os.pathsep.join(
                    [*map(str, includes), *filter(None, [env.get("CPATH")])]
                )
        return env
