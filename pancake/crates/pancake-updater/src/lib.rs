//! Signed, opt-in native installation with event-driven transfer progress.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use ring::{digest, signature};
use semver::Version;
use serde::{Deserialize, Serialize};
use tempfile::NamedTempFile;

#[cfg(test)]
mod tests;

/// Recoverable updater failure.
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
/// Raw public key, hex encoded. Private key lives outside the source tree.
const KEY: &str = include_str!("../public.hex");
/// The feed never supplies an executable URL or command.
const ORIGIN: &str = "https://apt.pancake.penukonda.me";
/// Bounded even with chunked transport.
const LIMIT: u64 = 131_072;

/// Enabled explicitly in the distribution workflow only.
pub const DISTRIBUTION: bool = option_env!("PANCAKE_NATIVE_DISTRIBUTION").is_some();

/// Shared installation settings.
#[derive(Clone, Copy, Debug, Default, Deserialize, Serialize)]
pub struct Settings {
    /// Manual checks only.
    pub manual: bool,
    /// Stage on launch and install after a clean quit.
    pub automatic: bool,
    /// Include release candidates.
    pub preview: bool,
    /// Time of last successful background or manual check.
    pub checked: u64,
}

/// Per-user updater state, independent of workspace files.
/// # Errors
/// Returns a profile directory failure.
fn directory() -> Result<PathBuf> {
    let dir = dirs::data_local_dir()
        .ok_or("No local profile")?
        .join("PancakeStacker")
        .join("updates");
    fs::create_dir_all(&dir)?;
    Ok(dir)
}

/// Retain the installed base for deltas and staged newer releases. Unknown names stay untouched.
/// # Errors
/// Returns an unreadable cache directory or removal failure.
fn prune(dir: &Path, current: &str) -> Result<()> {
    let installed = Version::parse(current)?;
    for item in fs::read_dir(dir)? {
        let entry = item?;
        let name = entry.file_name();
        let Some(name) = name.to_str() else {
            continue;
        };
        let deb = name
            .strip_prefix("pancake_")
            .and_then(|v| v.strip_suffix("_amd64.deb"));
        let archive = name.strip_prefix("pancake-").and_then(|v| {
            [
                "-windows-x64-full.nupkg",
                "-windows-x64-delta.nupkg",
                "-macos-arm64-full.nupkg",
                "-macos-arm64-delta.nupkg",
            ]
            .into_iter()
            .find_map(|suffix| v.strip_suffix(suffix))
        });
        let Some(version) = deb.or(archive).and_then(|v| Version::parse(v).ok()) else {
            continue;
        };
        if (version < installed || (version == installed && !name.ends_with("-full.nupkg")))
            && entry.metadata()?.is_file()
        {
            fs::remove_file(entry.path())?;
        }
    }
    Ok(())
}

/// Current Unix timestamp.
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

impl Settings {
    /// Read preferences, preserving manual mode when a profile cannot be read.
    #[must_use]
    pub fn load() -> Self {
        let read = || -> Result<Self> {
            let path = directory()?.join("settings.json");
            if !path.try_exists()? {
                return Ok(Self::default());
            }
            Ok(serde_json::from_reader(File::open(path)?.take(LIMIT))?)
        };
        read().unwrap_or_else(|_| Self {
            manual: true,
            ..Self::default()
        })
    }

    /// Publish one complete preferences file.
    /// # Errors
    /// Returns a profile or atomic rename failure.
    pub fn save(self) -> Result<()> {
        let dir = directory()?;
        let mut tmp = NamedTempFile::new_in(&dir)?;
        serde_json::to_writer(&mut tmp, &self)?;
        let _published = tmp.persist(dir.join("settings.json"))?;
        Ok(())
    }

    /// Test once at launch. Clock regression must not suppress checks permanently.
    #[must_use]
    pub fn due(self) -> bool {
        let current = now();
        !self.manual && (current < self.checked || current.saturating_sub(self.checked) >= 86_400)
    }

    /// Record a successful check.
    pub fn record(&mut self) {
        self.checked = now();
    }
}

/// Signed file identity.
#[derive(Clone, Debug, Deserialize)]
struct Asset {
    /// Single safe filename.
    name: String,
    /// Encoded byte count.
    size: u64,
    /// Lowercase digest.
    sha256: String,
}

/// Only attempt a delta with the exact authenticated local base.
#[derive(Clone, Debug, Deserialize)]
struct Delta {
    /// Previous package.
    base: Asset,
    /// Velopack patch.
    patch: Asset,
}

/// Platform-specific payload.
#[derive(Clone, Debug, Deserialize)]
struct Package {
    /// Independently installable package.
    full: Asset,
    /// Optional incremental alternative.
    delta: Option<Delta>,
}

/// Signed release, after authenticating the exact JSON bytes.
#[derive(Debug, Deserialize)]
struct Feed {
    /// Application version, not the archive schema.
    version: String,
    /// Human-readable release notes.
    notes: String,
    /// Exact platform keys.
    packages: BTreeMap<String, Package>,
}

/// Transport wrapper.
#[derive(Deserialize)]
struct Envelope {
    /// UTF-8 JSON message.
    body: String,
    /// Hex Ed25519 signature.
    signature: String,
}

/// Verify before interpreting any release metadata.
/// # Errors
/// Returns a signature or decoding failure.
fn verify(bytes: &[u8], key: &str) -> Result<Feed> {
    let envelope: Envelope = serde_json::from_slice(bytes)?;
    signature::UnparsedPublicKey::new(&signature::ED25519, hex::decode(key.trim())?)
        .verify(envelope.body.as_bytes(), &hex::decode(envelope.signature)?)
        .map_err(|_| "Invalid Pancake release signature")?;
    Ok(serde_json::from_str(&envelope.body)?)
}

/// Compare semantic precedence including release candidates.
/// # Errors
/// Returns a version syntax failure.
fn eligible(current: &str, candidate: &str, preview: bool) -> Result<bool> {
    let next = Version::parse(candidate)?;
    Ok(next.build.is_empty()
        && (next.pre.is_empty() || (preview && next.pre.as_str().starts_with("rc.")))
        && next.cmp_precedence(&Version::parse(current)?).is_gt())
}

/// Fetch one fixed-origin resource, refusing redirects and partial content.
/// # Errors
/// Returns a transport failure.
fn get(path: &str, timeout: u64) -> Result<ureq::Body> {
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .max_redirects(0)
        .timeout_global(Some(Duration::from_secs(timeout)))
        .build()
        .into();
    let response = agent.get(format!("{ORIGIN}/{path}")).call()?;
    if response.status() != 200 {
        return Err("Incomplete update response".into());
    }
    Ok(response.into_body())
}

impl Asset {
    /// Bind an authenticated record to the installer format on this host.
    /// # Errors
    /// Returns a version, platform or file identity mismatch.
    fn bind(&self, version: &str, target: &str) -> Result<()> {
        self.validate()?;
        let name = match target {
            "linux-amd64" => format!("pancake_{version}_amd64.deb"),
            "macos-arm64" | "windows-x64" => format!("pancake-{version}-{target}-full.nupkg"),
            _ => return Err("Unsupported target".into()),
        };
        if self.name != name {
            return Err("Update package does not match the release".into());
        }
        Ok(())
    }

    /// Reject path components, unknown digests and unreasonable budgets.
    /// # Errors
    /// Returns a size or path validation failure.
    fn validate(&self) -> Result<()> {
        if !(1..=2_147_483_648).contains(&self.size)
            || self.name.len() > 160
            || !self.name.starts_with("pancake")
            || !self
                .name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
            || hex::decode(&self.sha256)?.len() != 32
        {
            return Err("Invalid Pancake update asset".into());
        }
        Ok(())
    }

    /// Authenticate the same bytes sent to disk, with cancellation at each block.
    /// # Errors
    /// Returns a read, write, cancellation or verification failure.
    fn copy(
        &self,
        mut input: impl Read,
        mut output: impl Write,
        mut progress: impl FnMut(u64) -> bool,
    ) -> Result<()> {
        let mut hash = digest::Context::new(&digest::SHA256);
        let mut buf = vec![0_u8; 65_536];
        let mut total = 0_u64;
        loop {
            let count = input.read(&mut buf)?;
            if count == 0 {
                break;
            }
            total = total
                .checked_add(u64::try_from(count)?)
                .ok_or("Oversized download")?;
            if total > self.size {
                return Err("Update exceeds signed size".into());
            }
            if !progress(total) {
                return Err("Update cancelled".into());
            }
            let block = buf.get(..count).ok_or("Invalid read")?;
            hash.update(block);
            output.write_all(block)?;
        }
        if total != self.size || hex::encode(hash.finish()) != self.sha256 {
            return Err("Update verification failed".into());
        }
        Ok(())
    }

    /// Recheck cached packages before trusting them, including on restart.
    /// # Errors
    /// Returns a cache access or integrity failure.
    fn verified(&self, dir: &Path) -> Result<PathBuf> {
        self.validate()?;
        let path = dir.join(&self.name);
        let metadata = path.symlink_metadata()?;
        if !metadata.is_file() || metadata.len() != self.size {
            return Err("Invalid cached package".into());
        }
        self.copy(File::open(&path)?, std::io::sink(), |_| true)?;
        Ok(path)
    }

    /// Preserve earlier complete downloads until their replacement is verified.
    /// # Errors
    /// Returns a network, verification or storage failure.
    fn download(&self, dir: &Path, progress: &mut impl FnMut(u64, u64) -> bool) -> Result<PathBuf> {
        self.validate()?;
        if let Ok(cached) = self.verified(dir) {
            return Ok(cached);
        }
        let mut tmp = NamedTempFile::new_in(dir)?;
        self.copy(
            get(&format!("pool/{}", self.name), 1800)?.into_reader(),
            &mut tmp,
            |n| progress(n, self.size),
        )?;
        tmp.as_file().sync_all()?;
        let path = dir.join(&self.name);
        let _published = tmp.persist(&path)?;
        Ok(path)
    }
}

/// An authenticated, newer release matched to this installation.
#[derive(Clone, Debug)]
pub struct Release {
    /// Display version.
    pub version: String,
    /// Plain text notes.
    pub notes: String,
    /// Chosen platform.
    package: Package,
}

/// Determine package identity, preventing portable or development binaries from updating another install.
/// # Errors
/// Returns a build or target selection failure.
fn platform() -> Result<&'static str> {
    if !DISTRIBUTION {
        return Err("Updates require an official native installation.".into());
    }
    match (std::env::consts::OS, std::env::consts::ARCH) {
        ("linux", "x86_64") => Ok("linux-amd64"),
        ("windows", "x86_64") => Ok("windows-x64"),
        ("macos", "aarch64") => Ok("macos-arm64"),
        _ => Err("Unsupported native platform".into()),
    }
}

/// Look up the latest signed release from the selected channel.
/// # Errors
/// Returns network, version, platform and signature errors.
pub fn check(current: &str, preview: bool) -> Result<Option<Release>> {
    let target = platform()?;
    if let Ok(dir) = directory() {
        // Cleanup is independent of the network and must not prevent recovery.
        let _cleanup = prune(&dir, current);
    }
    let channel = if preview { "preview" } else { "stable" };
    let bytes = get(&format!("updates/{channel}.json"), 12)?
        .with_config()
        .limit(LIMIT)
        .read_to_vec()?;
    let mut feed = verify(&bytes, KEY)?;
    if !eligible(current, &feed.version, preview)? {
        return Ok(None);
    }
    let mut package = feed
        .packages
        .remove(target)
        .ok_or("No update for this platform")?;
    package.full.bind(&feed.version, target)?;
    if let Some(delta) = &package.delta {
        delta.base.validate()?;
        delta.patch.validate()?;
        if target == "linux-amd64"
            || delta.patch.name != package.full.name.replace("-full.", "-delta.")
        {
            return Err("Invalid incremental package".into());
        }
    }
    if package
        .delta
        .as_ref()
        .is_some_and(|delta| delta.base.bind(current, target).is_err())
    {
        package.delta = None;
    }
    Ok(Some(Release {
        version: feed.version,
        notes: feed.notes,
        package,
    }))
}

/// Installed helper paths for Velopack 1.2.161.
/// # Errors
/// Returns an installation layout failure.
fn helper() -> Result<(PathBuf, PathBuf)> {
    let exe = std::env::current_exe()?;
    let parent = exe.parent().ok_or("Invalid install directory")?;
    let (tool, root) = match platform()? {
        "windows-x64" => {
            let root = parent.parent().ok_or("Missing install root")?;
            if !parent.join("sq.version").is_file() || !parent.ends_with("current") {
                return Err("Install Pancake with the Windows Setup executable first.".into());
            }
            (root.join("Update.exe"), root)
        }
        "macos-arm64" => (
            parent.join("UpdateMac"),
            parent.ancestors().nth(2).ok_or("Missing app")?,
        ),
        _ => return Err("This installation uses APT".into()),
    };
    if !tool.is_file() {
        return Err("Missing Velopack installer".into());
    }
    Ok((tool, root.to_owned()))
}

/// Ask `PackageKit` to install just the authenticated local package.
fn packagekit(path: &Path) -> Command {
    let mut command = Command::new("/usr/bin/pkcon");
    let _install = command
        .args(["--allow-untrusted", "install-local"])
        .arg(path);
    command
}

/// Shared lock for every running native CLI and desktop process.
/// The installer must hold it exclusively after normal workspace shutdown.
#[derive(Debug)]
pub struct Session(Option<File>);

impl Session {
    /// Register this process, including noninteractive CLI jobs.
    /// # Errors
    /// Returns an active installation or lock failure.
    pub fn start() -> Result<Self> {
        if !DISTRIBUTION {
            return Ok(Self(None));
        }
        Self::register(&directory()?)
    }

    /// Each process retains a shared lease until normal shutdown.
    /// # Errors
    /// Returns a concurrent installer or inaccessible state file.
    fn register(dir: &Path) -> Result<Self> {
        let file = File::options()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(dir.join("running.lock"))?;
        file.try_lock_shared()
            .map_err(|_| "Pancake is installing an update.")?;
        Ok(Self(Some(file)))
    }

    /// Upgrade without blocking other running jobs.
    /// # Errors
    /// Returns contention if a second process is using this installation.
    fn exclusive(self) -> Result<File> {
        let file = self.0.ok_or("Updates disabled")?;
        file.unlock()?;
        file.try_lock()
            .map_err(|_| "Close other Pancake windows and CLI jobs before updating.")?;
        Ok(file)
    }

    /// Hand off only after all other instances have closed.
    /// # Errors
    /// Returns an active job, authentication or installation failure.
    pub fn install(self, release: &Release, restart: bool) -> Result<()> {
        let file = self.exclusive()?;
        let dir = directory()?;
        if platform()? == "linux-amd64" {
            let path = release.package.full.verified(&dir)?;
            // The APT backend classifies every local file as untrusted. Only the
            // package bound above to our public key, version and SHA-256 enters
            // this transaction. PackageKit still requires system authorization.
            let status = packagekit(&path).status()?;
            let installed = Command::new("/usr/bin/dpkg-query")
                .args(["-W", "-f=${db:Status-Status} ${Version}", "pancake"])
                .output()?;
            let version = release.version.replace("-rc.", "~rc.");
            if !status.success()
                || !installed.status.success()
                || installed.stdout != format!("installed {version}").as_bytes()
            {
                return Err(
                    "PackageKit could not install Pancake. Use Software Updater or apt upgrade."
                        .into(),
                );
            }
            if restart {
                file.unlock()?;
                let _child = Command::new("/usr/bin/pancake-gui").spawn()?;
            }
        } else {
            let (tool, root) = helper()?;
            let path = release.ready(&dir, &tool)?;
            let mut command = Command::new(tool);
            let _apply = command
                .arg("apply")
                .arg("--package")
                .arg(path)
                .arg("--root")
                .arg(root)
                .arg("--packageDir")
                .arg(dir)
                .arg("--waitPid")
                .arg(std::process::id().to_string());
            if !restart {
                let _command = command.arg("--norestart");
            }
            let _child = command.spawn()?;
        }
        Ok(())
    }
}

impl Release {
    /// Attempt a delta only when both inputs have signed digests.
    fn delta(&self, dir: &Path) -> Option<(&Delta, PathBuf)> {
        let delta = self.package.delta.as_ref()?;
        let base = delta.base.verified(dir).ok()?;
        (delta.patch.size < self.package.full.size).then_some((delta, base))
    }

    /// Stage a full or incremental package, never modifying the running install.
    /// # Errors
    /// Returns network, space, authentication and cancellation errors.
    pub fn download(&self, mut progress: impl FnMut(u64, u64) -> bool) -> Result<()> {
        let dir = directory()?;
        if platform()? != "linux-amd64" {
            let _paths = helper()?;
            if let Some((delta, _)) = self.delta(&dir) {
                let mut cancelled = false;
                let result = delta.patch.download(&dir, &mut |n, size| {
                    cancelled = !progress(n, size);
                    !cancelled
                });
                if result.is_ok() || cancelled {
                    return result.map(drop);
                }
            }
        }
        self.package.full.download(&dir, &mut progress).map(drop)
    }

    /// Rebuild only from authenticated inputs immediately before handing off to the bundled helper.
    /// # Errors
    /// Returns a reconstruction or transfer failure.
    fn ready(&self, dir: &Path, tool: &Path) -> Result<PathBuf> {
        if let Ok(path) = self.package.full.verified(dir) {
            return Ok(path);
        }
        if let Some((delta, base)) = self.delta(dir)
            && let Ok(patch) = delta.patch.verified(dir)
        {
            let path = dir.join("reconstructed.nupkg");
            if path.try_exists()? {
                fs::remove_file(&path)?;
            }
            if Command::new(tool)
                .arg("patch")
                .arg("--old")
                .arg(base)
                .arg("--delta")
                .arg(patch)
                .arg("--output")
                .arg(&path)
                .status()?
                .success()
            {
                return Ok(path);
            }
        }
        self.package.full.download(dir, &mut |_, _| true)
    }
}
