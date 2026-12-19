//! Native crash recovery with immutable image chunks and an atomic manifest.

use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, mpsc};

use pancake::retouch::Document;

/// Manifest published only after the files it references are durable.
const HEADER: &str = "checkpoint.pck";

/// Only publishers that drained their queue mark the directory safe for retirement.
const RETIRED: &str = "released";

/// One independent workspace's retained crash checkpoint.
#[derive(Debug)]
pub(super) struct Journal {
    /// Recovery location under the app profile.
    directory: PathBuf,
    /// Number of durable image chunks.
    assets: usize,
}

impl Journal {
    /// Create an independent workspace recovery directory.
    ///
    /// # Errors
    /// Returns profile directory or storage errors.
    pub(super) fn new(root: &Path) -> Result<Self, String> {
        fs::create_dir_all(root).map_err(reason)?;
        let directory = tempfile::Builder::new()
            .prefix("workspace-")
            .tempdir_in(root)
            .map_err(reason)?
            .keep();
        Ok(Self {
            directory,
            assets: 0,
        })
    }

    /// Write new asset chunks and publish the history only after they are complete.
    ///
    /// # Errors
    /// Returns chunk encoding, flush, or publication errors.
    pub(super) fn write(&mut self, document: &Document) -> Result<(), String> {
        for index in self.assets..document.asset_count() {
            write_atomic(&self.directory, &format!("asset-{index}.pck"), |out| {
                document.write_asset(index, out)
            })?;
            self.assets = index.saturating_add(1);
        }
        write_atomic(&self.directory, HEADER, |out| {
            document.write_checkpoint(out)
        })
    }
}

/// One ordered publisher per edited project. At most one more snapshot waits behind a write.
#[derive(Debug)]
pub(super) struct Writer {
    /// The newest committed history shares immutable pixels with the editor.
    latest: Arc<Mutex<Option<Document>>>,
    /// A single outstanding wake-up covers any number of newer versions.
    wake: mpsc::SyncSender<()>,
}

impl Writer {
    /// Start a publisher that drains pending work when its editor closes.
    /// # Errors
    /// Returns an unavailable storage directory or thread.
    pub(super) fn start(
        root: &Path,
        notify: impl Fn(String) + Send + 'static,
    ) -> Result<Self, String> {
        let mut journal = Journal::new(root)?;
        let latest = Arc::new(Mutex::new(None::<Document>));
        let pending = Arc::clone(&latest);
        let (wake, receiver) = mpsc::sync_channel(1);
        let _thread = std::thread::Builder::new()
            .name("pancake-recovery".into())
            .spawn(move || {
                let mut published = false;
                while receiver.recv().is_ok() {
                    let Some(snapshot) = pending.lock().ok().and_then(|mut slot| slot.take())
                    else {
                        continue;
                    };
                    notify("Saving recovery copy…".into());
                    let result = journal.write(&snapshot);
                    if result.is_ok() && !published {
                        published = true;
                        if let Some(root) = journal.directory.parent() {
                            prune_released(root);
                        }
                    }
                    notify(result.map_or_else(
                        |error| format!("Recovery failed. {error}"),
                        |()| String::new(),
                    ));
                }
                if published {
                    let _marker = File::create(journal.directory.join(RETIRED));
                }
            })
            .map_err(reason)?;
        Ok(Self { latest, wake })
    }

    /// Replace the pending snapshot without waiting on file I/O.
    /// # Errors
    /// Returns a failed publisher or disconnected worker.
    pub(super) fn submit(&self, document: Document) -> Result<(), String> {
        *self
            .latest
            .lock()
            .map_err(|_| "Recovery queue unavailable.")? = Some(document);
        match self.wake.try_send(()) {
            Ok(()) | Err(mpsc::TrySendError::Full(())) => Ok(()),
            Err(mpsc::TrySendError::Disconnected(())) => Err("Recovery writer stopped.".into()),
        }
    }
}

/// Keep the two newest completed journals and every active or unmarked one.
///
/// A reader holds the header shared while opening all its chunks. An exclusive
/// lease prevents removing a file from underneath that reader.
fn prune_released(root: &Path) {
    let Ok(entries) = fs::read_dir(root) else {
        return;
    };
    let mut journals = entries
        .flatten()
        .filter_map(|entry| {
            if !entry.file_type().ok()?.is_dir()
                || !entry
                    .file_name()
                    .to_string_lossy()
                    .starts_with("workspace-")
            {
                return None;
            }
            let path = entry.path();
            let time = path.join(HEADER).metadata().ok()?.modified().ok()?;
            Some((time, path))
        })
        .collect::<Vec<_>>();
    journals.sort_unstable();
    for (_, directory) in journals.into_iter().rev().skip(2) {
        if !directory.join(RETIRED).is_file() {
            continue;
        }
        let Ok(header) = File::options()
            .read(true)
            .write(true)
            .open(directory.join(HEADER))
        else {
            continue;
        };
        if header.try_lock().is_ok() {
            let _removed = fs::remove_dir_all(directory);
        }
    }
}

/// Read the most recent committed recovery manifest in the application profile.
///
/// # Errors
/// Returns an unavailable or damaged recovery file.
pub(super) fn open(root: &Path) -> Result<Document, String> {
    let directories = fs::read_dir(root).map_err(reason)?;
    let path = directories
        .filter_map(Result::ok)
        .filter(|entry| {
            entry
                .file_name()
                .to_string_lossy()
                .starts_with("workspace-")
        })
        .map(|entry| entry.path().join(HEADER))
        .filter_map(|header| Some((header.metadata().ok()?.modified().ok()?, header)))
        .max_by_key(|(modified, _)| *modified)
        .map(|(_, header)| header)
        .ok_or("No retouch recovery is available.")?;
    let directory = path.parent().ok_or("Recovery has no backing directory.")?;
    let header = File::open(&path).map_err(reason)?;
    header.lock_shared().map_err(reason)?;
    Document::read_checkpoint(&header, |index| {
        File::open(directory.join(format!("asset-{index}.pck"))).map_err(reason)
    })
}

/// Stage and atomically publish a single checkpoint record.
///
/// # Errors
/// Returns encoding or filesystem errors.
fn write_atomic(
    directory: &Path,
    name: &str,
    write: impl FnOnce(&mut File) -> Result<(), String>,
) -> Result<(), String> {
    let mut temporary = tempfile::NamedTempFile::new_in(directory).map_err(reason)?;
    write(temporary.as_file_mut())?;
    temporary.as_file().sync_all().map_err(reason)?;
    drop(temporary.persist(directory.join(name)).map_err(reason)?);
    Ok(())
}

/// Keep the filesystem diagnostic for the editor's status.
fn reason(error: impl std::fmt::Display) -> String {
    error.to_string()
}
