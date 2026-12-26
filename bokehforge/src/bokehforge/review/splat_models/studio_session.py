"""Host end of one disposable Blender studio. Only the job's deliverables are writable."""

from contextlib import contextmanager
import json
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryFile
from uuid import uuid4

if __package__:
    from . import isolation
else:  # The isolated API client runs directly from this directory.
    import isolation


HERE = Path(__file__).resolve().parent
MAX_REPLY = 12 * 1024**2
ARTIFACTS = {"build.py", "trial.json"}


@contextmanager
def deadline(seconds):
    """Bound blocking calls in the dedicated, single-job Linux client process."""
    def expired(*_):
        raise SystemExit("Blender studio time limit reached")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, max(0.001, seconds))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def reply(process):
    raw = process.stdout.readline(MAX_REPLY + 1)
    if not raw.endswith(b"\n") or len(raw) > MAX_REPLY:
        raise RuntimeError("Blender studio disconnected or returned an oversized result")
    try:
        result = json.loads(raw)
    except ValueError:
        raise RuntimeError("Invalid Blender studio message") from None
    if not isinstance(result, dict):
        raise RuntimeError("Invalid Blender studio message")
    return result


@contextmanager
def studio(executable, inputs, out, names, seconds):
    """Run Blender under a Python supervisor which persists across Blender crashes."""
    if "source.blend" not in names or set(names) - {"source.blend", *ARTIFACTS}:
        raise ValueError("Unexpected studio output name")
    unit = f"stackroom-{uuid4().hex}.scope"
    with TemporaryFile() as policy:
        cmd, env, version = isolation.command(executable, HERE / "studio_guest.py", seconds, policy)
        python, = (version / "python/bin").glob("python3.[0-9][0-9]")
        cmd[1:1] = ["--unit", unit]
        cmd.extend([
            "--size", "1073741824", "--tmpfs", "/work", "--chdir", "/work",
            "--ro-bind", inputs.resolve(), "/input",
            "--ro-bind", HERE / "finish_scene.py", "/finish_scene.py",
        ])
        for name in names:
            path = out / name
            path.touch(mode=0o600, exist_ok=False)
            cmd.extend(["--bind", path.resolve(), f"/out/{name}"])
        cmd.extend(["--remount-ro", "/", "--seccomp", str(policy.fileno()),
                    f"/app/{version.name}/python/bin/{python.name}", "-I", "/run.py"])
        process = subprocess.Popen(cmd, cwd="/", env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, pass_fds=(policy.fileno(),))

    def exchange(action, **args):
        process.stdin.write(json.dumps(dict(action=action, **args)).encode() + b"\n")
        process.stdin.flush()
        result = reply(process)
        if result.get("ready"):
            state = "reopened the last checkpoint" if result.get("recovered") else "started empty"
            return {"error": f"Blender restarted and {state}. Python variables were lost. Files remain."}
        return result

    try:
        with deadline(35):
            if not reply(process).get("ready"):
                raise RuntimeError("Blender studio failed its startup check")
        yield exchange
    finally:
        # Blender may be blocked inside arbitrary artist code. Stop the entire
        # scope (also on cancellation), including the supervisor and its children.
        try:
            subprocess.run(["systemctl", "--user", "stop", unit], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=7)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()
