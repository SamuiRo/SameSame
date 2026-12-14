# Project Status and Roadmap

Last updated: 2026-10-09

This document is the handoff point for continuing SameSame development in a new
chat or work session. Read it together with the root `README.md`,
`docs/USAGE.md`, and `docs/CONFIG.md`.

The current package version is `1.22.0`. Stages A through E, and Stage F
except its corpus-dependent items, are implemented — see
`docs/AUDIT-1.7.0.md` for full findings, fixes, and regression coverage.

**Start here if you are picking this up fresh: `docs/AUDIT-1.8.0.md`.** That
audit measured the 1.8.0 matcher against the real 276-video test library
(`S:\Daedalus\Kiroku\TestLib`) and found that a full scan would have taken
**~39 hours**, because F-25's lowered alignment floor and F-27's five
offsets together made the expensive alignment recheck fire on essentially
every duration-compatible pair, uncached. 1.9.0 fixes that (A-01) by
sampling each video once on an absolute-time grid, caching it, and aligning
by integer shifts over cached hashes:

1.9.1 then fixed a defect in that fix (A-13): the grid cadence was chosen to
bound the sample count, which made it 32 seconds for a typical episode — too
coarse to resolve the few seconds of offset that separate two releases of
the same episode. It is now a fixed 2 seconds, built in one decode pass.

| | 1.8.0 | 1.9.0 | 1.9.1 |
| --- | ---: | ---: | ---: |
| Alignment cost per pair | 10.3-12.3 s | 1.3 ms | 4.5 ms |
| Full library scan, warm cache | ~39 hours | 32 s | **105 s** |
| Video matches at the default | 82 (many false) | 105 | **129** |
| Lowest labelled true positive | — | 15.25 | **34.00** |

`video_threshold` moved `15.0` → `20.0` as part of the same work, this time
derived from all 22 849 compatible pairs of the real library rather than
from 76 curated pairs (A-02). The 15-19 band was dominated by cross-title
false positives, including different episodes of the same show. After A-13
the two classes separate with nothing at all between `18.72` and `28.44`,
so `20.0` sits inside an empty gap rather than on a knife edge.

From the earlier `1.7.0` audit: similar-match results are grouped into
transitive clusters instead of pairs (F-23), scans and folder consolidation
batches actually stop when cancelled (F-02, F-12), `anthropic` is an optional
`ai` extra (F-19), folder comparison runs per-directory (F-16), the desktop
GUI remembers scan settings via `QSettings` (F-18), and the HTML report is
English-only with a search/filter box (F-20).

A real, user-confirmed labelled corpus exists at
`docs/threshold-real-manifest.json` (76 video/image pairs across roughly 20
titles from a local test library the user built specifically for this work,
local/gitignored; titles are anonymized as "Title A", "Title B", etc. in
`docs/AUDIT-1.7.0.md` and `docs/THRESHOLDS.md`; treat this as
the stable baseline — the user has indicated they've likely exhausted what
they can readily label). F-27 (alignment-recheck offset sweep) and **F-24
(similarity rescale) are both now done** — see `docs/AUDIT-1.7.0.md`'s
2026-07-31 and four 2026-08-01 updates for the full before/after numbers.

**F-24 changed what threshold numbers mean.** Video/image/audio similarity
is now a *calibrated* confidence (`0` = indistinguishable from unrelated
content, `100` = identical) instead of a raw Hamming-based percentage with a
~50% noise floor — see `docs/THRESHOLDS.md` for the full explanation and
migration notes. **All three defaults are now measured rather than carried
over**, and in two of the three cases the measurement changed the scoring
formula, not just the number:

| | pre-F-24 | F-24 | measured | derived in |
| --- | ---: | ---: | ---: | --- |
| `video_threshold` | `85` | `15` | **`20`** | 1.9.0-1.9.1 (A-02) |
| `image_threshold` | `90` | `80` | **`60`** | 1.9.2 (A-06) |
| `audio_threshold` | `94` | `88` | **`60`** | 1.9.3 (A-14) |

At `15.0` the 76-pair corpus reached 52/61 confirmed matches (85%) with 0
false positives *on that corpus* — but A-02 showed that result does not
transfer to a library scan, which compares three orders of magnitude more
unrelated pairs and does produce false positives at `15.0`.

F-30 was closed in 1.9.1, and its premise was wrong: the misses it named
were alignment failures, not a descriptor ceiling. Its reasoning ("this
episode has essentially no duration delta, yet still scores low, so
alignment is not the cause") assumed alignment means *duration*
compensation — but a same-duration pair can still be offset in time, and at
1.9.0's 32-second grid cadence a 6-second offset was invisible. See A-13.

## Current State

Implemented:

- recursive scanning of one or more input folder trees;
- exact duplicate detection for every explicitly included file extension using
  partial and full hashes;
- video similarity using 15 sampled ffmpeg frames and perceptual hashes;
- a second, absolute-time alignment grid per video (one frame every 2s, built
  in a single decode pass), cached in SQLite and versioned separately, so
  time-shifted duplicates align by integer offset over cached hashes instead
  of re-decoding a file per candidate offset per pair;
- alignment applied to every duration-compatible pair, with no score floor
  and no duration-delta gate, at about a millisecond per pair;
- versioned video fingerprints with monotonic sequence alignment;
- ratio/delta duration gating that permits ordinary alternate cuts while
  excluding single episodes from multi-episode compilations;
- image similarity using calibrated perceptual structure over eight
  dihedral views (four rotations, each optionally mirrored), so 90-degree
  rotation and mirroring match exactly, with a uniform border trimmed before
  hashing and average colour acting only as a veto rather than as part of
  the score;
- default image support for JPG/JPEG, PNG, WebP, BMP, GIF, TIFF;
- image matching across resize, JPEG recompression, common format changes,
  90-degree rotation, mirroring, and letterboxing or page margins;
- audio similarity using ffmpeg's Chromaprint muxer, aligned over ±30
  seconds of offset by probing every shift and scoring only the winner;
- default audio support for MP3, FLAC, WAV, M4A, AAC, Ogg, Opus, WMA, AIFF;
- audio matching across codec, bitrate, container, and moderate volume changes;
- separate cached video, image, and audio fingerprints in SQLite;
- transitive content clusters combining exact relationships with video, image, or audio
  similarity relationships, exposed as a single review case (with a
  per-pair evidence matrix) instead of one case per pairwise match, and used
  for both folder Jaccard scoring and keeper-based batch cleanup;
- corrected folder Jaccard scoring that includes unmatched files in the union;
- per-directory folder comparison (comparing each file's containing folder,
  not only the collection root), with the collection-root comparison kept as
  an additional roll-up when several roots are scanned, and a shared-cluster
  prefilter so unrelated directories are never generated as a candidate pair;
- HTML and JSON reports with exact, video, image, audio, mixed-evidence,
  folder, and name sections, grouped by cluster; the HTML report is
  English-only with a live search/filter box and per-section result counts;
- optional Anthropic, LM Studio, or local heuristic title normalization
  (Anthropic requires the `ai` extra: `pip install -e ".[ai]"`);
- parent-folder context for generic names such as `01 - Episode 1`, preventing
  same-number episodes from unrelated seasons becoming identical name keys;
- numpy-vectorized, tiled image comparison that scores every candidate pair
  directly instead of pre-filtering with Hamming-radius blocking, which had
  no selectivity left at the shipped threshold on a large library (A-18),
  writing every full-size intermediate in place and sized by a measured tile
  sweep rather than by intuition (A-36);
- degenerate-descriptor vetoes on both image and audio: two flat colours
  and two pure tones each produce near-identical descriptors, so pairs
  whose descriptors carry no information are refused rather than scored;
- reproducible synthetic/manifest threshold benchmark with FP/FN metrics;
- deduplication of resolved file paths discovered through overlapping roots;
- automatic migration of older cache databases with image/audio columns.
- reusable `ScanService` orchestration independent of argparse and PySide6;
- structured stage, item-progress, warning, completion, cancellation, and
  failure events, throttled to at most ~10 progress events/second so a large
  library does not flood the Qt event loop with one signal per file;
- cooperative cancellation of every fingerprinting stage that drops the
  queued backlog instead of waiting for it to finish (`cancel_futures=True`),
  and retains already committed cache work — which is now a real guarantee
  rather than a technicality: every stage commits at most 30 seconds of work
  at a time, so a cancel during the 26-minute alignment-grid build keeps what
  it has already paid for instead of discarding all of it (A-20);
- a recorded failure marker for files whose alignment grid cannot be built, so
  an unreadable file is not re-decoded on every subsequent scan (A-20);
- `ScanResult` with scanned records and basic review metadata;
- lazy read-only probing of container, codec, resolution, frame rate, audio and
  subtitle tracks, chapters, and attachments.
- optional PySide6 desktop shell exposed through `samesame-gui`;
- multiple-root selection and scan settings with a background worker;
- `QSettings`-backed persistence of collection roots, thresholds, worker
  count, ffmpeg/ffprobe paths, quarantine path, skip flags, window geometry,
  and splitter sizes across launches; the unsafe-recycle opt-in is
  deliberately excluded and always starts unchecked;
- responsive progress, warning logs, and cooperative cancel control;
- filters for all seven report categories (including mixed-evidence clusters);
- side-by-side image/video/audio preview with synchronized video seeking;
- detailed per-file metadata, open-file/open-folder controls, and report export.
- keep and ignore review states persisted by stable cluster-level result-group IDs;
- SHA-256 preflight and immediate pre-action identity verification;
- reversible quarantine with collection-relative paths and collision handling;
- operating-system recycle-bin integration through optional `Send2Trash`;
- persistent SQLite operation journal (WAL mode, shared busy timeout) with
  requested/completed/failed states;
- journal-driven restore for completed quarantine operations;
- a confirmed quarantine purge that permanently deletes the quarantined files
  and marks their operations irreversible while keeping their recorded
  identities, refusing any journalled destination that does not resolve inside
  the configured quarantine root (A-32);
- cluster-level batch quarantine (any content-backed category, not just
  exact groups) that preserves the selected keeper;
- background file actions and explicit confirmation flows;
- mutation controls restricted to content-backed evidence (exact, video,
  image, audio, or mixed).
- independent source-preserving transcoding backend and `samesame-transcode` CLI;
- four anime presets for libx265, AV1 NVENC, and HEVC NVENC;
- FFmpeg encoder registration and hardware-initialization capability checks;
- sequential queue with progress, cancellation, dry-run, JSON output, and logs;
- MKV stream/metadata preservation and post-encode duration, stream, chapter,
  and first-frame decode validation.
- desktop transcode queue launched from reviewed video results;
- asynchronous preset capability status, progress, cancel, retry, output, and
  diagnostic-log controls;
- before/after media metadata, size, and savings display;
- separately confirmed quarantine-first promotion with conflict checks,
  content verification, journal integration, and rollback attempt.
- dedicated folder-based video-compression tab with recursive metadata loading,
  per-file checkboxes, and extension/size/duration batch selection;
- request-scoped custom libx265, AV1 NVENC, and HEVC NVENC presets that reuse
  the existing capability checks, source-preserving queue, and output validation.
- cycle-safe, unlimited-depth folder traversal with linked-directory support,
  broader video extensions, and visible rows even when metadata probing fails;
- every ffmpeg/ffprobe subprocess call forces UTF-8 text decoding instead of
  the OS locale codepage, so non-ASCII paths and metadata (e.g. Cyrillic
  filenames on a non-UTF-8 Windows locale) can no longer make "Load videos"
  abort partway through with a silently `None` stdout and an unrelated-looking
  `TypeError` (A-33);
- the transcode queue dialog's close handler now goes through `reject()`
  instead of accepting the close event directly, so `finished` always fires
  before `WA_DeleteOnClose` destroys it; MainWindow's held reference is
  reliably cleared, instead of surviving as a stale wrapper around an
  already-deleted dialog that raised a shiboken `RuntimeError` the next time
  "Open compression queue" tried to reuse it (A-34);
- optional post-encode cleanup that defaults to reversible quarantine and acts
  only after output validation and source SHA-256 identity verification;
- a hard size gate ahead of that cleanup: an encode that is not smaller than its
  source is deleted rather than committed and its job is reported as skipped, so
  the source stays untouched and is never handed to cleanup (A-29);
- three output layouts: in-place replacement (the default, giving every result
  its source's exact path and name), a mirrored tree under a chosen output
  folder with original filenames, and the original beside-the-source naming.
  Replacement stages the encode next to its source and moves it onto the final
  path only after cleanup succeeds, re-verifying SHA-256 after the move and
  restoring the original when the move fails and the cleanup was reversible;
- three selectable cleanup modes — reversible quarantine (the default), the
  operating-system Recycle Bin (still gated by the red unsafe opt-in), and
  permanent delete — each confirmed on its own terms before the queue starts;
- a standing warning, shown in the compression tab and repeated in the start
  confirmation, when the quarantine folder sits on the same volume as the
  sources: that move is a rename, so it releases nothing and the run ends with
  less free space than it began with (A-30);
- duplicate-review batch cleanup checklist with quick select-all-except-current,
  quarantine/recycle actions, all-files warnings, per-file identity checks, and journaling.
- third desktop Folder consolidation tab with editable final title names,
  explicit source-folder to target-subfolder mappings, and exact per-file previews;
- conflict-safe consolidation that never overwrites existing paths, rechecks
  preview identity, SHA-256-verifies every move, rolls failed batches back,
  can be cancelled between files (closing the window requests it too), and
  supports SHA-256-verified undo of the latest completed or cancelled batch;
- automatic cleanup of empty source folders only after a fully successful
  consolidation batch.

The scanner CLI remains report-only. The desktop interface modifies a source only
after an explicit quarantine confirmation, or an unsafe recycle opt-in, and a successful identity
preflight. Duplicate review still offers no permanent delete; post-compression
cleanup does, as one of three explicitly chosen modes, because quarantining an
original inside the same volume frees none of the space the option exists to
reclaim (A-30). It is never the default, it is refused unless the caller passes
`allow_permanent_delete`, and it still runs the same SHA-256 identity check as
quarantine. Encoding always creates and
validates a new MKV and keeps the original; an encode that comes out no smaller
than its source is discarded and reported as skipped, so an already-efficient
file can never be traded for a larger one; promotion is a later explicit,
quarantine-first action.

## Supported Behavior

- One input root: finds duplicates within that tree, including folder-pair
  similarity between subfolders under it.
- Multiple input roots: finds duplicates within and across all trees, and
  additionally calculates a coarser folder-pair similarity between the roots
  themselves.
- Traversal is recursive through all nested subfolders.
- Default scanning covers common video, image, and audio formats.
- Python callers can run scans without terminal output through
  `dedupe.service.ScanService`, receive typed events, cancel through a
  thread-safe token, and request detailed metadata only for selected files.
- Desktop users can run the optional `samesame-gui` interface without changing
  the CLI-only dependency footprint.
- Quarantine is the reversible default. OS recycle is blocked unless the user
  explicitly enables the red unsafe option because Windows may delete permanently.
- Python callers can use `dedupe.transcode.TranscodeQueue`; CLI users can run
  `samesame-transcode` independently of scanning and the desktop interface.
- Desktop users can queue reviewed videos, inspect capability and validation
  results, and explicitly promote an output only after source quarantine.

## Verification Completed

**Current, as of `1.19.0`:** the suite is **208 tests plus 38 subtests**, all
passing under both `unittest` and pytest in the project-local Python 3.11.9
virtual environment, with `ruff check` / `ruff format --check` clean and a
**32-error** `mypy` baseline (one fewer than the previously documented 33;
unrelated to these releases).

The itemised list below describes what that coverage verifies. It was written
at the `1.7.0` release and the individual entries still hold, but treat the
counts above — not any number inside the list — as current (A-25).

- Service coverage verifies structured events, warnings, failure reporting,
  cooperative cancellation/cache preservation, review metadata, and stable
  GUI progress without constructing terminal progress locks in Qt workers.
- Service coverage verifies structured events, warnings, failure reporting,
  cooperative cancellation/cache preservation, review metadata, and stable
  GUI progress without constructing terminal progress locks in Qt workers.
- GUI coverage verifies all result-category adapters, offscreen window startup,
  and an end-to-end background scan through the Qt event loop.
- Action coverage verifies scan-to-preflight failures, pre-action changes,
  SHA-256 quarantine validation, collision allocation, journal persistence,
  safe recycle blocking/explicit delegation, Windows sharing-violation retry,
  exact-batch keeper equality, rollback after failed move verification, batch
  quarantine, and restore through a Qt worker.
- Consolidation coverage verifies folder/name suggestions, numeric titles,
  path validation, conflict previews, changed-file rejection, verified batch
  execution, rollback, journal persistence, and undo.
- Ruff passes with no findings.
- A real ffmpeg integration test passes with ffmpeg/ffprobe
  `2026-06-15-git-44d082edc8`. It generates a short source video, a resized
  recompressed AVI, an MKV with one second appended, and an unrelated control.
- A real audio integration test generates WAV sources and confirms matching
  across MP3, FLAC, and volume changes while rejecting an unrelated recording.
- A real x265 integration test preserves two audio tracks, a subtitle track,
  chapter metadata, an MKV attachment, and the non-ASCII-named source.
- An offscreen GUI integration test runs a real x265 queue through Qt signals
  and verifies that the source and validated output both remain available.
- Promotion tests cover successful quarantine-first replacement, preflight
  destination conflicts, and automatic source restore after a simulated move failure.
- Python compilation, JSON config parsing, cache migration, CLI startup, and
  `git diff --check` pass.
- `samesame-benchmark` runs its synthetic corpus with zero false positives
  and zero misses on all three media at the shipped defaults, guarded by
  `tests/test_benchmark_integration.py` (added in 1.10.1 after the tool
  was found to have rotted unnoticed — see A-16).
- Package builds produce both a source archive and a universal wheel; the
  build was last exercised end to end at `1.6.6` (see `docs/AUDIT.md`).
- A recursive CLI test confirms that a resized/recompressed JPEG in a nested
  folder matches its PNG source and appears in HTML/JSON and folder clusters.
- Candidate blocking was checked against generated passing pairs without
  observed false negatives.
- The 27-pair synthetic threshold corpus in `docs/threshold-baseline.json`
  and the 25-pair real video manifest predate the 1.9.x work: their recorded
  numbers are on the pre-F-24 raw scale and against matchers that have since
  changed in both formula and cost. Treat them as history, not as a current
  baseline — the live evidence is the real-library measurement below and the
  per-medium derivations in `docs/AUDIT-1.8.0.md` (A-02, A-06, A-14).
- A full 298-file / 276-video / 97.5 GB real library scan
  (`S:\Daedalus\Kiroku\TestLib`) yields 129 video matches, 14 exact groups,
  61 folder pairs and 4 name hints at the `20.0` default. Re-measured for the
  1.10.1 audit from a completely cold cache: **2192 s end to end** (36.5 min),
  of which the one-time alignment-grid build is about **28 minutes** on 4
  workers — it reads every byte of the library, so it is disk-bandwidth-bound.
  A warm-cache rescan is **105 s**, and reproduces the cold results exactly.
  The pre-1.9.0 matcher would have needed ~39 hours for the same scan
  (`docs/AUDIT-1.8.0.md`, A-01). This supersedes both the earlier "59-file
  collection in about 20 seconds" note and the "114 s warm" figure that sat
  alongside the 105 s one (A-25).
- A full 54,102-file real image-library scan (user-supplied for this work,
  local, not in the repository) closed A-18 in `1.14.0`: 54,056 images, cold
  cache, 16 workers. Image comparison — the part A-18 could not previously
  finish without exhausting memory — took **118 s** across 23,653 tiles and
  found **63,853 image matches**. Those 23,653 tiles are a tile size of `250`:
  the run predates `max_image_candidates`' default being raised, so it does
  not measure the `4000` that `1.14.0` and `1.15.0` actually shipped
  (`docs/AUDIT-1.10.1.md` records the same caveat). A-36 later established
  that `4000` was the slower of the two and restored a measured default.
  Fingerprinting (A-35) took the remaining
  ~37 of the combined ~39m25s fingerprinting-plus-comparison stage. Full
  pipeline including the untouched name-hint/folder stages: **~50 minutes**
  end to end, no memory exhaustion, versus A-18's own ~18 GB estimate for a
  library little more than a third this size. See `docs/AUDIT-1.10.1.md`'s
  "Resolution of A-18" section for the full breakdown, including the
  synthetic 54,000-fingerprint benchmark (917 MB peak, 368 s for an
  exhaustive comparison) this real-library run confirms. A-36 re-ran the same
  library against `1.15.1` and reproduced the 63,853 matches exactly.
- Image matching quality was measured end to end for the first time in
  `1.16.0` (A-37), against an independent pixel-correlation score with a
  random-pair control. Detection is strong from `75` up (median independent
  correlation 0.924-1.000) and mixed at `68.75`, but the `62.5` band the old
  `image_threshold = 60` admitted had a median of **0.324** against **0.333**
  for the 95th percentile of random unrelated pairs - indistinguishable from
  noise, and 38% of all reported matches. Because a phash always sets ~32 of
  64 bits, scores can only be `100 - 3.125*d` for even `d`, so that band is
  removed simply by moving the default to `65`; on the real library the
  largest cluster falls from **11,984 files (22% of the library) to 159**.
  `SETTINGS_SCHEMA_VERSION` moves `3` -> `4` accordingly (A-17).
- `1.17.0` adds eight live-action presets beside the unchanged anime ones:
  six `film_*` (x265 max/balanced/heavy-grain, SVT-AV1 with grain
  synthesis, AV1 and HEVC NVENC) and two `video_*` for phone, camera,
  screen, and web video. All film presets stay 10-bit, NVENC included. Each
  was run end to end through `samesame-transcode`. The same release fixes
  the encoder capability check, whose 64x64 test frame is below current
  NVENC's minimum size, so every NVENC preset (anime included) was reported
  unavailable on an RTX 5070 Ti; it now probes 256x256. Specification:
  `docs/FILM_ENCODING_PRESETS.md`.
- `1.18.0` adds four `game_*` presets for gameplay recordings (AV1 and HEVC
  NVENC, x265, SVT-AV1; 10-bit, frame rate never forced, no grain
  synthesis), each run end to end. Every preset now carries a plain-language
  `usage` line, shown as a tooltip on each dropdown entry and on a round "?"
  beside both preset dropdowns, and printed by `--list-presets`. Tooltips are
  styled white app-wide.
- `1.19.0` rates every video in the compression tab: a **Bitrate** column
  with a Raw / Heavy / Moderate / Compact label and a colour-coded **Worth
  compressing?** verdict (Worth it / Maybe / Skip) with the expected saving,
  re-estimated for whichever preset is selected; a **Worth compressing**
  quick filter; a per-verdict overview line; numeric column sorting; and the
  expected saving of the checked videos in the status line. Probing now
  records video frame rate and per-stream bitrate (including Matroska `BPS`
  tags). Run over the real 1.1 TB / 2,302-file anime library with the
  default `anime_x265_balanced` preset: 242 Worth it (267 GB, ~159 GB
  expected saving), 1,050 Maybe (512 GB), 1,010 Skip (345 GB). Logic:
  `dedupe/transcode/assessment.py`.
- `1.20.0` ships SameSame as a Windows program: a per-user installer
  (`SameSame-<ver>-win64-setup.exe`, Start menu entry, uninstaller in
  *Settings > Apps*, optional `samesame-cli` on PATH) and a no-install zip,
  both with Python and Qt bundled (PyInstaller one-folder build, 210 MB
  unpacked, 69 MB installer). FFmpeg stays an external requirement and the
  GUI now reports on startup when it is missing. The uninstaller offers to
  delete settings, cache, and journal, and never deletes the quarantine.
  `samesame --version` was added. Built and published to GitHub and starbase
  by `tools/release.ps1`; see `docs/RELEASING.md`. Verified: silent install,
  CLI and GUI launch from the install, silent uninstall leaving no program
  files, PATH entry, shortcut, or Apps entry behind.
- `1.20.1` fixes two transcode-queue failures found on the real library.
  (1) Matroska cover art (`cover.jpg`, exposed by FFmpeg as an attached-picture
  video stream) was mapped by `0:v` and fed to the video encoder; a 423x600
  cover made libx265 fail every *86* episode with "Invalid argument". Real video
  is now mapped with `0:V`, and each cover is extracted byte-for-byte and
  re-attached with `-attach` under its own name and MIME type, so the output
  keeps the source's layout (a stream copy would have turned it into an MJPEG
  video track). (2) Permanent delete failed with "[WinError 5] Access is
  denied" on originals with the read-only attribute, leaving validated
  `.samesame-new.mkv` encodes beside them. Delete now clears the attribute
  (restoring it if the delete still fails); quarantine and restore move
  read-only files too and keep the attribute. 217 tests pass, including a
  real-FFmpeg regression with an odd-sized cover.
- `1.20.2` changes only the Windows build. A downloaded 1.20.1 was blocked
  as "Virus detected": the prebuilt PyInstaller bootloader (the `run.exe` stub
  every frozen app starts from) is byte-identical across countless programs,
  malware included, so antivirus ML models flag it. `tools/build_windows.ps1`
  now installs PyInstaller 6.22.3 from source with
  `PYINSTALLER_COMPILE_BOOTLOADER=1`, compiling a SameSame-specific stub with
  MSVC Build Tools (`-PrebuiltBootloader` falls back to the wheel's). UPX was
  already off. Local Defender scans of the installer, zip, and `SameSame.exe`
  are clean; only code signing removes the reputation warning for good.
- `1.21.0` recalibrates the compression tab's **Worth compressing?** verdict
  against real encodes (A-38). The `1.19.0` model assumed a fixed efficient
  bitrate per resolution and ignored file size, so 1 GB 4K episodes read
  *Skip* while 20 MB clips read *Worth it*. Encoding samples with
  `anime_x265_balanced` showed CRF output follows the source: H.264 at
  720p-1080p keeps ~0.28 of its video bits, 4K web upscales 0.73, HEVC BD raws
  0.18, web HEVC 0.6-0.75. The estimate now uses those ratios (by codec,
  modern-codec rawness and resolution), and the verdict needs an absolute
  saving too: under 50 MiB is *Skip*, *Worth it* needs ≥ 50 % and ≥ 150 MiB.
  Efficient HEVC/VP9/AV1 and videos FFmpeg already re-encoded (ENCODER tag)
  are *Skip*; tooltips name the reason. On the 2,100-video library: Worth it
  108 → 1,441 files (~457 GiB expected saving), Skip 1,005 → 236. The table
  is easier to use with long paths: hover shows the full path and file
  details, the Folder column is relative to the loaded folder and resizable,
  long names are elided in the middle, a filter box narrows rows by name or
  folder, and a right-click menu copies paths, shows the file in its folder
  or plays it (Ctrl+C copies, double-click reveals). Cover art listed before
  the video is no longer rated instead of it.
- `1.22.0` adds four `mmd_*` presets for MMD and other 3D anime renders
  (Koikatsu, Blender, VRChat): x265 CRF 21, SVT-AV1 CRF 34, and AV1/HEVC
  NVENC, all 10-bit, frame rate never forced. Each converts RGB sources (MMD's
  AVI exports) to YUV with an explicit BT.709 matrix and tags it, because
  FFmpeg's default BT.601 conversion played back red as 255,23,0; YUV sources
  pass through unchanged. The verdict uses a 2.7 Mb/s reference for the
  family. Each preset ran end to end on a synthetic 1080p60 UT Video AVI and
  was measured (size, VMAF) on one real YouTube MMD short (720x1280 30 fps
  H.264, 2.3 Mb/s). There every preset tripled the file, and the source size
  is only matched at x265 CRF 33 (VMAF ~90): web downloads are not worth
  re-encoding. **Open:** the verdict predicted -66% for that file and would
  call a 10-minute 1080p web MMD video *Worth it*; the flat H.264 ratio
  (`LEGACY_CODEC_RATIO`) does not hold for heavily compressed sources and
  needs more real samples to recalibrate. Spec: `docs/MMD_ENCODING_PRESETS.md`.
- Both `1.16.0` changes were re-validated end to end on the same real
  library with the shipped defaults, warm cache (A-37):

  | | `1.15.0` defaults | `1.16.0` defaults |
  | --- | --- | --- |
  | Image matches | 63,853 | **39,440** |
  | Largest content cluster | **11,984 files** | **159 files** |
  | Content clusters | 6,778 | 7,785 |
  | Files implicated as duplicates | 36,058 | 24,913 |
  | Exact groups reachable in the GUI | 265 of 1,354 | **1,354 of 1,354** |
  | Bulk exact-duplicate plan | not available | 1,354 groups, 1,592 files, 1.49 GB |
  | Image stage, warm | - | 91.1 s, 16.5 MB numpy peak |

  The reported scores now span only 100, 93.75, 87.5, 81.25, 75 and 68.75 -
  the 62.5 band is gone entirely, and clusters separate instead of chaining.
- Every byte-identical group is now listed under "Exact duplicates" in the
  GUI, not only those that no perceptual match absorbed - single-linkage
  clustering had been hiding **1,089 of 1,354** exact groups on the real
  library (A-37). **Quarantine all exact duplicates** clears all of them in
  one confirmed, journalled pass, keeping the shallowest-path copy of each
  group: on the real library **1,354 groups, 1,592 files, 1.49 GB**, with no
  content lost because every file it moves is byte-identical to one that
  stays.
- `--image-orientations canonical` (`1.15.0`) trades detecting rotated/
  mirrored image duplicates (A-15) for speed: profiled at ~22% of per-image
  fingerprinting time and a larger share of the comparison stage, since both
  scale with orientation count. Default remains `full`; cached fingerprints
  are reused regardless of which mode produced them, so switching modes
  needs `--refresh-images` to apply to already-cached files. A cache that
  holds both kinds no longer answers by directory order (A-36): candidates
  are ordered so that a fingerprint which still has its rotation views is on
  the side the comparison reads them from, and the scan warns that the cache
  is mixed.
- The image comparison tile (`max_image_candidates`) was re-derived by
  measurement in `1.15.1` (A-36) after the `1.14.0` raise from `250` to
  `4000` turned out to cost both speed and memory: on 20,000 fingerprints the
  full comparison ran 30.5 s at `250` and 53.4 s at `4000`, with tile buffers
  of 3.6 MB against 912 MB. `_batch_similarity` was rewritten alongside it to
  write every full-size intermediate in place, and requests above `4096` are
  clamped instead of becoming an unguarded multi-gigabyte allocation.
  Re-measured on the same real 54,100-image library, comparison stage only,
  both runs reading one cold-cache fingerprint set:

  | | tile | comparison | peak | image matches |
  | --- | --- | --- | --- | --- |
  | `1.14.0`-`1.15.0` as shipped | `4000` | 296.7 s | 926.6 MB | 63,853 |
  | `1.15.1` | `512` | **77.6 s** | **18.2 MB** | 63,853 |

  **3.8x faster on 1/51st the memory, for a match set verified identical
  pair-for-pair and score-for-score** - and identical to the 63,853 the
  `1.14.0` run recorded, so nothing about detection moved. The 926.6 MB also
  confirms what the shipped default would really have cost: close to the
  synthetic benchmark's 917 MB, not the tile-`250` run's near-nothing.

## Development Environment

The project-local `.venv` uses Python 3.11.9 and has the editable project plus
all `dev` dependencies installed. Activate it with:

```powershell
.\.venv\Scripts\Activate.ps1
python --version
```

`ffmpeg` and `ffprobe` are installed under `C:\ffmpeg\bin`. New terminals
should discover them through the machine PATH. Verify:

```powershell
ffmpeg -version
ffprobe -version
```

## Important Known Limitations

- Audio matching is not designed for substantial remixes, speed/pitch changes,
  or long inserted/removed sections.
- Video containment matching (for example, finding one episode inside a
  multi-episode compilation) is not implemented. Such pairs may still appear
  as name hints and are not treated as content duplicates.
- Image matching handles 90-degree rotations and mirroring exactly, and
  trims uniform borders so letterboxing and page margins do not matter
  (A-15). It is still not designed for **content** cropping beyond roughly
  10% of a side, arbitrary (non-right-angle) rotation, large
  overlays/watermarks, or major edits.
- Animated GIF and multi-page TIFF matching currently uses the first decoded
  frame/page.
- With overlapping roots, each resolved path is assigned to the first supplied
  root through which it is discovered.
- Name-only matches remain hints and are not deletion evidence.
- Permanent deletion exists only as a post-compression cleanup mode, and only
  behind an explicit selection plus a confirmation. Nothing in duplicate review
  can delete permanently, and a deleted original has no journal restore — the
  journal records the operation and the pre-delete identity as evidence only.
- Unsafe recycle operations depend on operating-system behavior and are not
  automatically restorable. They are blocked by default; use quarantine when rollback matters.
- Restore is available only while the quarantined file still matches its
  journaled identity and the original path remains free. Emptying the
  quarantine ends restorability for everything it deletes.
- Hardware presets require compatible NVIDIA hardware and drivers; capability
  checks report unavailable devices before a queue starts.
- Transcoding currently produces MKV only. Promotion of a non-MKV source, and
  in-place replacement of one, use the same stem with an `.mkv` extension and
  refuse an occupied destination.
- A promoted source remains in quarantine, but journal restore is intentionally
  unavailable while the promoted file occupies its original path.

## Planned Product Work

The original GUI/transcoding plan and its acceptance criteria are complete.
Deferred matching and advanced encoding ideas remain in `docs/ROADMAP.md`.

Ongoing matching work remains evidence-driven:

- **F-30 is closed, and its premise was wrong.** Both of its named misses
  turned out to be alignment failures, not descriptor ceilings: at 1.9.0's
  32-second grid cadence a mere 6-second offset between two releases was
  invisible. At 1.9.1's 2-second cadence the same pairs score `66.30` and
  `75.42` instead of `19.08` and `15.25`, with no movement at all in any
  confirmed false positive (A-13). If new misses appear, re-check alignment
  before assuming the descriptor is at fault;
- all three similarity thresholds are measured rather than carried over
  (A-02 video, A-06 images, A-14 audio), and in two of the three cases the
  measurement changed the formula, not just the number;
- image matching gained rotation/mirror and border robustness in 1.10.0
  (A-15). Content cropping past ~10% of a side is the remaining gap and
  needs a different descriptor — tiles or keypoints — rather than more
  whole-image views, which were measured and rejected;
- audio matching is for finding duplicates among standalone audio files
  (mp3/wav/flac and friends) and deliberately does not work alongside video;
  a video-only library correctly exercises none of it. This is settled
  scope, confirmed with the user — not a gap to close;
- improve alternate-cut hints without weakening content-backed matching;
- keep episode-in-compilation segment matching and crop/rotation-resistant
  image matching as separately scoped future features.

## Working Tree Handoff

Phases 0 through 5 are implemented, and the current package version is `1.22.0`. The scanner CLI
delegates to the reusable service, the optional PySide6 interface consumes the
same scan service, journaled actions, and independent transcode backend. A new
session should begin with:

```powershell
git status --short
git diff --check
python -m unittest discover -s tests -v
```

**State on 2026-12-14.** `master` = `v1.21.0` (tagged, pushed to GitHub and
starbase) plus one WIP commit with the `1.22.0` MMD presets. `1.22.0` is not
tagged or released. The `v1.21.0` release exists on GitHub only: the Forgejo
release on starbase still needs `.\tools\release.ps1 -ForgejoOnly -SkipBuild`
with `FORGEJO_TOKEN` set (see `docs/RELEASING.md`). The script reads the
version from the source, now `1.22.0`, so run it from a `v1.21.0` worktree
with the built `dist\*1.21.0*` files copied into its `dist\`.

**Owner's open task: MMD / 3D anime presets (`1.22.0`).**
Done: four `mmd_*` presets with BT.709 conversion for RGB exports, `mmd`
verdict reference (2.7 Mb/s), GUI group, tests, spec with measurements on one
real YouTube MMD short (`docs/MMD_ENCODING_PRESETS.md`); tests and ruff pass.
Left:
1. Measure the presets on a raw MMD AVI export (UT Video or uncompressed),
   the main target, not yet measured on real footage.
2. Recalibrate the verdict for heavily compressed web sources: the flat
   `LEGACY_CODEC_RATIO` predicted -66% where every preset tripled the file;
   needs 2–3 longer 1080p web MMD samples.
3. Then drop the WIP marker: final `v1.22.0` commit and `tools/release.ps1`.

Check the working tree before continuing and preserve any user changes that are
present. Start deferred features only after the service, GUI/action, and full
FFmpeg/transcode integration suites remain green.

The closed `1.6.6` safety review is recorded in `docs/AUDIT.md`. The `1.7.0`
audit is in `docs/AUDIT-1.7.0.md`, and the `1.8.0` audit — which measured
1.8.0 against the real library — is in `docs/AUDIT-1.8.0.md`. Every finding
in both is closed.

**The current audit is `docs/AUDIT-1.10.1.md`** (A-17 through A-27, plus A-28
and A-35 found afterward). It covers 1.9.0 through 1.10.1 and re-validated the
matcher on a cold-cache scan of the real 276-video library, which reproduced
every number recorded below. Fixed since: A-17 (settings-schema guard), A-20
(uncommitted stage transactions and unrecorded grid failures), A-21 (a config
example that silently set `audio_threshold=88`) in 1.10.2; **A-18 (image
candidate blocking had no selectivity left at the shipped threshold) in
1.14.0**, once the user supplied the large real image library the finding had
been waiting on — see `docs/AUDIT-1.10.1.md`'s "Resolution of A-18" section
for the fix (a tiled numpy comparison replacing Hamming-radius blocking
entirely) and the fingerprint-generation speedup (A-35) found alongside it.
**Two findings remain open:**

- **A-19** — audio's `duration_tolerance` widening (3 s → 120 s, A-14) made
  the bucket sweep quadratic: 800 files score 205 801 pairs where they should
  score 6 372. Needs the sorted forward sweep the video path already uses.
  Still not reachable from the real 276-video library (no standalone audio at
  all) or the image library that closed A-18 (no audio either) — needs a
  standalone-audio-at-scale fixture specifically.
- **A-28** — `close()` does not destroy a Qt window, and **one** extra
  `MainWindow` constructed at one specific point in the GUI test order makes
  the whole suite abort with a native access violation, inside Pillow worker
  threads in an unrelated test file. Renamed to sort last, the same test is
  clean; two plain extra windows appended at the end are clean. So it is
  position in the accumulated Qt object graph, not window count. Forcing the
  collection onto the GUI thread makes it *deterministic*, so the obvious fix
  is not the fix, and four standalone reproductions did not trigger it.
  `tests/test_gui.py` carries a naming workaround meanwhile. Not reachable
  from either real-library fixture, because the shipped GUI keeps one
  `MainWindow` for the life of the process; the exposure to investigate is the
  dialogs and preview panes that are created and dropped while scans run PIL
  worker threads.

Two lessons worth carrying forward. From the 1.8.0 audit: every Critical
finding in it existed because detection changes had been validated on curated
pairs and a fast synthetic suite, never on a full library run. From the
1.10.1 audit, one level further out: a constant that guards an invariant has
to be re-derived whenever the invariant moves, and the cheap countermeasure is
a test that asserts the *relationship* rather than the value.

## Suggested Prompt for a New Chat

```text
Read README.md, docs/USAGE.md, docs/CONFIG.md, docs/STATUS.md,
docs/AUDIT-1.10.1.md, docs/AUDIT-1.8.0.md, docs/ROADMAP.md, and
docs/ANIME_ENCODING_PRESETS.md. Inspect and preserve any existing
working-tree changes. Verify the test suite, then choose one separately
scoped open item — docs/AUDIT-1.10.1.md's A-19 (needs a standalone-audio-at
-scale fixture) or A-28 (a Qt object-lifetime crash reachable only in a
specific accumulated test order), a lower-severity finding from the same
audit, or a deferred feature from docs/ROADMAP.md — while keeping the
existing source-protection rules intact. Any change to detection quality or
matching cost must be validated with a full scan of the real library, not
only with the test suite.
```
