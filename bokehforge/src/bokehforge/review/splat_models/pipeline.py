"""Bounded stages shared by Stackroom and the Blender experiment driver."""

from contextlib import contextmanager, suppress
import json
import os
from pathlib import Path
import signal
import subprocess
from threading import Condition, Event, Lock, Thread

from .runtime import atomic_json, retry


class Control:
    """Cancel only the child attached to this job, including a warm CUDA child."""

    def __init__(self):
        self.stop = Event()
        self.lock = Lock()
        self.process = None
        self.waiting = None

    def check(self):
        if self.stop.is_set():
            raise RuntimeError("Generation stopped")

    def cancel(self):
        with self.lock:
            self.stop.set()
            waiting = self.waiting
            if self.process:
                Thread(target=stop_process, args=(self.process,), daemon=True).start()
        if waiting is not None:
            with waiting:
                waiting.notify_all()


class Slot:
    """One active stage. A cancelled waiter can leave before its predecessor finishes."""

    def __init__(self):
        self.changed = Condition()
        self.queue = []

    @contextmanager
    def acquire(self, control):
        with self.changed:
            self.queue.append(control)
        try:
            with self.changed:
                with control.lock:
                    control.waiting = self.changed
                self.changed.wait_for(lambda: self.queue[0] is control or control.stop.is_set())
                with control.lock:
                    control.waiting = None
                    control.check()
            yield
        finally:
            with self.changed:
                self.queue.remove(control)
                self.changed.notify_all()


def stop_process(process):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            if os.name == "posix":
                os.killpg(process.pid, sig)
            else:
                process.kill()
            process.wait(timeout=5)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def child(command, folder, env):
    return subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", start_new_session=os.name == "posix")


def run_child(command, folder, env, control, emit):
    """Stream a single setup, photograph or packing stage."""
    with control.lock:
        control.check()
        process = control.process = child(command, folder, env)
    try:
        process.stdin.close()
        last = ""
        for line in process.stdout:
            emit(line)
            last = line.strip()[:1200] or last
        if process.wait():
            raise RuntimeError(last or "Generation subprocess failed")
    finally:
        with control.lock:
            control.process = None
        if process.poll() is None:
            stop_process(process)
        process.stdout.close()


class BlenderPipeline:
    """One photograph, one reconstruction and one export can run concurrently."""

    capacity = 3

    def __init__(self, runtime):
        self.runtime = runtime
        self.photo = Slot()
        self.gpu = Slot()
        self.export = Slot()
        self.worker = None

    def close(self):
        with self.gpu.acquire(Control()):
            self._discard()

    def _discard(self):
        process, self.worker = self.worker, None
        if process is not None:
            if process.poll() is None:
                stop_process(process)
            process.stdout.close()
            with suppress(BrokenPipeError):
                process.stdin.close()

    def _shape(self, request, control, emit):
        with self.gpu.acquire(control):
            with control.lock:
                control.check()
                if self.worker is None or self.worker.poll() is not None:
                    self._discard()
                    script = Path(__file__).with_name("worker.py")
                    self.worker = child([self.runtime.python, script, "--serve-blender"],
                                        self.runtime.store, self.runtime.environment())
                process = control.process = self.worker
            try:
                print(json.dumps(str(request)), file=process.stdin, flush=True)
                last = ""
                for line in process.stdout:
                    if line.strip() == "STACKROOM_SHAPE_DONE":
                        control.check()
                        return
                    emit(line)
                    last = line.strip()[:1200] or last
                raise RuntimeError(last or "CUDA worker exited during reconstruction")
            except BaseException:
                self._discard()
                raise
            finally:
                with control.lock:
                    control.process = None
                    if control.stop.is_set():
                        self._discard()

    def generate(self, command, request, control, emit, env=None):
        """One request path per job. Only weights survive across requests."""
        with self.photo.acquire(control):
            run_child([*command, "--studio-only"], request.parent, env, control, emit)
        payload = json.loads(request.read_text(encoding="utf-8"))
        if payload.get("completed_steps", 0) < 1:
            raise ValueError("Missing studio checkpoint")
        if payload["completed_steps"] == 1:
            emit("STACKROOM_STAGE Waiting for GPU reconstruction\n")
            retry("3D reconstruction", lambda: self._shape(request, control, emit),
                  report=lambda text: emit(f"STACKROOM_STAGE {text}\n"), wait=control.stop.wait)
            control.check()
            payload["completed_steps"] = 2
            atomic_json(request, payload)
        emit("STACKROOM_STAGE Preparing Blender export\n")
        with self.export.acquire(control):
            run_child(command, request.parent, env, control, emit)
