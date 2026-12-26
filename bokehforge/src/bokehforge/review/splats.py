"""Stackroom's saved splat library and bounded generation queue."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timezone
import os
from pathlib import Path
from secrets import randbits, token_hex
import shutil
import signal
import subprocess
import sys
from threading import Condition, Event, RLock, Thread

from filelock import FileLock, Timeout

from .splat_library import SplatLibrary, file_revision, read_object
from .splat_models.endpoint import DEFAULT_BASE_URL, api_endpoint
from .splat_models.prompt import EXAMPLE_PROMPTS, export_asset, prompt_request
from .splat_models.pipeline import BlenderPipeline, Control
from .splat_models.runtime import ModelRuntime, atomic_json, retry, sha256
from .splat_render import SplatViews
from .splat_spark import SparkCache


GENERATOR = Path(__file__).with_name("splat_models") / "setup.py"
METHODS = {"splat": "Text-to-splat", "blender": "Text-to-Blender"}
ACTIVE = {"queued", "running", "stopping"}
JOB_STATUSES = ACTIVE | {"completed", "failed", "cancelled", "interrupted"}


def resumable(job):
    """Only replay complete, validated requests for the current generator."""
    kind = job.get("asset_type", "splat")
    if (not isinstance(kind, str) or kind not in METHODS or job.get("method") != METHODS[kind]
            or job["count"] != 1 or job.get("completed", 0) != 0):
        return False
    try:
        subject = prompt_request({"prompt": job["prompt"], "seed": job["seed"]})
        api_endpoint(job["openai_base_url"])
        return subject["extent_m"] == job.get("extent_m")
    except (KeyError, ValueError):
        return False


class Splats:
    def __init__(self, args, events):
        self.events = events
        self.store = Path(getattr(args, "splat_store", None) or args.root / ".bokehforge/splats").expanduser().resolve()
        self.device_lock = args.root / ".bokehforge/splat-generation.lock"
        self.generator_args = ["--store", str(self.store)]
        if archive := getattr(args, "splat_model_archive", None):
            self.generator_args.append(str(archive.expanduser().resolve()))
        if python := getattr(args, "splat_model_python", None):
            self.generator_args.extend(["--python", str(python.expanduser().absolute())])
        paths = [path.expanduser().resolve() for path in getattr(args, "splat_root", None) or []]
        self.library = SplatLibrary(self.store, paths)
        self.spark = SparkCache(self.store)
        self.views = SplatViews(getattr(args, "splat_media_python", None),
                                getattr(args, "splat_stun_server", None), getattr(args, "splat_turn_server", None))
        self.lock = RLock()
        self.changed = Condition(self.lock)
        self.active = {}
        self.pipeline = None
        self.runtime_args = (getattr(args, "splat_model_archive", None),
                             getattr(args, "splat_model_python", None))
        self.jobs = {}
        self.queue = deque()
        # Different review workspaces can share a splat store. Only one may
        # recover or write its pending jobs at a time.
        self.queue_lock = FileLock(self.store / "jobs/.queue.lock", timeout=0, thread_local=False)
        self.stop = Event()
        self.worker = None
        self.process = None
        self.current = None
        self.closed = False
        self.revision = token_hex(8)
        self.serial = 0
        self.last_asset = None
        self.library.scan()
        with self.lock:
            self._restore()
            self._publish()
            self._start_worker()

    def _restore(self):
        directory = self.store / "jobs"
        if not directory.is_dir():
            return
        with suppress(Timeout, OSError):
            self.queue_lock.acquire()
        for path in sorted(directory.glob("*.json")):
            job = read_object(path)
            status = job.get("status")
            if (job.get("id") != path.stem or path.stem in {"", ".", ".."}
                    or not isinstance(job.get("created"), str) or not isinstance(job.get("queued_at", ""), str)
                    or not isinstance(job.get("label"), str) or type(job.get("count")) is not int
                    or not isinstance(status, str) or status not in JOB_STATUSES):
                continue
            self.jobs[job["id"]] = job
            if status not in ACTIVE | {"interrupted"}:
                continue
            if not self.queue_lock.is_locked:
                job.update(status="interrupted", stage="Generation queue unavailable in this server")
            elif status == "stopping" and job.get("stage") != "Stackroom is stopping generation":
                job.update(status="cancelled", stage="Generation stopped")
                shutil.rmtree(self._output(job), ignore_errors=True)
                self._save(job)
            elif resumable(job):
                job.update(status="queued", stage="Resuming generation", error=None)
            else:
                job.update(status="interrupted", stage="Cannot resume this saved request")
        pending = [job for job in self.jobs.values() if job["status"] == "queued"]
        pending.sort(key=lambda job: job.get("queued_at", job["created"]))
        self.queue.extend(job["id"] for job in pending)

    def _start_worker(self):
        if self.worker is not None:
            return
        if not self.queue:
            self.queue_lock.release()
            return
        self.worker = Thread(target=self._run, name="stackroom-splats", daemon=True)
        self.worker.start()

    def _public(self, job):
        data = {key: job.get(key) for key in ("id", "method", "label", "count", "completed", "status", "stage",
                                              "created", "last_asset", "error")}
        data["asset_type"] = job.get("asset_type", "splat")
        data["can_retry"] = job["status"] == "failed" and resumable(job)
        return data

    def _publish(self):
        self.events.publish("splats", lambda: {
            "revision": self.revision, "serial": self.serial, "last_asset": self.last_asset,
            "assets": len(self.library.assets), "unavailable": len(self.library.unavailable),
            "jobs": [self._public(job) for job in sorted(self.jobs.values(), key=lambda job: job["created"], reverse=True)],
        })

    def generation(self):
        return {"examples": EXAMPLE_PROMPTS}

    def assets(self):
        with self.lock:
            summaries = [{k: v for k, v in asset.items() if k not in {"views", "mesh_transform", "direction"}}
                         for asset in self.library.list()]
            return {"revision": self.revision, "serial": self.serial, "assets": summaries,
                    "unavailable": self.library.unavailable}

    def detail(self, asset_id):
        with self.lock:
            asset = self.library.get(asset_id)
        try:
            state = asset.path.stat()
            mesh_version = file_revision(asset.mesh.stat()) if asset.mesh else None
        except FileNotFoundError as exc:
            raise KeyError("Asset file unavailable") from exc
        return {**asset.data, "bytes": state.st_size, "mesh_version": mesh_version,
                f"{asset.data['format']}_version": file_revision(state)}

    def render(self, handler, asset_id, version, mesh_version):
        with self.lock:
            asset = self.detail(asset_id)
            kind = asset["format"]
            if version != asset[f"{kind}_version"] or mesh_version != asset["mesh_version"]:
                raise KeyError("The asset changed. Refresh the library.")
            source = self.file(asset_id, kind)
        if kind == "blend":
            self.views.serve(handler, asset, blend_path=source)
        else:
            self.views.serve(handler, asset)

    def file(self, asset_id, part):
        with self.lock:
            return self.library.get(asset_id).file(part)

    def log(self, batch_id):
        with self.lock:
            if batch_id not in self.jobs:
                raise KeyError("Generation batch unavailable")
        path = self.store / "jobs" / f"{batch_id}.log"
        try:
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - 60000))
                return stream.read().decode("utf-8", errors="replace").encode("utf-8")
        except FileNotFoundError:
            return b"The batch has not logged any output.\n"

    def refresh(self):
        with self.lock:
            self.library.scan()
            self.revision = token_hex(8)
            self.serial = 0
            self.last_asset = None
            self._publish()
        return self.assets()

    def start(self, form):
        if not isinstance(form, dict):
            raise ValueError("Send a text prompt.")
        form = form.copy()
        kind = form.pop("asset_type", "splat")
        if not isinstance(kind, str) or kind not in METHODS:
            raise ValueError("Choose a Gaussian splat or Blender object.")
        endpoint = api_endpoint(form.pop("openai_base_url", DEFAULT_BASE_URL))
        subject = prompt_request(form)
        with self.lock:
            if self.closed:
                raise ValueError("Stackroom is closing")
            job_id = token_hex(12)
            if "seed" not in subject:
                subject["seed"] = randbits(32)
            job = {**subject, "openai_base_url": endpoint, "id": job_id, "method": METHODS[kind],
                   "asset_type": kind,
                   "status": "queued", "completed": 0, "count": 1,
                   "created": datetime.now(timezone.utc).isoformat(), "stage": "Waiting for the generator"}
            (self.store / "jobs").mkdir(parents=True, exist_ok=True)
            return self._enqueue(job)

    def retry(self, job_id):
        with self.lock:
            if self.closed:
                raise ValueError("Stackroom is closing")
            if job_id not in self.jobs:
                raise KeyError("Generation batch unavailable")
            job = self.jobs[job_id]
            if job["status"] != "failed" or not resumable(job):
                raise ValueError("Only failed generation jobs with saved settings can be retried.")
            return self._enqueue({**job, "status": "queued", "stage": "Retry queued", "error": None,
                                  "queued_at": datetime.now(timezone.utc).isoformat()})

    def _enqueue(self, job):
        try:
            if not self.queue_lock.is_locked:
                self.queue_lock.acquire()
            path = self.store / "jobs" / f"{job['id']}.json"
            if job["id"] in self.jobs and read_object(path).get("status") != "failed":
                raise ValueError("This job has already been retried.")
            self._save(job)
        except Timeout as exc:
            raise ValueError("Another Stackroom server is generating assets in this store") from exc
        except Exception:
            if self.worker is None:
                self.queue_lock.release()
            raise
        self.jobs[job["id"]] = job
        self.queue.append(job["id"])
        self.changed.notify_all()
        self._publish()
        self._start_worker()
        return self._public(job)

    def _save(self, job):
        atomic_json(self.store / "jobs" / f"{job['id']}.json", job)

    def _state(self, job, **changes):
        job.update(changes)
        try:
            self._save(job)
        finally:
            self._publish()

    def _run(self):
        while True:
            with self.lock:
                if self.closed or not self.queue:
                    self.worker = None
                    self.queue_lock.release()
                    return
                job = self.jobs[self.queue[0]]
                if job["status"] != "queued":
                    self.queue.popleft()
                    continue
                blender = job.get("asset_type") == "blender"
                if not blender:
                    self.current = self.queue.popleft()
                    self.stop.clear()
                    job["status"] = "running"
            if blender:
                try:
                    self._run_blender()
                except Exception as exc:
                    with self.lock:
                        if job["status"] == "queued":
                            self._state(job, status="failed", stage="Cannot start Blender generation", error=str(exc))
            else:
                self._run_one(job)

    def _run_blender(self):
        # One workspace lease covers the whole group. A splat job is a barrier.
        self.device_lock.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(self.device_lock, timeout=0):
            self.pipeline = BlenderPipeline(ModelRuntime(self.store, *self.runtime_args))
            try:
                with ThreadPoolExecutor(self.pipeline.capacity) as pool, self.changed:
                    while True:
                        while self.queue and self.jobs[self.queue[0]]["status"] != "queued":
                            self.queue.popleft()
                        if not self.closed and self.queue and len(self.active) < self.pipeline.capacity:
                            job = self.jobs[self.queue[0]]
                            if job.get("asset_type") == "blender" and job["id"] not in self.active:
                                self.queue.popleft()
                                self.active[job["id"]] = Control()
                                job["status"] = "running"
                                pool.submit(self._run_one, job)
                                continue
                        if not self.active:
                            return
                        self.changed.wait()
            finally:
                self.pipeline.close()
                self.pipeline = None

    def _run_one(self, job):
        try:
            if job.get("asset_type") == "blender":
                # Never silently start another paid, full-length artist session.
                self._batch(job)
            else:
                self._retry(job, "generation", lambda: self._batch(job), attempts=2)
        except Exception as exc:
            with self.lock:
                if job["status"] == "running":
                    if job["id"] in self.active:
                        self._discard_studio(job)
                    with suppress(OSError):
                        self._state(job, status="failed", stage="Generation failed", error=str(exc))
        finally:
            with self.lock:
                if job["status"] == "stopping":
                    shutil.rmtree(self._output(job), ignore_errors=True)
                    with suppress(OSError):
                        self._state(job, status="cancelled", stage="Generation stopped")
                if job["id"] in self.active:
                    if job["status"] == "interrupted":
                        self._discard_studio(job)
                    del self.active[job["id"]]
                    self.changed.notify_all()
                else:
                    self.current = None
                    self.process = None

    def _discard_studio(self, job):
        output = self._output(job)
        # Keep old fixed-pass and GPU checkpoints, and exports ready to publish.
        request = read_object(output / "request.json")
        if not (output / "studio-job.json").exists() and not request.get("completed_steps"):
            shutil.rmtree(output, ignore_errors=True)

    def _retry(self, job, label, operation, *, attempts=3):
        def report(message):
            with self.lock:
                if job["status"] == "running":
                    self._state(job, stage=message)
                    with (self.store / "jobs" / f"{job['id']}.log").open("a", encoding="utf-8") as log:
                        log.write(message + "\n")

        control = self.active.get(job["id"])
        return retry(label, operation, attempts=attempts, report=report,
                     wait=control.stop.wait if control else self.stop.wait)

    def _output(self, job):
        return self.store / "generated" / job["id"] / ".building"

    def _batch(self, job):
        output = self._output(job)
        output.parent.mkdir(parents=True, exist_ok=True)
        self.device_lock.parent.mkdir(parents=True, exist_ok=True)
        log = self.store / "jobs" / f"{job['id']}.log"
        if job["id"] in self.active:
            with log.open("a", encoding="utf-8", buffering=1) as stream:
                self._generate(job, output, stream)
            return
        try:
            with FileLock(self.device_lock, timeout=0), log.open("a", encoding="utf-8", buffering=1) as stream:
                self._generate(job, output, stream)
        except Timeout as exc:
            raise RuntimeError("Another Stackroom server is generating assets in this workspace") from exc

    @staticmethod
    def _prepare_request(job, output):
        request = output / "request.json"
        subject = {k: job[k] for k in ("prompt", "seed", "extent_m")}
        if job.get("asset_type") == "blender":
            subject["asset_type"] = "blender"
        if request.exists():
            checkpoint = read_object(request)
            saved = checkpoint.get("job", {})
            if (checkpoint.get("openai_base_url") != job["openai_base_url"]
                    or not isinstance(saved, dict)
                    or saved.get("asset_type", "splat") != job.get("asset_type", "splat")
                    or any(saved.get(k) != v for k, v in subject.items())):
                raise ValueError("The generation checkpoint does not match this job.")
        else:
            atomic_json(request, {"job": subject, "openai_base_url": job["openai_base_url"]})
        return request

    def _generate(self, job, output, log):
        log.write(f"{job['method']} · seed {job['seed']}\n")
        blend = job.get("asset_type") == "blender"
        filename = "source.blend" if blend else "source.ply"
        finished = output.parent / "00000001"
        # A crash can happen after the atomic rename but before the job save.
        if not finished.exists():
            output.mkdir(exist_ok=True)
            if not (output / ".generated").exists():
                request = self._prepare_request(job, output)
                command = [sys.executable, str(GENERATOR), *self.generator_args, "--generate", str(request)]
                if not self._run_process(job, command, output, log, "Preparing generation"):
                    return
                if blend:
                    receipt = read_object(output / "generation.json")
                    if (any(receipt.get(k) != job[k] for k in ("prompt", "seed", "extent_m"))
                            or receipt.get("blend_sha256") != sha256(output / filename)):
                        raise ValueError("The Blender receipt does not match the generated object.")
                (output / ".generated").touch()
            if blend:
                (output / "scaffold.npz").unlink(missing_ok=True)
            else:
                with self.lock:
                    if job["status"] != "running":
                        return
                    self._state(job, stage="Calibrating the splat")
                self._retry(job, "calibration", lambda: export_asset(output, job))
        with self.lock:
            if job["status"] != "running":
                return
            if not finished.exists():
                (output / "request.json").unlink(missing_ok=True)
                output.replace(finished)
            (finished / ".generated").unlink(missing_ok=True)
            asset_id = self.library.add_generated(finished / filename)
            self.serial += 1
            self.last_asset = asset_id
            self._state(job, status="completed", completed=1, last_asset=asset_id, stage="Asset saved")

    def _run_process(self, job, command, cwd, log, stage):
        with self.lock:
            if job["status"] != "running":
                return False
            self._state(job, stage=stage)
            control = self.active.get(job["id"])
        if control:
            def emit(line):
                log.write(line)
                if line.startswith("STACKROOM_STAGE "):
                    with self.lock:
                        if job["status"] == "running":
                            self._state(job, stage=line.removeprefix("STACKROOM_STAGE ").strip())

            self.pipeline.generate(command, cwd / "request.json", control, emit)
            return not control.stop.is_set()
        with self.lock:
            if job["status"] != "running":
                return False
            process = subprocess.Popen(
                command, cwd=cwd, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                start_new_session=os.name == "posix",
            )
            self.process = process
        last_line = ""
        try:
            with process.stdout as stdout:
                for line in stdout:
                    if line.strip():
                        last_line = line.strip()[:1200]
                    log.write(line)
                    if line.startswith("STACKROOM_STAGE "):
                        with self.lock:
                            if job["status"] == "running":
                                self._state(job, stage=line.removeprefix("STACKROOM_STAGE ").strip())
            code = process.wait()
        finally:
            if process.poll() is None:
                self._stop_process(process)
        with self.lock:
            self.process = None
            if job["status"] != "running":
                return False
            if code:
                raise RuntimeError(last_line or f"Generator exited with code {code}")
            return True

    def cancel(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError("Generation batch unavailable")
            job = self.jobs[job_id]
            if job["status"] == "queued":
                self._state(job, status="cancelled", stage="Batch cancelled")
                shutil.rmtree(self._output(job), ignore_errors=True)
            elif job["status"] == "running":
                self._state(job, status="stopping", stage="Stopping generation")
                if job_id in self.active:
                    self.active[job_id].cancel()
                else:
                    self._terminate()
            return self._public(job)

    def _terminate(self):
        self.stop.set()
        if self.process is not None:
            Thread(target=self._stop_process, args=(self.process,), daemon=True).start()

    @staticmethod
    def _stop_process(process):
        with suppress(ProcessLookupError):
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()

    def close(self):
        with self.lock:
            self.closed = True
            for job_id in self.queue:
                job = self.jobs[job_id]
                if job["status"] == "queued":
                    with suppress(OSError):
                        self._state(job, status="interrupted", stage="Stackroom closed before generation started")
            for job_id, control in self.active.items():
                job = self.jobs[job_id]
                if job["status"] == "running":
                    with suppress(OSError):
                        self._state(job, status="interrupted", stage="Stackroom closed during generation")
                    control.cancel()
            self.changed.notify_all()
            if self.current is not None:
                job = self.jobs[self.current]
                if job["status"] == "running":
                    with suppress(OSError):
                        self._state(job, status="interrupted", stage="Stackroom closed during generation")
                    self._terminate()
            worker = self.worker
        self.spark.close()
        self.views.close()
        if worker is not None:
            worker.join()
