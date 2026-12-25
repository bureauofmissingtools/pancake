//! Local socket and launch lifetime contracts.

use super::bridge::{Endpoint, receive, send};
use std::error::Error;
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
    use std::io::Write as _;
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
