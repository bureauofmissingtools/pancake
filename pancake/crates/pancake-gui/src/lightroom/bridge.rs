//! Route one Lightroom selection at a time to the desktop owning this profile.

use slint::{ComponentHandle as _, SharedString, winit_030::WinitWindowAccessor as _};
use slint_interpreter::{ComponentInstance, Value};
use std::fs;
use std::io::{self, Read as _, Write as _};
use std::os::unix::{
    fs::{DirBuilderExt as _, FileTypeExt as _, PermissionsExt as _},
    net::{UnixListener, UnixStream},
};
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Bound allocation before decoding paths or applying the workspace's source limit.
const MAX_BYTES: u32 = 2 * 1024 * 1024;

/// Read the plug-in's NUL-terminated paths without the shell's argument size limit.
/// # Errors
/// Reject truncated, oversized or incomplete selections before creating a window.
pub(crate) fn read_paths(input: impl io::Read) -> io::Result<Vec<PathBuf>> {
    let mut data = String::new();
    let length = input
        .take(u64::from(MAX_BYTES) + 1)
        .read_to_string(&mut data)?;
    if u32::try_from(length).map_err(io::Error::other)? > MAX_BYTES {
        return Err(io::Error::other("Lightroom selection too large."));
    }
    let list = data
        .strip_suffix('\0')
        .ok_or_else(|| io::Error::other("Truncated Lightroom selection."))?;
    let mut paths = Vec::new();
    let limit = crate::contract::load()
        .map_err(|error| io::Error::other(error.to_string()))?
        .source_limit;
    for path in list.split('\0') {
        if path.is_empty() || paths.len() >= limit {
            return Err(io::Error::other("Invalid Lightroom selection."));
        }
        paths.push(PathBuf::from(path));
    }
    if paths.len() < 2 {
        return Err(io::Error::other("Select at least two Lightroom photos."));
    }
    Ok(paths)
}

/// Release the plug-in's pipe only once the receiving window has opened the selection.
/// # Errors
/// Returns a disconnected Lightroom callback.
pub(crate) fn confirm() -> io::Result<()> {
    writeln!(io::stdout().lock(), "pancake-opened")
}

/// Reserve the listener before graphics initialization, so simultaneous launches queue.
#[derive(Debug)]
pub(crate) enum Endpoint {
    /// First window in this profile.
    Host(UnixListener, fs::File),
    /// Connection to the running window.
    Peer(UnixStream, fs::File),
}

impl Endpoint {
    /// Serialize the short connect-or-bind operation, including crash recovery.
    /// # Errors
    /// Returns a profile, lock or socket error.
    pub(crate) fn claim(profile: &Path) -> io::Result<Self> {
        let directory = profile.join("lr");
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(&directory)?;
        let metadata = directory.symlink_metadata()?;
        if !metadata.is_dir() || metadata.permissions().mode() & 0o077 != 0 {
            return Err(io::Error::other(
                "Expected a private Lightroom connection directory.",
            ));
        }
        let open = |name: &str| {
            fs::File::options()
                .create(true)
                .read(true)
                .write(true)
                .truncate(false)
                .open(directory.join(name))
        };
        let lock = open("lock")?;
        lock.lock()?;
        let path = directory.join("open.sock");
        let lifetime = open("lifetime")?;
        match lifetime.try_lock() {
            Ok(()) => {
                if path
                    .symlink_metadata()
                    .is_ok_and(|m| m.file_type().is_socket())
                {
                    fs::remove_file(&path)?;
                }
                Ok(Self::Host(UnixListener::bind(path)?, lifetime))
            }
            Err(fs::TryLockError::WouldBlock) => {
                Ok(Self::Peer(UnixStream::connect(path)?, lifetime))
            }
            Err(fs::TryLockError::Error(error)) => Err(error),
        }
    }
}

/// Temporary exports must keep Lightroom's rendering callback alive until GUI exit.
/// # Errors
/// Returns encoding or socket errors.
pub(crate) fn send(
    mut stream: UnixStream,
    lifetime: &fs::File,
    paths: &[PathBuf],
    temporary: bool,
) -> io::Result<()> {
    let bytes = serde_json::to_vec(paths)?;
    let length = u32::try_from(bytes.len()).map_err(io::Error::other)?;
    if length > MAX_BYTES {
        return Err(io::Error::other("Lightroom selection too large."));
    }
    stream.write_all(&length.to_be_bytes())?;
    stream.write_all(&[u8::from(temporary)])?;
    stream.write_all(&bytes)?;
    let mut reply = [0_u8];
    let received = stream.read_exact(&mut reply);
    drop(stream);
    // On disconnect the window might already own the temporary files.
    if temporary && !(received.is_ok() && reply == [0]) {
        lifetime.lock_shared()?;
    }
    received?;
    if reply != [1] {
        return Err(io::Error::other(
            "Pancake could not open the Lightroom selection.",
        ));
    }
    Ok(())
}

/// Read a bounded selection without letting a stalled client block future exports.
/// # Errors
/// Returns truncated, oversized or malformed message errors.
pub(super) fn receive(stream: &mut UnixStream) -> io::Result<(String, bool)> {
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    let mut header = [0_u8; 4];
    stream.read_exact(&mut header)?;
    let length = u32::from_be_bytes(header);
    if !(1..=MAX_BYTES).contains(&length) {
        return Err(io::Error::other("Invalid Lightroom selection size."));
    }
    let mut flag = [0_u8];
    stream.read_exact(&mut flag)?;
    let temporary = match flag {
        [0] => false,
        [1] => true,
        _ => return Err(io::Error::other("Invalid Lightroom storage option.")),
    };
    let mut bytes = vec![0; usize::try_from(length).map_err(io::Error::other)?];
    stream.read_exact(&mut bytes)?;
    Ok((
        String::from_utf8(bytes).map_err(io::Error::other)?,
        temporary,
    ))
}

/// Dispatch selections on Slint's event loop, leaving the listener free for later stacks.
/// # Errors
/// Returns a thread startup error.
pub(crate) fn listen(listener: UnixListener, window: &ComponentInstance) -> io::Result<()> {
    let weak = window.as_weak();
    let _thread = std::thread::Builder::new()
        .name("pancake-lightroom".into())
        .spawn(move || {
            for incoming in listener.incoming() {
                let Ok(mut stream) = incoming else { break };
                let Ok((paths, temporary)) = receive(&mut stream) else {
                    continue;
                };
                if weak
                    .upgrade_in_event_loop(move |window| {
                        window.window().set_minimized(false);
                        let _focused = window.window().with_winit_window(
                            slint::winit_030::winit::window::Window::focus_window,
                        );
                        let accepted = match window.invoke(
                            "lightroom-open",
                            &[SharedString::from(paths).into(), temporary.into()],
                        ) {
                            Ok(value) => matches!(value, Value::Bool(true)),
                            Err(error) => {
                                crate::show_error(&window, &error.to_string());
                                false
                            }
                        };
                        let _reply = stream.write_all(&[u8::from(accepted)]);
                    })
                    .is_err()
                {
                    break;
                }
            }
        })?;
    Ok(())
}
