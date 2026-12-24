//! Time the same preview entry points used for desktop originals, tiles and resident results.

use std::error::Error;
use std::io::Write as _;
use std::path::Path;
use std::time::Instant;

use pancake::image_io;
#[cfg(not(audit_baseline))]
use pancake::preview::Source;
use pancake::preview::{Quality, Raster};

/// Retain the output through the timed region, excluding destruction and logging.
fn measure(
    name: &str,
    frame: &Path,
    build: impl FnOnce() -> Result<Raster, String>,
) -> Result<(), Box<dyn Error>> {
    let start = Instant::now();
    let raster = std::hint::black_box(build()?);
    let elapsed = start.elapsed().as_micros();
    let [width, height] = raster.size;
    writeln!(
        std::io::stdout().lock(),
        "{},{name},{width},{height},{elapsed}",
        frame.display()
    )?;
    Ok(())
}

/// Compare a display miss with sampling an already decoded image.
fn main() -> Result<(), Box<dyn Error>> {
    for arg in std::env::args_os().skip(1) {
        let path = Path::new(&arg);
        for _ in 0..6 {
            measure("viewer", path, || {
                #[cfg(audit_baseline)]
                {
                    Raster::source(path, [1920, 1080]).map(|(raster, _)| raster)
                }
                #[cfg(not(audit_baseline))]
                {
                    Source::open(path)?.sample(Quality::Fit([1920, 1080]))
                }
            })?;
            measure("thumbnail", path, || {
                #[cfg(audit_baseline)]
                {
                    Raster::sample(&image_io::decode(path)?, Quality::Thumbnail)
                }
                #[cfg(not(audit_baseline))]
                {
                    Source::open(path)?.sample(Quality::Thumbnail)
                }
            })?;
            let image = image_io::decode(path)?;
            let fit = if image.width() > image.height() {
                [1620, 1080]
            } else {
                [720, 1080]
            };
            for (name, size) in [("resident", [1920, 1080]), ("fit", fit)] {
                measure(name, path, || {
                    Raster::sample(&image, Quality::Viewport(size))
                })?;
            }
        }
    }
    Ok(())
}
