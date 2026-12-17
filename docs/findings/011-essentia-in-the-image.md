# Finding 011 — Essentia with TensorFlow inside the image: cost on the test sample

- **Date:** 2026-12-17
- **Phase:** `ph-sound-analysis` (Phase 16), C10 and C1; criterion 3 in part
- **Question:** George chose Essentia inside the image (option B). Before it is built: what does essentia-tensorflow add to the image, and what do its BPM, key, Discogs-EffNet styles and mood heads cost per track in CPU time and memory? What do the model outputs look like, so thresholds can be chosen later?
- **Follows:** [Finding 010](010-tempo-and-key-tools.md) (16 December 2026), on the same 228 tracks.

## Method and scope

Run on R2D2 (`uname -n` R2D2; i5-11600K, 6 cores and 12 logical CPUs; Linux 7.2.5-1-cachyos) on 17 December 2026, 07:14 to 07:45 UTC, in a virtualenv made with Python 3.14.10. Nothing ran in Docker.

**The tracks:** the same 228 as Finding 010: the first 3 files by path of each of the 76 albums of [Finding 002](002-test-sample.md), byte order; 168 MP3, 42 FLAC, 18 Ogg Vorbis; 20.5 hours. 222 are at 44,100 Hz, 4 at 48,000, 1 at 22,050 and 1 at 16,000. No ground truth: the sample has no BPM, key, style or mood tags.

**Package.** `essentia-tensorflow` **2.1b6.dev1438**, the newest on PyPI, from its only Linux x86-64 wheel for CPython 3.14 (`cp314-cp314-manylinux2014_x86_64`, 291,874,340 bytes, uploaded 19 May 2026). It reports `2.1-beta6-dev`, requires `numpy>=1.25`, `pyyaml` and `six`, and its `License-Expression` is `AGPL-3.0-only`. It bundles TensorFlow's C library, `libtensorflow…so.2.5.0`. PyAV 19.1.0 was installed beside it for Opus (below).

**Models.** Downloaded once on 17 December 2026 from `https://essentia.upf.edu/models/` into `essentia-full/models/`, with their metadata JSON:

| File | Bytes |
|---|---|
| `feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb` | 18,366,619 |
| `classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.pb` | 2,057,977 |
| 9 heads, `classification-heads/<name>/<name>-discogs-effnet-1.pb`: mood_happy, mood_sad, mood_relaxed, mood_aggressive, mood_party, danceability, mood_acoustic, mood_electronic, voice_instrumental | 514,458 each, 4,630,122 in all |
| **The 11 model files** | **25,054,718 (25.1 MB)**; with the 11 JSON files, 25,105,212 |

SHA-256 sums are in `results/models-sha256.txt`. The models folder's `LICENSE`, downloaded the same day, is headed "Creative Commons Attribution-NonCommercial-NoDerivatives 4.0"; the research report found MTG's other pages saying BY-NC-SA. They were used here for a non-commercial measurement only.

**How each model was called.** As the snippets on MTG's models page (`essentia.upf.edu/models.html`, read 17 December 2026) show:
- `TensorflowPredictEffnetDiscogs(graphFilename="discogs-effnet-bs64-1.pb", output="PartitionedCall:1")` on 16 kHz audio gives the embeddings, one 1,280-value row per patch (about one patch a second; the algorithm's docstring: patch hop 62 frames, "a prediction rate of 1.008 Hz").
- `TensorflowPredict2D(graphFilename="genre_discogs400-discogs-effnet-1.pb", input="serving_default_model_Placeholder", output="PartitionedCall:0")` on the embeddings gives the 400 style activations.
- `TensorflowPredict2D(graphFilename="<head>-discogs-effnet-1.pb", output="model/Softmax")` on the embeddings gives each head's two class probabilities. Class order comes from each model's JSON: positive class first for happy, aggressive, danceable, acoustic, electronic and instrumental; second for party, relaxed, sad (`non_…` first) and voice.
- **A track's value is the mean over its patches**, for the styles and for each head. MTG's snippets stop at the per-patch predictions; the mean is this spike's choice.
- EffNet's own `PartitionedCall:0` output gave exactly the same 400 activations as the separate head on 2 tracks (t001, t003: largest difference 0.0). Essentia's algorithm returns one output per call, so the head (0.01 s) is the cheaper way to get both.

**Decoding.**
- **MonoLoader**, Essentia's own loader (FFmpeg built into the wheel), decoded each file once to mono 44,100 Hz (its default resampling quality, 1), for the rhythm and key algorithms, as in Finding 010. Essentia's `Resample` then made 16 kHz at quality 4 for the models.
- For a 44,100 Hz file this is the same audio as MTG's `MonoLoader(sampleRate=16000, resampleQuality=4)`: on t001 and t003 the samples and the embeddings were identical (largest difference 0.0). The 6 tracks at other rates are resampled twice instead of once.
- **Opus crashes Essentia's loader.** On the 30-second Opus file of Finding 010:
  - `AudioLoader` called directly ended the process every time: 5 of 5 runs with essentia-tensorflow (exit status 134, glibc reporting "munmap_chunk(): invalid pointer", "double free or corruption" or "free(): invalid pointer"), 3 of 3 with plain essentia (status 139, segmentation fault);
  - `MonoLoader` raised "AudioLoader: Unsupported codec!" cleanly 3 of 3 times on its own, but ended the worker with status 139 once the models were loaded.
  - So the worker opens files in an Ogg, Opus, WebM or Matroska container with PyAV first, and decodes Opus with PyAV to mono 44,100 Hz. That path ran on the Opus file without trouble; the WMA file went through MonoLoader. The 228 tracks have no Opus, so none of them took it.

**Threads.**
- Essentia's TensorFlow algorithms have no thread setting (their docstrings list none). The bundled `libtensorflow…so.2.5.0` contains the strings `TF_NUM_INTRAOP_THREADS` and `TF_NUM_INTEROP_THREADS`, the environment variables TensorFlow reads for its two thread pools.
- **Main run:** `TF_NUM_INTRAOP_THREADS=1`, `TF_NUM_INTEROP_THREADS=1`, `OMP_NUM_THREADS=1` (and `OPENBLAS_`/`MKL_NUM_THREADS=1`). Two workers ran side by side, one on the odd and one on the even tracks of the list, from 07:18:42 to 07:36:34 UTC. Each stayed at 5 threads and one core: wall time was within 2 % of CPU time on every step but the 9 heads (4.9 %).
- **Default threads:** the same worker with none of those variables, alone, on 20 of the tracks (every 11th from t001: t001, t012, …, t210), 07:36:41 to 07:38:51 UTC. It had 27 threads.

**Measuring.** As in Finding 010: `time.process_time()` (all threads of the process) and `time.perf_counter()` around each step; peak RSS per track by resetting `VmHWM` (`/proc/self/clear_refs` = 5) before each track; models loaded and warmed up on 10 seconds of noise once per worker, outside the per-track figures. Installed size from each package's `RECORD`, with and without `.pyc` files, leaving out packages the curator's runtime already has (numpy 2.5.5 and pyyaml 6.0.5).

## What the run returned

All 228 tracks gave every value; all were decoded by MonoLoader (none is Opus).

### What the package adds to the image

| Package | Version | Installed, without .pyc | With .pyc |
|---|---|---|---|
| **essentia-tensorflow** | 2.1b6.dev1438 | **643.0 MB** | 643.3 MB |
| — of which the `essentia` module | | 42.1 MB (`du`) | |
| — of which `libtensorflow…so.2.5.0` | | 601.1 MB (`du`) | |
| six | 1.17.0 | 0.03 MB | 0.1 MB |
| PyAV, only to decode Opus | 19.1.0 | 111.9 MB | 111.9 MB |
| *numpy, pyyaml* | *2.5.5, 6.0.5* | *already in the curator's runtime* | |

For comparison, plain `essentia` added 41.5 MB (Finding 010). The 11 model files add 25.1 MB more, wherever they are kept.

**essentia-tensorflow contains all of plain essentia.** Its standard mode lists 264 algorithms against plain essentia's 253, and its streaming mode 256 against 245. Every algorithm of plain essentia is in it, and the 11 extra ones are TensorFlow's: PitchCREPE, TempoCNN, TensorflowPredict, TensorflowPredict2D, TensorflowPredictCREPE, TensorflowPredictEffnetDiscogs, TensorflowPredictFSDSINet, TensorflowPredictMAEST, TensorflowPredictMusiCNN, TensorflowPredictTempoCNN and TensorflowPredictVGGish. The Python files of the two `essentia` folders are identical (`diff` of the file lists, compiled files aside). Both install the same `essentia` import package, so only one of the two would ship.

**The same results as plain essentia.** Against Finding 010's plain-essentia run on the same tracks: the `bgate` and `edma` keys were identical on all 228, and BPM on 224. The 4 others differed by 0.01, 0.01, 0.27 and 2.48 BPM. On the last of them (t177), RhythmExtractor2013 gave 148.527 in two runs (plain essentia, and essentia-tensorflow with default threads) and 151.009 in the main run, with the same decoded samples. The cause was not looked into.

### Cost per track, one thread

Each worker ran beside another one (see the default-thread run below for what that cost).

| Step | Mean CPU s | Median | 95th percentile | Largest | CPU s per audio minute | **CPU s per 4-minute track** |
|---|---|---|---|---|---|---|
| Decode (MonoLoader, mono 44,100 Hz) | 0.31 | 0.24 | 0.81 | 2.11 | 0.057 | 0.23 |
| RhythmExtractor2013 | 3.58 | 2.83 | 8.82 | 28.24 | 0.664 | 2.65 |
| KeyExtractor `bgate` | 0.15 | 0.12 | 0.36 | 1.06 | 0.028 | 0.11 |
| KeyExtractor `edma` | 0.15 | 0.12 | 0.36 | 1.11 | 0.028 | 0.11 |
| KeyExtractor `temperley` | 0.15 | 0.12 | 0.36 | 1.12 | 0.028 | 0.11 |
| Resample to 16,000 Hz | 0.04 | 0.03 | 0.09 | 0.28 | 0.007 | 0.03 |
| **Discogs-EffNet embeddings** | 4.69 | 3.90 | 10.85 | 29.74 | 0.870 | **3.48** |
| 400-style head | 0.02 | 0.02 | 0.03 | 0.05 | 0.004 | 0.01 |
| 9 heads together | 0.05 | 0.04 | 0.09 | 0.20 | 0.009 | 0.04 |
| **BPM + key** (decode, rhythm, `bgate`) | 4.04 | 3.29 | 9.76 | 31.41 | 0.749 | **2.99** |
| BPM + all three key profiles | 4.33 | 3.54 | 10.47 | 33.64 | 0.804 | 3.22 |
| **Models** (resample, EffNet, styles, 9 heads) | 4.80 | 3.99 | 11.06 | 30.26 | 0.890 | **3.56** |
| **Everything** (decode, rhythm, 3 keys, models) | 9.13 | 7.63 | 21.30 | 63.90 | 1.694 | **6.78** |

- **Per-worker start-up, once:** import 0.60 CPU s; loading the 11 models 0.19 s; warm-up on 10 seconds of noise 1.48 s.
- **What a worker holds before any track:** 677 MB RSS after the warm-up. Plain essentia's worker held 180 MB (Finding 010).
- **The models' cost is EffNet.** The 400-style head and the 9 heads together took 0.05 of the 3.56 CPU seconds per 4-minute track.
- **Patches:** 73,992 EffNet patches over the 228 tracks.

### Memory

- **Per track,** with the whole process counted: median 1,169 MB, largest 2,358 MB.
- **The three longest tracks:**

| Track | Length | Peak RSS | EffNet CPU s | Patches |
|---|---|---|---|---|
| t115 (FLAC) | 2,399 s (40 min) | **2,358 MB** | 29.7 | 2,417 |
| t071 (Ogg Vorbis) | 1,934 s | 2,113 MB | 24.6 | 1,948 |
| t210 (Ogg Vorbis) | 1,199 s | 1,558 MB | 15.4 | 1,207 |

### Default TensorFlow threads against one thread, same 20 tracks

The 20 tracks hold 6,677 seconds of audio. Totals in seconds; the default-thread run had the machine to itself.

| Step | 1 thread: CPU | 1 thread: wall | Default threads: CPU | Default threads: wall |
|---|---|---|---|---|
| Decode | 6.9 | 7.0 | 6.6 | 6.6 |
| RhythmExtractor2013 | 73.7 | 73.9 | 62.1 | 62.2 |
| KeyExtractor `bgate` | 3.1 | 3.1 | 3.0 | 3.0 |
| **Discogs-EffNet** | **96.4** | **96.7** | **411.7** | **48.8** |
| 400-style head and 9 heads | 1.4 | 1.4 | 1.7 | 1.2 |
| **Everything** | 188.6 | 189.2 | 491.7 | 128.4 |

- **With default threads, EffNet used 4.3 times the CPU time to finish in half the wall time.** Per 4-minute track that is 14.80 CPU seconds and 1.75 seconds of wall time, against 3.47 CPU seconds, and about the same wall time, with one thread.
- **The non-TensorFlow steps stayed single-threaded.** They took 3 to 16 % less CPU time in this run than in the main run: RhythmExtractor2013 62.1 against 73.7 s. That difference is the cost of the main run's two workers side by side (shared cores, cache or turbo clock; not separated). So the main run's per-track figures may be up to about 16 % above those of one worker alone.
- **The outputs did not depend on the thread setting.** Every head probability was identical in both runs (largest difference 0.0), and so were the bgate keys and the top-3 styles of all 20 tracks. The BPM differed on 1 track, t177, as above.
- **Memory:** peak RSS on these 20 tracks was a median 1,155 MB and largest 1,558 MB with one thread; 1,170 and 1,620 MB with default threads.

### 100,000 tracks

Arithmetic from the one-thread rates above. The sample's mean length is 261.0 seconds over its 772 files, so 100,000 tracks are 435,007 minutes of audio.

| Work | CPU hours on R2D2 |
|---|---|
| **BPM + key** (decode, RhythmExtractor2013, KeyExtractor `bgate`) | **90.5** |
| BPM + all three key profiles | 97.1 |
| Models alone (resample, EffNet, styles, 9 heads) | 107.5 |
| **BPM + `bgate` key + models** | **198.0** |
| Everything measured (three key profiles) | 204.7 |

These are CPU hours on one i5-11600K core. Parallel workers, or TensorFlow's own threads, divide the wall time, not the CPU time. EffNet's default threads used 4.3 times the CPU time for a 2-times shorter wall time. A slower NAS CPU would take longer (not measured).

### What the outputs look like

**Ten tracks** (every 23rd: t001, t024, …, t208). The top 3 of the 400 styles, with their mean activation, and each head's probability for the class named:

| Track | Format, length | Top 3 styles | happy | sad | relaxed | aggressive | party | danceable | acoustic | electronic | voice |
|---|---|---|---|---|---|---|---|---|---|---|---|
| t001 | FLAC, 167 s | Electronic---Experimental 0.240; Electronic---Industrial 0.221; Electronic---Ambient 0.185 | 0.06 | 0.24 | 0.73 | 0.36 | 0.12 | 0.75 | 0.11 | 0.88 | 0.14 |
| t024 | MP3, 254 s | Classical---Baroque 0.706; Classical---Classical 0.080; Classical---Contemporary 0.080 | 0.14 | 0.52 | 0.87 | 0.04 | 0.04 | 0.01 | 0.39 | 0.08 | 0.02 |
| t047 | MP3, 466 s | Electronic---Experimental 0.324; Electronic---Ambient 0.212; Electronic---Industrial 0.106 | 0.03 | 0.33 | 0.86 | 0.28 | 0.16 | 0.55 | 0.17 | 0.88 | 0.17 |
| t070 | Ogg Vorbis, 897 s | Electronic---Ambient 0.403; Electronic---Experimental 0.181; Electronic---Drone 0.165 | 0.01 | 0.39 | 0.96 | 0.11 | 0.06 | 0.58 | 0.17 | 0.89 | 0.07 |
| t093 | MP3, 562 s | Electronic---Ambient 0.341; Electronic---Drone 0.260; Electronic---Experimental 0.242 | 0.01 | 0.40 | 0.96 | 0.20 | 0.03 | 0.57 | 0.23 | 0.88 | 0.09 |
| t116 | FLAC, 275 s | Electronic---Experimental 0.146; Folk, World, & Country---Folk 0.115; Electronic---Ambient 0.095 | 0.04 | 0.73 | 0.96 | 0.02 | 0.01 | 0.14 | 0.88 | 0.62 | 0.13 |
| t139 | Ogg Vorbis, 124 s | Electronic---Chiptune 0.384; Electronic---Experimental 0.153; Electronic---Breakcore 0.115 | 0.45 | 0.10 | 0.43 | 0.31 | 0.69 | 0.90 | 0.10 | 0.91 | 0.36 |
| t162 | MP3, 238 s | Electronic---Downtempo 0.237; Electronic---Ambient 0.178; Electronic---Trip Hop 0.149 | 0.09 | 0.45 | 0.79 | 0.04 | 0.18 | 0.77 | 0.15 | 0.86 | 0.64 |
| t185 | FLAC, 1,122 s | Electronic---Noise 0.691; Electronic---Power Electronics 0.473; Electronic---Speedcore 0.172 | 0.01 | 0.04 | 0.36 | 0.97 | 0.05 | 0.99 | 0.00 | 0.86 | 0.16 |
| t208 | Ogg Vorbis, 669 s | Electronic---Berlin-School 0.619; Electronic---Ambient 0.450; Electronic---Experimental 0.098 | 0.03 | 0.09 | 0.91 | 0.05 | 0.63 | 0.94 | 0.02 | 0.99 | 0.03 |

The `voice` column is voice_instrumental's `voice` class; its other class is `instrumental`, and the two add up to 1.

**Each head over all 228 tracks:**

| Head (class) | Lowest | 25th percentile | Median | 75th percentile | Highest | Tracks above 0.5 |
|---|---|---|---|---|---|---|
| mood_happy (happy) | 0.00 | 0.02 | 0.05 | 0.24 | 0.89 | 24 |
| mood_sad (sad) | 0.01 | 0.08 | 0.23 | 0.42 | 0.96 | 40 |
| mood_relaxed (relaxed) | 0.02 | 0.39 | 0.74 | 0.91 | 0.99 | 148 |
| mood_aggressive (aggressive) | 0.00 | 0.06 | 0.20 | 0.45 | 0.99 | 52 |
| mood_party (party) | 0.00 | 0.04 | 0.14 | 0.68 | 0.99 | 70 |
| danceability (danceable) | 0.01 | 0.46 | 0.77 | 0.95 | 1.00 | 167 |
| mood_acoustic (acoustic) | 0.00 | 0.03 | 0.11 | 0.27 | 1.00 | 36 |
| mood_electronic (electronic) | 0.01 | 0.53 | 0.87 | 0.97 | 1.00 | 174 |
| voice_instrumental (voice) | 0.00 | 0.07 | 0.18 | 0.47 | 0.99 | 52 |

**The 400 style activations over all 228 tracks** (each a mean over the track's patches):
- **Each track's highest activation:** lowest 0.059; quartiles 0.213, 0.293 and 0.408; highest 0.851.
- **Second highest:** quartiles 0.134, 0.184 and 0.267.
- **Third highest:** quartiles 0.097, 0.141 and 0.197.
- **Styles above 0.1:** a median of 4 per track and at most 10; 16 tracks have none.
- **Styles above 0.2:** a median of 1 and at most 5; 48 tracks have none.

`results/styles-400.csv` holds all 400 activations per track, and `results/raw-1thread.csv` both classes of every head, for choosing thresholds later.

**Raw results**, kept outside the repository with the run's scripts:

| Files in `results/` | What they hold |
|---|---|
| `raw-1thread.csv` (merged from `-a` and `-b`) | Per track: every value, the CPU and wall time of each step, peak RSS and thread count. The first row holds start-up figures and the thread settings. |
| `raw-default-20.csv` | The same for the default-thread run. |
| `styles-400.csv`, `styles-400-default-20.csv` | All 400 style activations per track. |
| `sizes-packages.csv` | Installed size per package. |
| `algorithms-etf.json`, `algorithms-essentia.json` | The algorithm lists of the two packages. |
| `models-sha256.txt` | The models' checksums. |
| `check-effnet-outputs.txt` | The two equality checks (decode route, and EffNet's own output against the head). |
| `summary.txt` | The tables as printed by `scripts/compare_full.py`. |

The Opus checks are `scripts/opus_check*.py`, the algorithm lists come from `scripts/algos.py`,.

## Not checked

- **Accuracy** of BPM, key, styles or moods: the sample has no annotations. No threshold was chosen.
- **Inside the image:** nothing was built or run in Debian 13. Which CPU instructions the bundled TensorFlow 2.5.0 needs was not checked; on R2D2 its start-up message listed SSE3 to AVX512F and FMA as instructions it uses through oneDNN.
- **Other CPUs.** CPU time on a NAS-class CPU, and on ARM: the wheel list on PyPI has no Linux ARM wheel for 2.1b6.dev1438, only Linux x86-64 and macOS.
- **The `bsdynamic` EffNet or the ONNX files** of the research report's route, and MAEST.
- **Opus** through the PyAV route on real tracks: only the one 30-second file.
- **Why** Essentia's loader crashes on Opus, and why RhythmExtractor2013 gave two values for t177.
- **Running one worker alone** for the whole sample: the main run's two workers side by side cost about 3 to 16 % per step against the lone default-thread run.
- **Batch size:** `batchSize` (default 64) and `lastBatchMode` were left at their defaults.

## Conclusions

- **essentia-tensorflow replaces essentia, not adds to it.** It has every algorithm of plain essentia and the same results: identical keys, and BPM on 224 of 228. But it adds **643 MB** to the image, against 41.5 MB for plain essentia; 601 MB of that is TensorFlow 2.5.0's library. With the models it is about 668 MB, and PyAV for Opus adds 112 MB.
- **BPM and key cost about 3 CPU seconds per 4-minute track, and the models about 3.6 more.** RhythmExtractor2013 (2.65 s) and Discogs-EffNet (3.48 s) are nearly all of it. The key profiles (0.11 s each), the style head (0.01 s) and the 9 heads (0.04 s together) are small.
- **For 100,000 tracks** that is about 90 CPU hours for BPM and key, and about 198 with the models, on R2D2.
- **TensorFlow's threads trade CPU for wall time.** By default, EffNet took 4.3 times the CPU time to finish in half the wall time. A background job that should not crowd a NAS needs `TF_NUM_INTRAOP_THREADS` and `TF_NUM_INTEROP_THREADS` set (1 here). The results did not change with them.
- **Memory:** a worker holds 677 MB before any track (plain essentia 180 MB) and reached 2,358 MB on the 40-minute track (plain essentia 1,563 MB). Long tracks need a cap or chunking, as for the other tools.
- **Opus must not reach Essentia's loader in the curator's own process.** It crashed the process, sometimes after raising an error first. Routing Opus to another decoder, as here, or running Essentia in a worker process that may die, is needed before any user's Opus file is analysed.
- **The outputs are soft.** On this sample, half the tracks' best style scores at or below 0.293, and 48 tracks have no style above 0.2. Most tracks are called relaxed (148 above 0.5), danceable (167) and electronic (174). By these labels the sample is mostly electronic: 9 of the 10 tracks above have an Electronic style first. Thresholds need choosing against a wider sample; the raw values are kept for that.

## Measured afterwards: the image

On 17 December 2026 the curator's image was built on R2D2 (Docker, without BuildKit) with essentia-tensorflow 2.1b6.dev1438 and PyAV 19.1.0 added to its Python packages, and the AcoustID key step left out. `docker images` gave **1.64 GB**, against 797 MB for the images built from `main` that week.

In that image (Debian 13), Essentia with the models read the ten 30-second format files of Finding 010: MP3, FLAC, Ogg Vorbis, AAC, ALAC, AIFF, WAV, WavPack and WMA through its own loader, and Opus through Debian's `opusdec` (opus-tools 0.2-1+b3) at 48,000 Hz, then Essentia's `Resample`. All ten gave 165.8 to 166.1 BPM, B major and the same mood and style values to within 0.03. opus-tools and its libraries take 4.1 MB; PyAV was then left out of the image.

## What the curator takes from it

The cut-offs below are Claude's calls under [0029](../decisions/0029-claude-merges-and-carries-on.md), for George's review ([0047](../decisions/0047-sound-analysis-scheduling-and-cut-offs.md)). The counts are this sample's, with no ground truth behind them:

| Written when the analysis is | Tempo: RhythmExtractor2013's confidence | Key: Essentia's profiles that agree | Mood: the head's probability | Style: the album's mean activation, at most 3 |
|---|---|---|---|---|
| Sure (default) | above 1.5, "good" in its docstring: 85 of 228 tracks | bgate, edma and temperley: 104 | at least 0.8 | at least 0.3: 30 of 76 albums get one or more |
| Fairly sure | at least 1, "low": 113 | bgate and edma: 192 | at least 0.65 | at least 0.2: 50 |
| Every value | any: 228 | bgate alone: 228 | at least 0.5 | at least 0.1: 71 |

The three key profiles' medians of `bgate` strength were 0.84 where all three agreed and 0.79 where they didn't; strength alone separated them too little to use.
