# AI Vision

![Ledger — a general-purpose, AI-assisted image annotation tool](docs/images/01-landing.png)

Two deliverables for the SRH AI Vision module:

- **Part A — a general-purpose image annotation platform** (`app/`). A Roboflow-inspired tool, built from
  scratch, where computer-vision models propose labels and the annotator reviews and corrects them. Any
  image domain, any user-defined label set; the AI assistance generalises to classes you invent.
- **Part B — a fine-grained classification experiment** (`notebook/`, `report/`). An improved model measured
  against a reproduced baseline under identical settings, with multi-seed results and significance tests.

## Part A — annotation platform

![The annotator: hybrid AI pre-labels a street scene; the annotator reviews and corrects](docs/images/02-editor.png)

### Run

Docker (nothing to install but Docker):

    cd app
    docker compose up --build        # then open http://localhost:8000
    # GPU: docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build

Or directly:

    cd app
    pip install -r requirements.txt
    python -m uvicorn server:app --port 8000      # open http://localhost:8000

One process (FastAPI) serves both the UI and the API. Data and downloaded model weights persist across
restarts (a Docker volume, or `DATA_DIR` when run directly). AI weights download on first use; without them
the app still runs and the AI buttons report "unavailable" rather than faking a result.

### Features

- Draw, move and resize boxes on a canvas; **SAM** click-to-segment for polygons; a left tool rail
  (select · magic · erase · pan) and full keyboard review.
- **Auto-label — hybrid engine.** A trained **COCO detector** for the 80 everyday classes **+
  open-vocabulary YOLO-World** for the rest, merged and de-duplicated, at a confidence you set. Pick the
  engine (hybrid / COCO / YOLO-World / your fine-tuned model) from a dropdown.
- **Open-vocabulary** — YOLO-World takes the project's *own* class names as prompts, so the AI helps on any
  domain and any class you invent. "Also detected" chips one-click add objects it found beyond your list.
- **Label next** — active learning: jump to the image the detector is least sure about.
- **Fine-tune** — train a detector on your corrected boxes; Auto-label then proposes your project's classes.
- **Run check** — in-app precision / recall / F1 of the suggestions against your own boxes (IoU ≥ 0.5),
  the same numbers the report uses.
- "No objects" negative flag, per-image effort logging, class-balance and train/valid/test stats.
- Export to COCO (boxes + polygons), YOLO, YOLO-seg, Pascal VOC, folder-per-class, and an effort CSV.

On a 31-image street set the hybrid detector reaches **precision 0.85 / recall 0.94 / F1 0.89 @ IoU 0.5**
([`docs/images/09-runcheck.png`](docs/images/09-runcheck.png)).

**Sample export.** A dataset labelled with this tool and exported to COCO — 77 images, 206 boxes/polygons,
34 classes, split train/valid/test — is here:
[Google Drive](https://drive.google.com/drive/folders/1yE50UhNvoWroK98IjszgUefD2AGqBiST?usp=sharing)
(`mixed-demo-coco.zip`, images + `_annotations.coco.json` per split).

Stack: FastAPI + SQLite + plain JS/HTML canvas (no build step); Ultralytics YOLO11x / YOLO-World v2 / SAM;
ONNX Runtime for the image-level classifier. More detail in [`app/README.md`](app/README.md).

## Part B — classification experiment

One dataset-agnostic notebook ([`notebook/ai_vision_training.ipynb`](notebook/ai_vision_training.ipynb)) with a
`DATASET` switch for **Oxford-IIIT Pet** (37 breeds) and **FGVC-Aircraft** (100 variants). Both use their
official train/test splits; validation is carved from train only; no tuning on test. Baseline (ResNet-50) vs
improved (ConvNeXt-Small), 3 seeds each, mean ± std, a McNemar test and a paired bootstrap CI, plus a
one-ingredient-at-a-time ablation. Runs on one GPU (Colab or the SRH DataLab).

Oxford-IIIT Pet (executed):

| Model | Test accuracy | 
|---|---|
| Baseline (ResNet-50) | 91.98 ± 0.40 % |
| Improved (ConvNeXt-Small) | 94.03 ± 0.20 % |

Gain +1.66 pts, 95% CI [0.95, 2.40], McNemar p = 1.7×10⁻⁵. FGVC-Aircraft: in progress. The write-up is in
[`report/`](report/); the detector evaluation harness is in [`eval/`](eval/).

> No number in the report comes from anywhere but the executed notebook or a cited source.

## Layout

    app/        annotation platform (FastAPI + static JS, Docker)
    notebook/   the classification experiment, executed with outputs
    report/     the written report (Part A doc + Part B draft)
    eval/       detector precision/recall/F1 + effort speed-up harness
