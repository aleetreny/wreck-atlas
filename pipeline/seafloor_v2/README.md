# Seafloor v2 · Stages C and D

The parent orchestrator manages the Volume, billing and ledger. The training package requires neither network access nor the Modal SDK. Copy only `pipeline/__init__.py` and `pipeline/seafloor_v2/` into the image’s PYTHONPATH. Training requires Python 3.11 or newer, NumPy and a current CUDA build of PyTorch. The reference setup uses one process, one BF16-capable L40S, A100 or H100, two CPUs, 8–16 GiB host memory and files of up to 8,192 crops. Never send the rest of the repository.

## Historical pilots and GPU training

The [budget ledger](../MODAL_BUDGET_LEDGER.md) blocks new GPU launches. These examples document the original run.

```python
from pipeline.seafloor_v2.train import pretrain, finetune

# Two consecutive orchestrator calls using the same Volume
ssl = pretrain(
    root="/work",
    seconds=90,
    seed=2743,
    batch=256,
    steps=20000,
    commit=volume.commit,
    experiment="pilot",
)
fit = finetune(
    root="/work",
    seconds=90,
    seed=2743,
    batch=128,
    steps=1000,
    commit=volume.commit,
    experiment="pilot",
)
```

The production batch omits `experiment` and sets the step target from pilot throughput. These values illustrate the interface. The original budget allowed under USD 0.80 per pilot and USD 5–7 per stage, subject to measured costs and balance. Apply an external timeout that covers startup, I/O and persistence. The internal clock checks only between completed iterations, so leave the caller additional time.

- `seconds` limits an invocation. `steps` is cumulative. A fine-tuning step covers five leave-one-basin-out models and a sixth for external transfer. By default six random-initialisation controls bring the total to twelve updates per step. Set `scratch=False` before starting a series to disable them.
- Automatic resume requires identical data, paths, seed, batch, target and settings. Change only `seconds` and optionally `checkpoint_seconds` (default 120). Allow one writer per path. For a new configuration or corpus choose a separate output such as `experiment="pilot2"`. Fine-tuning first looks for the experiment’s encoder, then the canonical encoder on the same Volume. Wait for the final encoder before final fine-tuning.
- `commit` is an optional zero-argument callback after every complete save. The parent ensures final persistence. Each invocation returns a JSON summary with `step`, `steps_this_call`, `completed`, `samples`, `updates`, `setup_s`, `call_s`, `curve`, `weights_sha256`, `checkpoint_sha256` and settings. `samples` counts exposures in the shared batch. `updates` counts both arms. Use external duration and billing for cost.
- SSL also reports files opened, exact duplicates across files, rows in opened files, completed epochs and a digest of file hashes. Before reading, identity uses names, sizes and modification times. Opening a file checks SHA-256, including reopening after a pause. Keep the corpus immutable. Exposures can exceed unique crops.

| Object | Volume path | Contents |
|---|---|---|
| SSL | `/work/ssl/*.npz` | Only `z` float32 [N,64,64] elevations in metres with NaN gaps and ≥95% measured per crop, `res` float32 [N] in metres per pixel and scalar string `basin`. Use 1,024–8,192 crops per file. |
| Supervised | `/work/supervised.npz` | Copy only `data/restricted/seafloor_v2/supervised.npz`. Shuffled `z`, `res`, `fold` uint8 [N] and `y` int8 [N]. No coordinates, identifiers, predictions, survey names or external transfer regions. |
| Pretraining | `/work/seafloor_v2/` | `ssl_resume.pt`, `encoder.pt`, `ssl.json`. |
| Fine-tuning | `/work/seafloor_v2/` | `fit_resume.pt`, `detectors.pt`, `fit.json`. |
| Isolated experiment | `/work/seafloor_v2/pilot/` | Same filenames for `experiment="pilot"`. |

The parent verifies separation of SSL geography and campaigns from **all** evaluated regions, including Florida. Basin names in NPZ files alone are insufficient evidence. Training inputs remain private after identifiers are removed.

## Local reproduction

Run from the project root with the Mac scientific environment, two threads and the private originals already available.

```sh
bash pipeline/seafloor_v2/run.sh test
bash pipeline/seafloor_v2/run.sh prepare
bash pipeline/seafloor_v2/run.sh prepare --verify
bash pipeline/seafloor_v2/run.sh evaluate --baseline-only --check-grids
# After placing detectors.pt, fit.json and ssl.json in data/interim/seafloor_v2/
bash pipeline/seafloor_v2/run.sh evaluate --batch 96
```

The supervised archive is already prepared. `prepare --verify` regenerates it for a SHA-256 comparison without replacement. `test` uses synthetic examples. CPU training refuses more than five steps or a batch above 16. Evaluation uses CPU only. A 480-row Mac trial measured 281 crops/s across two inference arms. Allow roughly 35–45 minutes for 586,775 proposals depending on machine load.

Only the three listed evaluation files are needed. Retain the final encoder for reuse. Resume states stayed on the training Volume. Outputs under `data/interim/seafloor_v2/` include `supervised.json`, `baseline.json` and, after inference, `metrics.json`. Individual results remain in memory. The temporary Florida grid uses `data/restricted/seafloor_v2/` with 0700 directories and 0600 files. The process checks Git exclusion, 30 GiB free-space reserve and a 5 GiB additional cap. Florida reconstruction peaked around 2.6 GiB including the supervised archive.

## Transfer to the UK, New Zealand, Ireland and Australia

Use independent regions. Freeze survey footprints, masks, grouped references, excluded cells and areas first. Exclude overlaps with SSL and the relevant model’s training data. Label the result exploratory if independence cannot be established. Ireland requires the model trained without Ireland. The UK, New Zealand and Australia use the model trained on all five regions.

```python
from pipeline.seafloor_v2.local import guard
from pipeline.seafloor_v2.evaluate import (
    Scorer,
    load_weights,
    profile_scores,
    score_batches,
    summarize,
)

guard()
held = "external"  # use "ireland" for Ireland
scorer = Scorer(load_weights(), held, batch=96)
scores = score_batches(scorer, batches, len(xy))
scores["profiles"] = profile_scores(X, held)
aggregate = summarize(xy, chart, area_km2, scores)
```

- Build the local 4 m metric grid with NaN gaps. Run `pipeline.refine.profiles.scan` with a 40-pixel margin. Preserve proposal order without prior suppression. `X` contains the 311 descriptors and `xy` the projected centres [N,2]. `batches` yields row indices paired with float32 crops [B,64,64] centred at [32,32]. `local.extract` crops the grid with its margin. For other resolutions first reconstruct the same 4 m metric support.
- `chart` holds independent reference centres [M,2] in the same projection. `area_km2` is the scale-corrected evaluable area, counting each interior pixel once. When pooling independent projections, separate coordinates by rigid translations as in `region`. Thresholds and fusion apply to the entire region. Without references the curve is undefined.
- Only `aggregate` may leave the private environment after a granularity review. Never log or export `xy`, individual predictions, matrices or crops. Galleries are excluded. Reference-centred crops without continuous background cannot support FROC. See the [methods and controls](../../research/audits/SEAFLOOR_V2.md).
