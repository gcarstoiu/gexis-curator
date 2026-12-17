# Finding 010 — Tempo and key from the audio: four tools on the test sample

- **Date:** 2026-12-16
- **Phase:** `ph-sound-analysis` (Phase 16), C10; criterion 3 in part (the measurements checked on the test sample)
- **Question:** for C10, which tool should measure BPM and which the musical key inside the image? How closely does each GPL-compatible candidate agree with Essentia, how much CPU time and memory does it take per track, how much does it add to the image, and which formats does each loader read?

## Method and scope

Run on R2D2 (`uname -n`: `R2D2`; 12 logical CPUs by `nproc`, 6 cores by `/proc/cpuinfo`; `/proc/cpuinfo` model name "11th Gen Intel(R) Core(TM) i5-11600K @ 3.90GHz"; Linux 7.2.5-1-cachyos) on 16 December 2026, 21:31 to 22:08 UTC. Nothing was run in Docker; every tool ran on the host, in its own virtualenv made with Python 3.14.10.

**The tracks.** The freely licensed sample of [Finding 002](002-test-sample.md) (76 albums, 772 files: 569 MP3, 154 FLAC, 49 Ogg Vorbis by ffprobe; no M4A, Opus or other format is in it). The rule: albums in byte order of their folder names, and in each the **first 3 files by path** (byte order): **228 tracks**, 168 MP3, 42 FLAC and 18 Ogg Vorbis, 20.5 hours of audio. Lengths run from 27.1 to 2,398.8 seconds (median 260.2 seconds; one track of 40 minutes and one of 32). The sample has no BPM or key tags of its own (ffprobe found no `BPM`, `TBPM`, `TEMPO`, `INITIALKEY`, `KEY` or `TKEY` tag in any of the 772 files), so there is no ground truth: **every agreement figure below is agreement with Essentia, not accuracy.**

**The tools and versions.**

| Role | Tool | Version | How it got the audio |
|---|---|---|---|
| Reference, BPM | Essentia `RhythmExtractor2013`, `method="multifeature"` (its default) | essentia 2.1b6.dev1438 (cp314 wheel from PyPI; reports `2.1-beta6-dev`) | `MonoLoader`, mono 44,100 Hz, FFmpeg built into the wheel |
| Reference, key | Essentia `KeyExtractor`, profile **`bgate`** (its default); `edma` and `krumhansl` also run, for comparison | same | same |
| BPM | librosa `beat.beat_track(y=..., sr=22050)` with its defaults | librosa 1.1.0, numba 0.68.1, llvmlite 0.50.0, scipy 1.18.1, scikit-learn 1.10.0, numpy 2.5.5 | PyAV 19.1.0 (its wheel bundles FFmpeg 9.1), resampled by FFmpeg to mono float32 at 22,050 Hz |
| BPM | librosa `feature.tempo(y=..., sr=22050)`, defined in `feature/rhythm.py` | same | same audio |
| BPM | aubio `tempo("specdiff", 1024, 512, 44100)`, BPM = median of 60 / beat intervals, as aubio's own `python/demos/demo_bpm_extract.py` does | aubio 0.4.9 (PyPI sdist, built here) | PyAV 19.1.0, mono float32 at 44,100 Hz, fed in 512-sample hops |
| Key | librosa `feature.chroma_cqt` (defaults, 22,050 Hz), averaged over time, then the major or minor key whose rotated Krumhansl-Kessler profile has the highest Pearson correlation (24 candidates; about 20 lines in `run_librosa.py`) | librosa 1.1.0 | same audio as librosa's BPM |
| Key | keyfinder-cli `-n standard` on libKeyFinder | keyfinder-cli v1.2.0 (commit 3546595), libKeyFinder 2.2.8 (commit b33b5a8), both from GitHub | the file itself, decoded by keyfinder-cli with R2D2's FFmpeg n9.0.2 (libavcodec 63) |

**Krumhansl-Kessler profiles.** Major 6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88; minor 6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17 (tonic first). Copied from music21 10.5.2's `music21/analysis/discrete.py` (`KrumhanslSchmuckler.getWeights`; music21 cites https://extras.humdrum.org/man/keycor/ for them), read from its PyPI wheel. The humdrum page and the original 1982 paper were not opened (no web access in this run beyond package downloads).

**Builds.**
- **aubio 0.4.9** (PyPI: one sdist, uploaded 8 February 2019) did not build as published. With GCC 16.2.1 its `python/ext/ufuncs.c` stops on `-Wincompatible-pointer-types`, an error by default in this GCC; with that downgraded to a warning, its FFmpeg reader (`src/io/source_avcodec.c`) fails against FFmpeg 9 (`AVStream` has no member `codec`, `avcodec_decode_audio4` undeclared, and others). It built with `CFLAGS=-Wno-error=incompatible-pointer-types` and pkg-config pointed at an empty folder, so without FFmpeg, libsndfile, libsamplerate or FFTW: it then reads no MP3, FLAC or Ogg file itself, and was given audio decoded by PyAV.
- **libKeyFinder 2.2.8 and keyfinder-cli v1.2.0** built without root in 6 seconds in all (CMake 4.5.1 and Ninja 1.13.2 from PyPI, GCC 16.2.1, the system's FFTW 3.3.11 and FFmpeg headers), with `BUILD_TESTING=OFF`, into the spike folder.

**Measuring.**
- **CPU time** is `time.process_time()` around each step (all threads of the process), and **wall time** `time.perf_counter()`. For keyfinder-cli, one process per track, it is the child's `ru_utime + ru_stime` from `os.wait4`. `OMP_NUM_THREADS`, `NUMBA_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS` were 1; `ps` showed 1 thread in the Essentia worker. The two workers that decode with PyAV had hundreds of threads, growing with each file (see *PyAV leaves threads behind* below); their wall time stayed within 0.5 % of their CPU time, so the work ran on one core.
- **Peak RSS per track:** the worker reset its peak (`/proc/self/clear_refs` = 5) before each track and read `VmHWM` after it, so the figure includes what the process already held (imports, the warmed-up libraries). keyfinder-cli's is the child's `ru_maxrss`.
- **Start-up** (imports, and a warm-up on 10 seconds of noise, where numba compiles librosa's code) was timed once per worker and left out of the per-track figures.
- **Order:** two workers at a time, to keep memory down: Essentia with keyfinder-cli, then librosa with aubio. Each is single-threaded; R2D2 has 6 cores, and its load average was 0.44 just before the run.
- **Installed size:** the files in each package's `RECORD` in the virtualenvs, with and without the `.pyc` files pip compiled (the image installs with `pip --no-compile`). "Added" leaves out the packages the curator's runtime already has: the dependency closure of `aiohttp`, `beets` and `mediafile` in the curator's virtualenv, 20 packages including numpy 2.5.5 (beets 2.15.0 requires `numpy>=2.3.5` on Python 3.13 and later).

**Scoring.**
- **BPM:** a candidate agrees when it is within 4 % of Essentia's BPM; "allowing double/half" also counts 2 × or ½ × Essentia's BPM within 4 % of that value. Thirds were not counted.
- **Key:** exact; a **fifth** (same mode, tonic a perfect fifth above or below); **relative** (C major and A minor); **parallel** (C major and C minor). "Close" is any of the three. A weighted score is given as well: 1 exact, 0.5 fifth, 0.3 relative, 0.2 parallel, 0 otherwise. These are the weights of MIREX's key-detection task as remembered, not checked in this run **[UNVERIFIED]**; the counts beside it don't depend on them. Keys are compared by pitch class, so `C#` and `Db` are the same.
- **Essentia's confidence:** `RhythmExtractor2013` returns one; its docstring in the wheel gives bands "[0, 1) very low", "[1, 1.5] low", "(1.5, 3.5] good, accuracy around 80% in AMLt measure" and "(3.5, 5.32] excellent". Agreement is split by these bands.

The main run took 25 minutes of wall time (pair one 21:31:05 to 21:47:09, pair two to 21:56:09 UTC). The format, thread and precision checks below ran after it.

**Raw results**, kept outside the repository with the run's scripts:
- `results/tracks.tsv`: the 228 tracks; `results/all-tracks-probe.tsv`: ffprobe's codec, rate, channels and length for all 772;
- `results/raw-essentia.csv`, `raw-librosa.csv`, `raw-aubio.csv`, `raw-keyfinder.csv`: per track, every value, CPU and wall time and peak RSS (first row: start-up figures and versions);
- `results/raw-librosa-slope.csv` (228 tracks) and `raw-librosa-precision.csv` (71 tracks): the precision runs;
- `results/per-track.csv`: everything merged, with each comparison's category;
- `results/disagreements-bpm.csv`, `disagreements-key.csv`: every disagreement, sorted by album; `disagreements-by-album.csv`: counts per album;
- `results/sizes-packages.csv`: per package, with and without `.pyc`;
- `results/summary.txt`, `summary-precision-228.txt`, `summary-precision-71.txt`: the tables as printed by `scripts/compare.py` and `scripts/compare_precision.py`;
- `formats/`: the ten 30-second format files.

## What the run returned

Every tool returned a value for all 228 tracks, except librosa's `beat_track` on one MP3 (t164), where it returned 0 BPM and no beats; `feature.tempo` gave 117.5 and Essentia 98.1 (confidence −0.08) for the same audio. In librosa 1.1.0's `beat.py`, 0 BPM comes only from the branch taken when the onset envelope, built with `aggregate=np.median`, is zero throughout.

### BPM: agreement with Essentia

| Candidate | Compared | Within 4 % | Within 4 %, allowing double or half |
|---|---|---|---|
| librosa `beat_track` | 227 | 144 (63.4 %) | 160 (70.5 %) |
| librosa `feature.tempo` | 228 | 143 (62.7 %) | 147 (64.5 %) |
| aubio (specdiff, median interval) | 228 | 125 (54.8 %) | 127 (55.7 %) |

**`beat_track` and `feature.tempo` are not the same estimate.** They gave the same value on 149 of 228 tracks. librosa 1.1.0's `beat_track` builds its onset envelope with `aggregate=np.median` (`beat.py`), while `feature.tempo(y=...)` uses `onset_strength`'s default, the mean (`feature/rhythm.py`, line 210). Both then take the tempo from the same autocorrelation code.

**By Essentia's own confidence** (bands from the docstring; 57 tracks had a confidence below 0, lowest −0.229, although the docstring gives the range as [0, 5.32]):

| Essentia confidence | Tracks | `beat_track` within 4 % | `beat_track` incl. double/half | aubio within 4 % | aubio incl. double/half |
|---|---|---|---|---|---|
| below 1, "very low" (incl. the 57 negative) | 115 | 50 (43.5 %) | 56 (48.7 %) | 31 (27.0 %) | 31 (27.0 %) |
| 1 to 1.5, "low" | 28 | 19 (67.9 %) | 24 (85.7 %) | 22 (78.6 %) | 23 (82.1 %) |
| above 1.5 to 3.5, "good" | 83 | 73 (88.0 %) | 78 (94.0 %) | 70 (84.3 %) | 71 (85.5 %) |
| above 3.5, "excellent" | 2 | 2 | 2 | 2 | 2 |

Half the tracks (115) are ones Essentia's docstring calls "hard for the employed candidate beat trackers". Where Essentia is confident (85 tracks above 1.5), `beat_track` is within 4 % of it on 75 and within 4 % allowing double or half on 80.

**The other disagreements.** Of `beat_track`'s 67 results that are neither within 4 % nor double or half, 13 are within 4 % of 2/3 or 3/2 of Essentia's value; for `feature.tempo` 10 of 81, for aubio 6 of 101.

**Precision, which matters because the tag holds an integer.**

| Candidate | Median difference from Essentia, tracks within 4 % | Largest | Same integer as Essentia's, rounded |
|---|---|---|---|
| librosa `beat_track` | 0.93 BPM | 6.36 | 29 of 227 (12.8 %) |
| librosa `feature.tempo` | 1.11 BPM | 5.89 | 27 of 228 (11.8 %) |
| aubio | 2.23 BPM | 6.37 | 1 of 228 (0.4 %) |

librosa's tempo is the best of a set of whole autocorrelation lags (`best_period = np.argmax(...)` in `feature/rhythm.py`), at 512 samples a frame at 22,050 Hz: `beat_track` gave only 28 distinct values over 227 tracks, e.g. 103.36, 107.67, 112.35, 117.45, 123.05, 129.20, 136.00. Around 120 BPM, neighbouring values are 5 to 6 BPM apart (60 × 22,050 / (512 × lag): 117.45 at lag 22, 123.05 at lag 21).

**Finer BPM, tried after the main run** (`run_librosa_precision.py`, same PyAV decode, single thread). Two ways to get between librosa's grid values:
- the **slope** of a least-squares line through `beat_track`'s beat times (BPM = 60 / seconds per beat), which costs no further analysis;
- `beat_track` with `hop_length` 256 or 128, a finer grid.

On all 228 tracks, the default `beat_track` gave the same values as in the main run (228 of 228), and:

| BPM from | Within 4 % | Incl. double/half | Median difference, within 4 % | Same integer as Essentia | Within 1 BPM | Same integer, Essentia confidence above 1.5 | Within 1 BPM, confidence above 1.5 |
|---|---|---|---|---|---|---|---|
| `beat_track`'s tempo (default) | 144 / 227 | 160 | 0.93 | 29 (12.8 %) | 75 | 13 / 85 | 40 / 85 |
| **slope of the same beats** | 144 / 227 | 160 | **0.31** | **89 (39.2 %)** | **108** | **57 / 85** | **64 / 85** |

The finer hops ran only on the first 71 tracks. That run was stopped there: after t071 (32 minutes), `ps` showed it holding 12.6 GB while it worked on t072 (13.5 minutes). On those 71 tracks (24 with confidence above 1.5):

| BPM from | Within 4 % | Same integer | Within 1 BPM | Same integer, confidence above 1.5 | `beat_track` CPU s per 4-minute track |
|---|---|---|---|---|---|
| hop 512 (default), tempo | 45 | 12 | 26 | 6 | 0.19 |
| hop 512, slope | 46 | 30 | 33 | 17 | 0.19 |
| hop 256, tempo | 46 | 19 | 30 | 8 | 0.50 |
| hop 256, slope | 47 | 24 | 34 | 14 | 0.50 |
| hop 128, tempo | 48 | 28 | 38 | 13 | 2.31 |
| hop 128, slope | 47 | 22 | 26 | 13 | 2.31 |

### Key: agreement with Essentia `bgate`

| Candidate | Exact | Fifth | Relative | Parallel | Close (any of the three) | Exact or close | Neither | Weighted score |
|---|---|---|---|---|---|---|---|---|
| keyfinder-cli / libKeyFinder | 112 (49.1 %) | 26 | 15 | 24 | 65 (28.5 %) | 177 (77.6 %) | 51 | 0.589 |
| librosa chroma + Krumhansl-Kessler | 108 (47.4 %) | 16 | 12 | 32 | 60 (26.3 %) | 168 (73.7 %) | 60 | 0.553 |
| *Essentia, profile `edma`* | *192 (84.2 %)* | *12* | *7* | *13* | *32 (14.0 %)* | *224 (98.2 %)* | *4* | *0.889* |
| *Essentia, profile `krumhansl`* | *160 (70.2 %)* | *19* | *6* | *29* | *54 (23.7 %)* | *214 (93.9 %)* | *14* | *0.777* |

All rows are out of 228. The two Essentia rows share `bgate`'s front end and differ only in the profile; they show how much the reference moves with its own settings.

**Between the two candidates, without Essentia:** keyfinder-cli and librosa KS gave the same key on 108 of 228 (47.4 %), and the same or a close key on 167 (73.2 %). Against Essentia, 39 tracks were exact for keyfinder-cli only and 35 for librosa KS only; 73 (32.0 %) were exact for all three.

**Same profile, different front end:** librosa KS and Essentia's `krumhansl` profile use the same Krumhansl-Kessler weights. They agreed exactly on 117 of 228 (51.3 %); 24 more were parallel, 16 a fifth, 8 relative, 63 neither.

**By Essentia's key strength** (`bgate`'s third output; tracks split into thirds):

| `bgate` strength | Tracks | keyfinder-cli exact | keyfinder-cli exact or close | librosa KS exact | librosa KS exact or close |
|---|---|---|---|---|---|
| 0.342 to 0.739 | 76 | 20 (26.3 %) | 38 (50.0 %) | 25 (32.9 %) | 37 (48.7 %) |
| 0.744 to 0.861 | 76 | 35 (46.1 %) | 67 (88.2 %) | 29 (38.2 %) | 59 (77.6 %) |
| 0.861 to 0.964 | 76 | 57 (75.0 %) | 72 (94.7 %) | 54 (71.1 %) | 72 (94.7 %) |

**By librosa KS's own correlation r** (the winning profile's Pearson r; thirds). keyfinder-cli prints only the key name (`keyfinder_cli.cpp`, line 325), with no strength.

| librosa KS r | Tracks | KS exact | KS exact or close | keyfinder-cli same key as KS |
|---|---|---|---|---|
| 0.230 to 0.532 | 76 | 22 (28.9 %) | 33 (43.4 %) | 19 (25.0 %) |
| 0.535 to 0.746 | 76 | 29 (38.2 %) | 62 (81.6 %) | 34 (44.7 %) |
| 0.747 to 0.975 | 76 | 57 (75.0 %) | 73 (96.1 %) | 55 (72.4 %) |

**Major and minor:** keyfinder-cli said minor on 165 of 228 tracks (72.4 %), Essentia `bgate` on 135 (59.2 %), librosa KS on 125 (54.8 %).

### By format

| Format | Tracks | `beat_track` within 4 % (incl. double/half) | keyfinder-cli exact (exact or close) | librosa KS exact (exact or close) |
|---|---|---|---|---|
| FLAC | 42 | 32 (34) | 23 (30) | 20 (30) |
| MP3 | 168 | 99 (112) | 77 (130) | 81 (125) |
| Ogg Vorbis | 18 | 13 (14) | 12 (17) | 7 (13) |

### Formats each loader read

On the 228 tracks, every loader read all 42 FLAC, 168 MP3 and 18 Ogg Vorbis files without an error: PyAV (both runs), `librosa.load` (soundfile), Essentia's `MonoLoader` and keyfinder-cli.

Because the sample has no other format, the first 30 seconds of one FLAC track (t001) were encoded with R2D2's FFmpeg n9.0.2 into ten files, one per format (files in `formats/`; the FLAC re-encoded too), and each loader was tried on each:

| Loader | AAC (.m4a) | ALAC (.m4a) | Opus | WavPack | WMA | AIFF | WAV | MP3 | Ogg Vorbis | FLAC |
|---|---|---|---|---|---|---|---|---|---|---|
| PyAV 19.1.0 (FFmpeg 9.1 in the wheel) | read | read | read | read | read | read | read | read | read | read |
| `librosa.load`, soundfile 0.14.0 / libsndfile 1.2.2 | **fails**¹ | **fails**¹ | read | **fails**¹ | **fails**¹ | read | read | read | read | read |
| Essentia `MonoLoader` | read | read | **fails**² | read | read | read | read | read | read | read |
| keyfinder-cli (R2D2's FFmpeg n9.0.2) | read | read | read | read | **fails**³ | read | read | read | read | read |
| aubio 0.4.9 as built here (no FFmpeg) | fails | fails | fails | fails | fails | **fails** | read | fails | fails | fails |

¹ `LibsndfileError: … Format not recognised`. ² "AudioLoader: Unsupported codec!". ³ exit status 1, "Unable to resample audio into 16bit PCM data". Monkey's Audio, Musepack and DSF were not tried: R2D2's FFmpeg has no encoder for them.

### Cost

Per track, single thread, on R2D2. "Per 4-minute track" is the total CPU time over the total audio length, times 4 minutes.

| Step | Mean CPU s | Median | 95th percentile | Largest | CPU s per audio minute | **CPU s per 4-minute track** | Peak RSS, median / largest (MB) |
|---|---|---|---|---|---|---|---|
| Decode with PyAV, mono 22,050 Hz | 0.47 | 0.38 | 1.11 | 2.73 | 0.087 | 0.35 | |
| Decode with `librosa.load` (soundfile + soxr), same | 0.49 | 0.38 | 1.21 | 4.19 | 0.090 | 0.36 | |
| librosa `beat_track` | 0.25 | 0.20 | 0.63 | 1.91 | 0.047 | 0.19 | |
| librosa `feature.tempo` | 0.24 | 0.19 | 0.58 | 1.80 | 0.044 | 0.18 | |
| librosa `chroma_cqt` + KS | 0.90 | 0.72 | 2.14 | 7.87 | 0.166 | 0.67 | |
| **librosa BPM: PyAV decode + `beat_track`** | 0.72 | 0.59 | 1.73 | 4.54 | 0.134 | **0.54** | 642 / 2,374 |
| **librosa BPM and KS key, one decode** | 1.62 | 1.32 | 3.92 | 12.13 | 0.301 | **1.20** | 642 / 2,374 |
| **keyfinder-cli, whole process with its decode** | 0.86 | 0.71 | 2.04 | 6.18 | 0.160 | **0.64** | 494 / 3,463 |
| **aubio BPM: PyAV decode (44,100 Hz) + tempo** | 1.37 | 1.11 | 3.28 | 9.51 | 0.253 | **1.01** | 485 / 1,299 |
| Essentia `MonoLoader` | 0.29 | 0.22 | 0.74 | 1.99 | 0.054 | 0.22 | |
| Essentia `RhythmExtractor2013` | 3.49 | 2.81 | 8.81 | 26.72 | 0.648 | 2.59 | |
| Essentia `KeyExtractor` `bgate` | 0.14 | 0.12 | 0.34 | 1.03 | 0.026 | 0.11 | |
| *Essentia, all three (the reference)* | 3.93 | 3.18 | 9.72 | 29.75 | 0.729 | *2.91* | 446 / 1,564 |

Wall time was within 1.1 % of CPU time on every row.

**Memory grows with the track's length.** The largest figures are on the two longest tracks (32 and 40 minutes): keyfinder-cli 3,462 and 3,419 MB, librosa 1,963 and 2,374 MB, Essentia 1,366 and 1,563 MB, aubio 1,074 and 1,298 MB. keyfinder-cli reads every sample of the file into libKeyFinder's `AudioData` before analysing it (`keyfinder_cli.cpp`: "Read all stream samples into the AudioData container"). The librosa and aubio workers decode the whole track into one array, as written for this spike.

**Start-up, once per worker process:**

| Worker | Import, CPU s | Warm-up, CPU s | RSS after warm-up |
|---|---|---|---|
| librosa | 0.08 | 3.68 (6.25 on the very first start, in the pilot) | 296 MB |
| Essentia | 0.50 | 0.19 | 180 MB |
| aubio | 0.07 | 0.05 | 60 MB |

librosa's warm-up is numba compiling. The first start wrote numba's cache files (`*.nbi`, `*.nbc`) into `site-packages/librosa/__pycache__` (11 `.nbi` files, dated by the pilot). Later starts took 3.68 CPU seconds, which fits their reusing that cache; it was not checked further.

**PyAV leaves threads behind.** Decoding one 30-second file 10 times with PyAV 19.1.0 (on this 12-CPU machine) added 120 threads (12 per decode), for MP3, FLAC, Ogg Vorbis and AAC alike. `gc.collect()` after each decode brought the count back to 24; setting `codec_context.thread_count = 1` did not change it. In the main run the threads were idle (CPU stayed at one core); the librosa and aubio workers had 337 and 397 threads after about 28 and 51 tracks.

### Installed size

From each package's `RECORD`; MB = 10⁶ bytes. "Without .pyc" is what `pip install --no-compile` leaves, as the image installs.

| Tool | What it adds to the curator's runtime | Added, without .pyc | With .pyc |
|---|---|---|---|
| librosa 1.1.0, without a decoder | 17 packages: llvmlite 179.3, scipy 111.9, scikit-learn 34.5, numba 15.7, soundfile 3.8, narwhals 2.2, librosa 1.6, and joblib, msgpack, cffi, soxr, pooch, pycparser, threadpoolctl, cloudpickle, decorator, lazy-loader | **353.6 MB** | 421.2 MB |
| PyAV 19.1.0 (FFmpeg 9.1 bundled), if it is the decoder | 1 package | 111.9 MB | 111.9 MB |
| aubio 0.4.9 (built here) | 1 package | 0.5 MB | 0.5 MB |
| keyfinder-cli + libKeyFinder 2.2.8 | 2 files, not Python: 48,016 + 105,616 bytes stripped (62,960 + 126,920 as built) | **0.15 MB** | |
| *Essentia 2.1b6.dev1438 (reference, not for the image)* | *essentia, six* | *41.5 MB* | *41.8 MB* |

numpy 2.5.5 (65.1 MB), packaging, platformdirs, requests and its dependencies, pyyaml and typing-extensions are already in the curator's runtime and are not counted. keyfinder-cli also needs FFTW 3 at run time (Debian's `libfftw3-double3`, not measured here) and FFmpeg's libavformat, libavcodec, libswresample and libavutil, which the image already has (THIRD-PARTY.md lists Debian's FFmpeg 7.1.6 libraries).

## Not checked

- **Accuracy.** The sample has no BPM or key annotations, and no freely licensed set with them was used. Every figure above is agreement with Essentia, whose `RhythmExtractor2013` confidence was "very low" on half the tracks, and whose key changed on 36 of 228 tracks between two of its own profiles.
- **Debian 13.** Nothing was built or run in the image. keyfinder-cli was built against FFmpeg 9.0 here; whether it compiles against Debian 13's FFmpeg 7.1.6 was not tried, nor were CPU and memory inside the image.
- **Other decoders.** PyAV built from source against Debian's FFmpeg (no bundled copy), or piping PCM from an `ffmpeg` command (THIRD-PARTY.md lists only FFmpeg's libraries in the image), would avoid PyAV's 111.9 MB; neither was measured.
- **Other machines.** CPU time on a NAS-class CPU, and under contention with other work. R2D2's i5-11600K is one machine.
- **librosa's other parameters:** `start_bpm`, `tightness`, a different `prior`.
- **The slope on tracks whose tempo changes:** a straight line through the beats gives their average tempo; no track was checked by ear.
- **beat_this** (MIT, with torch), the alternative the research report names if librosa disappointed: not installed.
- **Key profiles other than Krumhansl-Kessler** in the librosa code (Temperley, Shaath's, Essentia's `edma`), and other chroma front ends (`chroma_cens`, harmonic separation first).
- **Monkey's Audio, Musepack, DSF:** no test files.
- **Why** keyfinder-cli fails on WMA, and why PyAV's threads outlive a closed container.
- **Statistical spread.** No confidence intervals were computed; 228 tracks from 76 albums, with up to 3 tracks from the same album, are not independent draws.

## Conclusions

**BPM**
- **librosa's `beat_track` is the closest GPL-compatible candidate to Essentia and the cheapest to run.** It agreed within 4 % on 63.4 % of tracks (70.5 % allowing double or half), and on 88.0 % (94.0 %) where Essentia rates its own result "good". aubio agreed less (54.8 %, 55.7 %), was less precise (median 2.23 BPM off), and needs a build with its FFmpeg reader removed. librosa's `feature.tempo` is a different estimate, and agreed less once double and half are allowed (64.5 %).
- **Its cost is size, not time.** 0.54 CPU seconds per 4-minute track including the decode, against Essentia's 2.91. But it adds 353.6 MB of packages without a decoder (llvmlite alone 179.3 MB), and 111.9 MB more if PyAV is the decoder.
- **Its raw tempo is too coarse for an integer tag, and the fix is free.** librosa's tempo comes from a grid 5 to 6 BPM wide around 120, and matched Essentia's integer on 12.8 % of tracks. The slope of the same beats matched on 39.2 %, and on 57 of the 85 tracks where Essentia is confident (13 before), at no extra CPU time. Finer hops cost 2.6 to 12 times the CPU time of `beat_track` (and, at hop 128, 12.6 GB on long tracks) for no better match than the slope.
- **Octave and metre errors remain:** 16 tracks at double or half, and 13 at 2/3 or 3/2. That supports decision 0042's editable value and the preview before writing.

**Key**
- **keyfinder-cli and the librosa Krumhansl-Kessler code agree with Essentia about equally.** 49.1 % against 47.4 % exact, 77.6 % against 73.7 % exact or close. The gap is 4 tracks of 228: 39 exact for keyfinder-cli alone, 35 for librosa alone. Essentia's own answer changes with its profile (`edma` against `bgate`: 84.2 % exact; `krumhansl` 70.2 %), so a gap of 4 tracks against it cannot rank the two on accuracy.
- **Both look right where the key is clear and are doubtful where it is not.** On the third of tracks where Essentia's key is strongest, both are exact or close on 72 of 76. On the weakest third, about half are. librosa's correlation r sorts the tracks the same way (96.1 % exact or close in its top third, 43.4 % in its bottom third). So the curator could mark a key as uncertain from r; keyfinder-cli gives no such score.
- **On cost and robustness, librosa is simpler once it is in the image for BPM.** It adds 0.67 CPU seconds per 4-minute track on the decode BPM already does, and no install size. keyfinder-cli adds 0.64 seconds with its own second decode, 0.15 MB, FFTW and a build stage. It also failed on WMA here, and used 3.4 GB on the 32- and 40-minute tracks; the curator can't limit that short of changing keyfinder-cli or handing it a shortened copy of the file.

**For the whole library** (arithmetic from the rates above and the sample's mean length of 261.0 seconds over its 772 files): 100,000 tracks are 435,000 minutes of audio. That is about 16.2 CPU hours on R2D2 for librosa's BPM alone, 36.4 for librosa's BPM and key, and 35.5 for librosa's BPM plus keyfinder-cli's key. Essentia would take 88.1 hours. Parallel workers divide these; a slower NAS CPU multiplies them (not measured).

**Recommendation for the image (Claude's technical call, for review)**
- **BPM:** librosa 1.1.0 `beat.beat_track`, on audio decoded by FFmpeg, with the BPM taken from the slope of its beat times and written as an integer. PyAV is the decoder that read all ten formats here. Whether a PyAV built against Debian's FFmpeg can replace the 111.9 MB wheel is the next thing to measure.
- **Key:** librosa `chroma_cqt` with the Krumhansl-Kessler profiles, in the same pass, with r kept so low-confidence keys can be shown as uncertain. This **departs from the research report's recommendation** (keyfinder-cli; `c1-c10-sound-analysis.md` §5.1). That was a recommendation, not a decision of George's: no decision names either tool. keyfinder-cli remains the fallback, should a check against annotated audio show librosa's key clearly worse.
- **What the implementation needs** (from the findings above):
  - call `gc.collect()` after each PyAV decode, or the decoder threads pile up;
  - give numba a writable cache folder (`NUMBA_CACHE_DIR`, read in numba 0.68.1's `numba/core/config.py`): the first start here took 6.25 CPU seconds to warm up, later ones with the cache 3.68;
  - cap or stream the analysed audio for long tracks: memory grew to 2.4 GB at 40 minutes in this spike's whole-track decode.
- **Not for the image:** aubio (lower agreement and precision; its only PyPI release of 0.4.9 dates from 2019 and needed two workarounds to build), Essentia (AGPL; the reference only).
