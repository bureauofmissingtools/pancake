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
