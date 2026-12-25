//! Local socket and launch lifetime contracts.

use super::bridge::{Endpoint, receive, send};
use std::error::Error;
use std::io::Write as _;
use std::os::unix::net::UnixStream;
use std::path::PathBuf;

/// A launch during startup must connect before the GUI starts accepting requests.
/// # Errors
/// Returns a lost handoff, invalid request or stale socket failure.
#[test]
fn lightroom_claim_queues_early_exports_and_recovers_after_exit() -> Result<(), Box<dyn Error>> {
    let profile = tempfile::tempdir()?;
    let Endpoint::Host(listener, lifetime) = Endpoint::claim(profile.path())? else {
        return Err("First launch needs a listener.".into());
    };
    let files = [
        PathBuf::from("/first's photo.tif"),
        PathBuf::from("/two\n.tif"),
    ];
    for temporary in [false, true] {
        let Endpoint::Peer(client, lease) = Endpoint::claim(profile.path())? else {
            return Err("A second launch tried to own the window.".into());
        };
        let paths = files.clone();
        let sender = std::thread::spawn(move || send(client, &lease, &paths, temporary));
        let (mut stream, _) = listener.accept()?;
        let (json, wait) = receive(&mut stream)?;
        if wait != temporary || serde_json::from_str::<Vec<PathBuf>>(&json)? != files {
            return Err("Lost a path or temporary render flag.".into());
        }
        stream.write_all(&[1])?;
        drop(stream);
        if temporary {
            if sender.is_finished() {
                return Err("Temporary Lightroom files were released too early.".into());
            }
            lifetime.unlock()?;
        }
        sender.join().map_err(|_| "Sender failed.")??;
    }
    drop(listener);
    if !matches!(Endpoint::claim(profile.path())?, Endpoint::Host(_, _)) {
        return Err("An abandoned socket blocked relaunch.".into());
    }
    Ok(())
}

/// Never handle an empty or oversized export as a tab request.
/// # Errors
/// Returns a transport failure or a malformed request acceptance.
#[test]
fn lightroom_rejects_invalid_requests() -> Result<(), Box<dyn Error>> {
    for length in [0_u32, u32::MAX] {
        let (mut client, mut server) = UnixStream::pair()?;
        client.write_all(&length.to_be_bytes())?;
        drop(client);
        if receive(&mut server).is_ok() {
            return Err("Accepted a bad handoff.".into());
        }
    }
    Ok(())
}

/// A complete socket write can still be discarded before the UI opens a tab.
/// # Errors
/// Returns a transport failure or a false confirmation.
#[test]
fn lightroom_needs_confirmation_from_the_window() -> Result<(), Box<dyn Error>> {
    let lease = tempfile::tempfile()?;
    for reply in [None, Some(0_u8), Some(2)] {
        let (client, mut server) = UnixStream::pair()?;
        let receiver = std::thread::spawn(move || -> std::io::Result<()> {
            let _request = receive(&mut server)?;
            if let Some(byte) = reply {
                server.write_all(&[byte])?;
            }
            Ok(())
        });
        let result = send(client, &lease, &["a.tif".into(), "b.tif".into()], false);
        receiver.join().map_err(|_| "Receiver failed.")??;
        if result.is_ok() {
            return Err("Reported delivery without an accepted tab.".into());
        }
    }
    Ok(())
}

/// Keep large selections out of argv and preserve literal path separators.
/// # Errors
/// Returns a lost path, truncated request or failed resource limit.
#[test]
fn lightroom_reads_bounded_complete_path_lists() -> Result<(), Box<dyn Error>> {
    let paths: Vec<_> = (0_u32..4_096)
        .map(|index| format!("/Pictures/Photographer's summer trip/2026/Day 1/\n{index:05}-é.tif"))
        .collect();
    let payload = paths.join("\0") + "\0";
    if super::bridge::read_paths(payload.as_bytes())?
        != paths.iter().map(PathBuf::from).collect::<Vec<_>>()
    {
        return Err("Large Lightroom selection changed in transit.".into());
    }
    for bad in [b"".as_slice(), b"a\0", b"a\0b", b"a\0\0b\0", b"a\0\xff\0"] {
        if super::bridge::read_paths(bad).is_ok() {
            return Err("Accepted incomplete Lightroom paths.".into());
        }
    }
    let oversized = "a\0b\0".repeat(524_289);
    if super::bridge::read_paths(oversized.as_bytes()).is_ok() {
        return Err("Accepted unbounded Lightroom input.".into());
    }
    Ok(())
}

/// A cold launch may show a normal empty window after an invalid manual import,
/// but it must never tell Lightroom that the selection was opened.
/// # Errors
/// Returns an incorrect startup decision or filesystem failure.
#[test]
fn lightroom_cold_start_requires_all_sources() -> Result<(), Box<dyn Error>> {
    use crate::session::Startup;
    let folder = tempfile::tempdir()?;
    let files = [folder.path().join("one.tif"), folder.path().join("two.tif")];
    if Startup::new(&files).check_selection().is_ok() {
        return Err("Confirmed missing Lightroom photos.".into());
    }
    for path in &files {
        std::fs::write(path, [])?;
    }
    let [one, _] = &files;
    if Startup::new(&[one.clone(), one.clone()])
        .check_selection()
        .is_ok()
    {
        return Err("Confirmed duplicate Lightroom photos.".into());
    }
    Startup::new(&files).check_selection()?;
    Ok(())
}
