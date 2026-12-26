"""Linux-only execution boundary. Neither the SDK nor any job directory enters it."""

import ctypes as c
import errno
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile


class ExecutionError(RuntimeError):
    """Bounded diagnostic for the job's code repair loop."""


def runtime_files(executable):
    binary = Path(executable).resolve(strict=True)
    versions = [p for p in binary.parent.iterdir()
                if re.fullmatch(r"\d+\.\d+", p.name) and (p / "python").is_dir()]
    if len(versions) != 1 or not (binary.parent / "lib").is_dir():
        raise RuntimeError("Use a standalone Linux Blender distribution with bundled Python and lib.")
    return binary, versions[0]


def _filter(fd):
    """Export a native seccomp filter, installed by bwrap after namespace setup."""
    lib = c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(lib.seccomp_init(0x7fff0000))  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("Cannot initialize seccomp")
    try:
        for name in (b"mount umount2 pivot_root move_mount open_tree fsopen fsmount fsconfig "
                     b"mount_setattr unshare setns ptrace process_vm_readv process_vm_writev "
                     b"keyctl add_key request_key bpf perf_event_open userfaultfd io_uring_setup "
                     b"socket connect bind listen accept accept4").split():
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr >= 0 and lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
                raise RuntimeError("Cannot install seccomp policy")
        if lib.seccomp_export_bpf(ctx, fd):
            raise RuntimeError("Cannot export seccomp policy")
        os.lseek(fd, 0, os.SEEK_SET)
    finally:
        lib.seccomp_release(ctx)


def command(executable, script, timeout, policy):
    """Common systemd limits, network policy and minimal Blender runtime mounts."""
    binary, version = runtime_files(executable)
    env = {k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "HOME")
           if k in os.environ}
    env.update(PATH="/usr/bin:/bin", LC_ALL="C")
    for name in ("bwrap", "prlimit", "systemd-run", "systemctl"):
        if not shutil.which(name, path=env["PATH"]):
            raise RuntimeError(f"Stackroom requires Linux {name} for isolated Blender generation.")
    _filter(policy.fileno())
    cmd = [
        "systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=6G",
        "-p", "MemorySwapMax=0", "-p", "TasksMax=192", "-p", "CPUQuota=600%",
        "-p", f"RuntimeMaxSec={timeout}s", "-p", "TimeoutStopSec=5s",
        "prlimit", "--core=0", "--nofile=1024", "--fsize=402653184", f"--cpu={timeout*6}",
        "bwrap", "--die-with-parent", "--new-session", "--unshare-all", "--unshare-user",
        "--disable-userns", "--assert-userns-disabled", "--cap-drop", "ALL", "--clearenv",
        "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "OPENBLAS_NUM_THREADS", "1", "--setenv", "OMP_NUM_THREADS", "4",
        "--ro-bind", "/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu",
        "--symlink", "usr/lib", "/lib", "--ro-bind", "/usr/lib64", "/usr/lib64",
        "--symlink", "usr/lib64", "/lib64",
        "--ro-bind", binary, "/app/blender", "--ro-bind", binary.parent / "lib", "/app/lib",
        "--ro-bind", version, f"/app/{version.name}",
        "--tmpfs", f"/app/{version.name}/datafiles/assets",
        "--proc", "/proc", "--dev", "/dev", "--size", "1073741824", "--tmpfs", "/tmp",
        "--chdir", "/tmp", "--ro-bind", script.resolve(), "/run.py",
    ]
    return cmd, env, version


def run(executable, script, inputs, outputs, *, timeout=300):
    """Only named, pre-created regular files are writable outside private tmpfs."""
    with TemporaryDirectory() as tmp, TemporaryFile() as policy, TemporaryFile() as log:
        cmd, env, _ = command(executable, script, timeout, policy)
        for name, path in inputs.items():
            if not re.fullmatch(r"[a-z0-9_.-]+", name) or not path.is_file() or path.is_symlink():
                raise ValueError("Invalid sandbox input")
            cmd.extend(["--ro-bind", path.resolve(), f"/input/{name}"])
        for name in outputs:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]+", name):
                raise ValueError("Invalid sandbox output")
            target = Path(tmp) / name
            target.touch(mode=0o600)
            cmd.extend(["--bind", target, f"/output/{name}"])
        cmd.extend(["--remount-ro", "/", "--seccomp", str(policy.fileno()), "/app/blender",
                    "-b", "--factory-startup", "--disable-autoexec", "-t", "6",
                    "--python-exit-code", "47", "--python", "/run.py"])
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env,
                                cwd=tmp, pass_fds=(policy.fileno(),), timeout=timeout + 20)
        if result.returncode or any(not (Path(tmp) / n).stat().st_size for n in outputs):
            log.seek(max(0, log.seek(0, 2) - 2400))
            raise ExecutionError(log.read(2400).decode(errors="replace"))
        for name, path in outputs.items():
            temp = path.with_name(path.name + ".pending")
            shutil.copyfile(Path(tmp) / name, temp)
            temp.replace(path)
