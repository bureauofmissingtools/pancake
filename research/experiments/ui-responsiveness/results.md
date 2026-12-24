# Screen-resolution scrubbing after the performance changes

24 December 2026 · [BUE-305](https://linear.app/missing-tools/issue/BUE-305) · [Baseline audit](audit.md) · [Reproduction guide](README.md)

At **33 ms per step**, the Linux desktop viewer showed all eight 24 MP JPEGs in order in each of four keyboard and four hover sweeps. The baseline showed frames 1, 2 and 8. The median wait after the last input fell from **214 ms to 2.86 ms**. The cache was warm for this test. A jump to an unprepared photograph still has to wait for decoding.

## Input to first matching paint

The table combines four forward sweeps per input method on a stack of twelve 6000×4000 JPEGs at 1× scale. Each sweep has seven intermediate deadlines and a separately timed final destination. Times are medians across launches.

| Measurement | Audit | Updated |
| --- | ---: | ---: |
| Intermediate paints before next input, arrow keys | 8/28 | 28/28 |
| Intermediate paints before next input, mouse hover | 8/28 | 28/28 |
| Intermediate paints within 16.67 ms, both | 16/56 | 56/56 |
| Final wait, arrow keys | 215 ms | 4.55 ms |
| Final wait, hover | 211 ms | 2.61 ms |
| Largest visible gap per sweep | 408 ms | 33.8 ms |
| Window mapped | 143 ms | 140 ms |
| First photograph | 387 ms | 234 ms |
| Nine full filmstrip tiles | 2,379 ms | 717 ms |

Across all 64 new forward requests, median latency was 3.23 ms, nearest-rank p95 was 5.05 ms and the maximum was 10.39 ms. All 64 reverse requests also painted in order, with a p95 of 18.13 ms and maximum of 22.06 ms. The reverse hover sweeps occasionally exceeded one 60 Hz refresh. These are sample statistics for one machine. Computing an equivalent baseline percentile from only the frames that appeared would exclude 40 skipped requests.

### Other forward sweeps

Counts combine both input methods. Each cell covers two launches unless noted. The last column combines the two input methods and includes the wait for the last frame even if earlier frames missed their deadlines.

| Stack | Intermediate deadlines met before | After | Median final wait before → after |
| --- | ---: | ---: | ---: |
| 24 MP JPEG at 2× display scale | 4/14 | 14/14 | 231 → 7.2 ms |
| Portrait 24 MP JPEG | 4/14 | 13/14 | 216 → 9.6 ms |
| Tagged 24 MP JPEG | 4/14 | 14/14 | 614 → 4.3 ms |
| 24 MP RGB8 TIFF | 4/14 | 14/14 | 291 → 2.7 ms |
| 12 small JPEGs | 14/14 | 14/14 | 3.5 → 3.2 ms |
| 4,096 small JPEGs, four launches | 0/28 | 28/28 | 168 → 2.6 ms |
| 1,000 small JPEGs at 17 ms per step | 0/14 | 11/14 | 39 → 12.3 ms |

Across the full 33 ms forward matrix, 195 of 196 intermediate steps appeared before the next input and 190 were within 16.67 ms. The portrait keyboard run had one late frame. The 100 and 250 ms sweeps showed all eight destinations for both input methods. Median first photograph for 4,096 files fell from 568 to 218 ms. The long-stack test visits the first nine positions in a large catalog. It does not warm every file.

## Preview generation on a cache miss

Milliseconds per independent call, median of five after one warm-up. Each cell shows the audit followed by the new build. The native application can generate the tile and viewer from the same decode. The browser measurements include transfer of RGBA from the packaged source worker and exclude canvas presentation.

| Original | Native viewer | Native tile | Chrome viewer | Chrome tile |
| --- | ---: | ---: | ---: | ---: |
| 1200×800 JPEG | 4.1 → 3.5 | 4.7 → 2.8 | 24.8 → 14.8 | 14.3 → 12.2 |
| 24 MP JPEG | 131.7 → 106.6 | 257.3 → 98.2 | 416.8 → 376.7 | 330.9 → 285.4 |
| Portrait 24 MP JPEG | 142.6 → 105.2 | 251.1 → 98.6 | 465.4 → 358.4 | 332.1 → 283.2 |
| Tagged 24 MP JPEG | 390.4 → 114.5 | 251.4 → 99.0 | 484.7 → 458.5 | 334.3 → 285.3 |
| 24 MP RGB8 TIFF | 210.0 → 77.8 | 197.3 → 68.3 | 176.0 → 136.3 | 99.0 → 53.3 |

In a physical 1920×1080 pane both engines now return 1620×1080 for a 3:2 landscape and 720×1080 for a 2:3 portrait. Previously they returned 1920×1280 and 1920×2880. The new portrait raster uses 86% fewer pixels. Small images stay at native resolution. Zoom leaves the fitted image in place and requests the visible area aligned to 64-pixel source blocks, capped at the original resolution.

## Interpretation and limits

- Both apps prepare nearby frames in the direction of travel, reserving some room for reversal. The fitted source cache is bounded by 64 entries and 128 MiB of RGBA. In-flight decodes, displayed images, GPU copies, zoom detail and result caches are additional. Desktop cache hits use a separate worker to revalidate metadata. On the web, a pending neighbor keeps its request ID through promotion or reversal.
- The filmstrip now mounts the visible tiles and a small margin. The separate Files list can still scale with catalog length. Displaying a cached result skips a full result load. Cold result reads, durable result storage, catalog validation, and verification of editing donors can still incur latency.
- Cold Chrome initialization plus the first JPEG was 2.86 s versus 2.54 s in one isolated run each. The benchmark does not establish a browser startup improvement. Worker miss times still exceed one refresh. No physical GPU, remote storage, RAW stack or browser input-to-paint benchmark is represented here.
- Same Linux machine, Xvfb software renderer, 34 fresh launches, 120 native samples and 60 Chrome samples per revision. The rerun used the changes based on `c9a5f199` and the audit used `f90a7a70`. Source generation and input schedules are unchanged. The rerun staged the 100–4,096-file fixtures on tmpfs to conserve disk. OS caches were not flushed and some runs overlapped other builds. Use the catalog comparisons for warm interaction, with less confidence in cold file access. XDamage reports center-pixel changes, not monitor scanout. The app had time to prepare frames before each sweep.
