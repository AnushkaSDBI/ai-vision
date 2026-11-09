# Training notebook — run guide

`ai_vision_training.ipynb` is one notebook for **both datasets**. It was written here but **not executed**
(this machine has no GPU). Run it on Colab or the SRH DataLab GPU.

## Run order
1. Open in Colab. **Runtime > Change runtime type > GPU** (T4 is fine).
2. Run cells top to bottom with `DATASET = "pets"` in the config cell.
3. When it finishes, change `DATASET = "aircraft"` and **run all again**. Outputs go to `outputs/<dataset>/`.
4. Download both executed `.ipynb` files (File > Download .ipynb) and the `outputs/` folders, and send them back.
   The report numbers come from `outputs/<dataset>/summary.json`.

## Smoke-test first (5 minutes, do this once)
Before the full run, set `EPOCHS = 2`, `ABLATION_EPOCHS = 2`, `SEEDS = [0]` and run all. This proves the whole
pipeline works — download, splits, training, metrics, plots, ONNX export — without burning hours. Then restore
`EPOCHS = 30`, `ABLATION_EPOCHS = 15`, `SEEDS = [0,1,2]` for the real run.

## Time budget (rough, T4)
Per dataset: 3 baseline + 3 improved runs at 30 epochs, plus 7 ablation runs at 15 epochs.
Expect ~3-5 hours per dataset, so ~6-10 hours total. Colab free disconnects on idle — keep the tab active, or
split the work: run baseline+improved first, ablations in a second session. The DataLab GPU is the safer host
for the long run if Colab keeps dropping.

## What each section produces
1-2 setup, config, data with official splits (validation carved from train only).
3-4 EDA and split/leakage checks. 5-6 model, training loop, baseline + improved (3 seeds).
7 McNemar + bootstrap CI on baseline vs improved. 8 ablation table. 9 error analysis.
10 figures (curves, confusion matrix, comparison bar). 11 `summary.json`. 12 ONNX export for the app.

## Notes / things to watch
- `convnext_small.fb_in22k_ft_in1k` downloads pretrained weights on first use (needs internet). If the DataLab
  node is offline, pre-download the weights or run that part on Colab.
- The ONNX export uses the improved model's input size (256). The app's suggest endpoint currently resizes to 224;
  match them before wiring the model into the app, or I'll adjust the app's resize when we connect it.
- If you hit out-of-memory, lower `BATCH` to 16 and it will still train.
