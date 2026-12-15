//! Exercise the same verification paths as the release client.
use super::*;
use ring::signature::KeyPair as _;

/// Stable installations cannot cross into an RC or downgrade through an older feed.
/// # Errors
/// Returns invalid precedence decisions or version parsing failures.
#[test]
fn channels_and_versions() -> Result<()> {
    if eligible("1.0.0", "1.1.0-rc.2", false)?
        || !eligible("1.0.0", "1.1.0-rc.2", true)?
        || !eligible("1.0.0-rc.9", "1.0.0", true)?
        || eligible("1.0.0", "0.9.9", true)?
        || eligible("1.0.0", "1.0.0", true)?
        || eligible("1.0.0", "../payload", true).is_ok()
    {
        return Err("Invalid channel selection".into());
    }
    Ok(())
}

/// Untrusted bytes must fail before any network or file operation.
/// # Errors
/// Returns fixture or authentication failures.
#[test]
fn reject_forgery() -> Result<()> {
    let pair =
        signature::Ed25519KeyPair::from_seed_unchecked(&[3_u8; 32]).map_err(|_| "Test key")?;
    let body = r#"{"version":"1.2.0","notes":"Changes","packages":{}}"#;
    let signed =
        serde_json::json!({"body":body,"signature":hex::encode(pair.sign(body.as_bytes()))})
            .to_string();
    let key = hex::encode(pair.public_key());
    if verify(signed.as_bytes(), &key)?.version != "1.2.0"
        || verify(signed.replace("Changes", "Tampered").as_bytes(), &key).is_ok()
        || verify(signed.as_bytes(), KEY).is_ok()
    {
        return Err("Invalid trust decision".into());
    }
    Ok(())
}

/// Reject truncation, tampering, overflow, cancellation and path escapes.
/// # Errors
/// Returns unexpected file or digest results.
#[test]
fn bounded_download() -> Result<()> {
    let mut file = Asset {
        name: "pancake.deb".to_owned(),
        size: 3,
        sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".to_owned(),
    };
    file.validate()?;
    for bytes in [b"ab".as_slice(), b"abcd", b"abd"] {
        if file.copy(bytes, std::io::sink(), |_| true).is_ok() {
            return Err("Accepted corrupt bytes".into());
        }
    }
    if file
        .copy(b"abc".as_slice(), std::io::sink(), |_| false)
        .is_ok()
    {
        return Err("Ignored cancel".into());
    }
    file.copy(b"abc".as_slice(), std::io::sink(), |_| true)?;
    file.name = String::from("pancake/../bad");
    if file.validate().is_ok() {
        return Err("Path escape".into());
    }
    Ok(())
}

/// A malformed or mismatched signed record must never launch a different target.
/// # Errors
/// Returns incorrect package binding or unexpected validation failures.
#[test]
fn bind_platform_and_version() -> Result<()> {
    let mut file = Asset {
        name: String::from("pancake-1.2.0-macos-arm64-full.nupkg"),
        size: 3,
        sha256: "00".repeat(32),
    };
    file.bind("1.2.0", "macos-arm64")?;
    if file.bind("1.2.0", "windows-x64").is_ok() || file.bind("1.3.0", "macos-arm64").is_ok() {
        return Err("Incorrect update package accepted".into());
    }
    file.name = String::from("pancake_1.2.0-rc.2_amd64.deb");
    file.bind("1.2.0-rc.2", "linux-amd64")?;
    file.size = u64::MAX;
    if file.bind("1.2.0-rc.2", "linux-amd64").is_ok() {
        return Err("Oversized archive accepted".into());
    }
    Ok(())
}

/// Two jobs may coexist. Installation must wait for the last job to exit.
/// # Errors
/// Returns an unexpected lock or filesystem outcome.
#[test]
fn protect_concurrent_jobs() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let first = Session::register(dir.path())?;
    let other = Session::register(dir.path())?;
    if first.exclusive().is_ok() {
        return Err("Allowed an update during another job".into());
    }
    let _exclusive = other.exclusive()?;
    if Session::register(dir.path()).is_ok() {
        return Err("Job started during installer handoff".into());
    }
    Ok(())
}

/// A full cache or interrupted write cannot leave an accepted archive.
/// # Errors
/// Returns an unexpected verification outcome.
#[test]
fn cache_and_space_failures() -> Result<()> {
    let file = Asset {
        name: String::from("pancake_1.2.0_amd64.deb"),
        size: 3,
        sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".to_owned(),
    };
    let mut space = [0_u8; 2];
    if file
        .copy(b"abc".as_slice(), space.as_mut_slice(), |_| true)
        .is_ok()
    {
        return Err("Short write accepted".into());
    }
    let dir = tempfile::tempdir()?;
    let cached = dir.path().join(&file.name);
    fs::write(&cached, b"abc")?;
    let _path = file.verified(dir.path())?;
    fs::write(cached, b"abc!")?;
    if file.verified(dir.path()).is_ok() {
        return Err("Corrupt cache accepted".into());
    }
    Ok(())
}

/// Reclaim only updater-owned packages superseded by a successful installation.
/// # Errors
/// Returns an unexpected deletion or retained package.
#[test]
fn cleanup_respects_pending_downloads() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let root = dir.path();
    let keep = [
        "pancake-1.0.0-windows-x64-full.nupkg",
        "pancake-1.1.0-windows-x64-full.nupkg",
        "pancake-data.deb",
        "settings.json",
    ];
    let obsolete = [
        "pancake-0.9.1-windows-x64-full.nupkg",
        "pancake-1.0.0-windows-x64-delta.nupkg",
        "pancake_1.0.0_amd64.deb",
    ];
    for name in keep.iter().chain(&obsolete) {
        fs::write(root.join(name), b"test")?;
    }
    prune(root, "1.0.0")?;
    if keep.iter().any(|name| !root.join(name).exists())
        || obsolete.iter().any(|name| root.join(name).exists())
    {
        return Err("Incorrect update cache retention".into());
    }
    Ok(())
}

/// Noninteractive `PackageKit` requests suppress the system authentication prompt.
/// # Errors
/// Returns an error if the command prevents authorization or changes the package path.
#[test]
fn packagekit_allows_system_authorization() -> Result<()> {
    let package = Path::new("/home/a user/pancake_1.0.0_amd64.deb");
    let command = packagekit(package);
    if command.get_program() != "/usr/bin/pkcon"
        || command.get_args().ne([
            std::ffi::OsStr::new("--allow-untrusted"),
            std::ffi::OsStr::new("install-local"),
            package.as_os_str(),
        ])
    {
        return Err("Expected an interactive request for the verified package".into());
    }
    Ok(())
}
