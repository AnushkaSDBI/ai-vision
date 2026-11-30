# AI Vision (Ledger)

![Ledger, a general-purpose AI-assisted image annotation tool](docs/images/01-landing.png)

Ledger is a self-hosted image annotation platform. Computer-vision models do the first labelling pass and
the person reviews and corrects. It works on any image domain and any label set, because the main AI
assist is open-vocabulary: your own class names become the detector's vocabulary. It was built from
scratch for the SRH AI Vision module. It is inspired by tools like Roboflow and CVAT but is not a fork of
either.

The repository holds two deliverables:

- Part A, the annotation platform, in [`app/`](app/).
- Part B, a fine-grained classification experiment (an improved model against a reproduced baseline), in
  [`notebook/`](notebook/) and [`report/`](report/).

Links:

- Demo video: submitted on Moodle. It shows the full workflow of upload, auto-label, correction and export.
- Sample exported dataset: [Google Drive](https://drive.google.com/drive/folders/1yE50UhNvoWroK98IjszgUefD2AGqBiST?usp=sharing). The file `mixed-demo-coco.zip` has 77 images, 206 boxes and polygons, 34 classes, split into train, valid and test.
- Report: [`report/100006644_AI_Vision_Report.docx`](report/).

## Quick start

Run with Docker. Nothing to install but Docker.

```bash
cd app
docker compose up --build            # then open http://localhost:8000
```

For a GPU, which makes auto-label much faster:

```bash
cd app
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

Or run directly with Python 3.10 or newer:

```bash
cd app
pip install -r requirements.txt
python -m uvicorn server:app --port 8000      # open http://localhost:8000
```

One FastAPI process serves the UI, the REST API and model inference. There is no separate build step or
frontend server. Projects, uploaded images, annotations and downloaded model weights persist across
restarts, in a Docker volume or the `DATA_DIR` folder when run directly. The AI weights download on first
use and need internet once. Without them the app still runs, and the AI buttons report that they are
unavailable rather than inventing a result.

## The annotation workflow

The tool follows one loop. The model proposes, the person decides.

1. Create a project and define your own classes. Classes are a per-project list you edit in the interface.
   Nothing is hard-coded to a dataset. The AI detects those names, not a fixed list of eighty.
2. Upload any images. Street scenes, indoor photos, food or documents. The tool assumes nothing about the
   domain.
3. Auto-label in one click. A hybrid detector pre-labels the image. Pick the engine (hybrid, COCO,
   open-vocab, or your fine-tuned model) and set the confidence floor.
4. Review and correct. Delete wrong boxes, nudge the rest, or draw by hand. One click on an object turns
   into a polygon with SAM. "Also detected" chips add objects the model found beyond your class list.
5. Let active learning pick the next image. "Label next" jumps to the image the detector is least sure
   about, so your effort goes where it matters.
6. Check quality and effort in the app, then export. "Run check" scores the AI boxes against your reviewed
   boxes. The Dataset tab shows class balance and the manual-versus-assisted effort. Export when done.

![The annotator pre-labels a scene and the person reviews and corrects](docs/images/02-editor.png)

![Engine dropdown and confidence](docs/images/07-engine.png)

![Click-to-segment with SAM](docs/images/06-sam.png)

![Export formats](docs/images/10-export.png)

## Features

- Canvas editing: draw, move and resize boxes, with a left tool rail (select, magic, erase, pan) and full
  keyboard review.
- SAM click-to-mask: one click on an object produces a polygon mask, using MobileSAM.
- Auto-label with a hybrid engine: a trained COCO detector for the eighty everyday classes plus
  open-vocabulary YOLO-World for the rest, merged and de-duplicated, at a confidence you set.
- Open-vocabulary: YOLO-World takes the project's own class names as prompts, so the AI helps on any class
  you invent.
- "Also detected" chips: one click adds objects the model found outside your class list.
- Label next: active learning that jumps to the image the detector is least confident about.
- Fine-tune: train a detector on your corrected boxes, after which Auto-label proposes your project's
  classes.
- Run check: in-app precision, recall and F1 of the suggestions against your boxes at IoU of at least 0.5,
  the same numbers the report uses.
- Effort logging: per-image time, plus the manual-versus-AI median and speed-up.
- Dataset stats: class balance and the train, valid and test split, viewable before training.
- Export: COCO (boxes and polygons), YOLO, YOLO-seg, Pascal VOC, folder-per-class, and an effort CSV.
- Light and dark mode: a single toggle restyles the whole interface.

The screenshots above are the light theme. The same editor in the dark theme looks like this:

![The editor in dark mode](docs/images/14-darkmode.png)

## How the AI is integrated

- Ultralytics YOLO11x is the trained COCO detector for the eighty everyday classes.
- YOLO-World v2 is the open-vocabulary detector. It is prompted with the project's class names, so it
  generalises to new classes.
- MobileSAM turns a click into a segmentation mask.
- An ONNX classifier (ConvNeXt-Small, exported from the Part B notebook) suggests a whole-image label.
- A fine-tuned model, trained in the app on your corrected boxes, can act as a project-specific detector.

The hybrid engine runs the trained COCO detector and open-vocabulary YOLO-World, then merges the two sets
of boxes with a greedy per-class non-maximum suppression. You get precise everyday-class boxes and
coverage of whatever classes you invented. Every AI call is honest about failure. If a model is not
available, the button says so instead of returning an empty or faked result.

## Architecture

The browser runs plain JavaScript and an HTML canvas, with no build step. It talks to a single FastAPI
process over REST and JSON. FastAPI stores projects, images, annotations and effort stats in SQLite, and
runs the models: YOLO11x and YOLO-World v2 for auto-label, MobileSAM for click-to-polygon, and ONNX
Runtime for the image-level classifier.

A few properties worth noting:

- One process serves everything: the UI, the API and inference. No microservices and no message queue.
- It is device-aware. The server picks CPU or CUDA automatically and loads the matching weights.
- It degrades gracefully. Corrupt stats rows and missing weights do not crash the UI, and model weights
  warm in a background thread so a cold load never blocks the page.

There is more detail in [`app/README.md`](app/README.md).

## Evaluation

The tool is evaluated on a project you have labelled, so your reviewed boxes are the ground truth. Two
things are measured, and the same code runs in a script and behind the in-app "Run check" button.

Detection quality. The hybrid detector runs on each reviewed image. Its boxes are matched to your boxes at
IoU of at least 0.5, greedily, highest-confidence first, one match per box. Precision, recall and F1 are
reported per class and overall. On a 31-image street set the detector reaches precision 0.85, recall 0.94
and F1 0.89 at IoU 0.5 ([`docs/images/09-runcheck.png`](docs/images/09-runcheck.png)).

Effort saved. On a controlled set of four images, two labelled by hand and two with Auto-label and
correction, with the model warmed first so the first-call wait is not timed, the median manual time was
87.3 seconds per image and the median assisted time was 13.5 seconds. That is a speed-up of 6.47 times.
The raw per-image log is in [`eval/results/effort_log.csv`](eval/results/effort_log.csv). The sample is
small, so this is a demonstration of direction, not a large study.

## Reproduce the evaluation

For detection precision, recall and F1, start the API with the detector weights, label and mark a few
images "Done" in the app, then run:

```bash
python eval/eval_detection.py --project <project-name>              # open-vocab detector (default)
python eval/eval_detection.py --project <project-name> --detector coco
python eval/eval_detection.py --selftest                           # offline check of the IoU and matching math
```

It prints a Markdown table and writes `eval/results/<project>_detection.json`. See [`eval/README.md`](eval/README.md).

For effort, label two images by hand and two with Auto-label and correction (warm the model first), then
use "Export, metrics" to get `effort_log.csv` and `summary.json`. Keep the manual timer honest. Do not
leave an image open and idle, or the manual time inflates.

## Part B, the classification experiment

One dataset-agnostic notebook, [`notebook/ai_vision_training.ipynb`](notebook/ai_vision_training.ipynb),
has a `DATASET` switch for Oxford-IIIT Pet (37 breeds) and FGVC-Aircraft (100 variants). Both use their
official train and test splits. Validation is carved from train only, and there is no tuning on test. The
baseline is ResNet-50 and the improved model is ConvNeXt-Small, three seeds each, reported as mean and
standard deviation, with a McNemar test and a paired bootstrap confidence interval, plus a
one-ingredient-at-a-time ablation. It runs on one GPU, either Colab or the SRH DataLab.

Oxford-IIIT Pet, executed:

| Model | Test accuracy |
|---|---|
| Baseline (ResNet-50) | 91.98 plus or minus 0.40 % |
| Improved (ConvNeXt-Small) | 94.03 plus or minus 0.20 % |

The gain is 1.66 points, with a 95% confidence interval of [0.95, 2.40] and a McNemar p-value of
0.000017. FGVC-Aircraft is in progress.

![Training curves](docs/images/nb-curves.png)

No number in the report comes from anywhere but the executed notebook or a cited source.

## Repository layout

```
app/        annotation platform (FastAPI and static JS, Docker, tests)
notebook/   the classification experiment, executed with outputs
report/     the written report (Part A doc and Part B draft) plus source markdown
eval/       detector precision, recall and F1 harness, plus saved effort results
docs/       screenshots used by the report and this README
```

## Limitations

- It is object detection, not segmentation of regions. Background classes such as sky, road and building
  are regions, not discrete objects, so an object detector scores near zero on them. You label those by
  hand.
- Open-vocabulary is only as good as the prompt. Unusual or ambiguous class names get weaker proposals.
- The effort number is a small demonstration of four images. It is measured honestly, but it is not a
  large study.
- It is single-machine and single-user. There is no authentication or multi-user concurrency. It is a
  self-hosted tool.

## References and acknowledgements

- FastAPI, SQLite and ONNX Runtime, for the server, storage and classifier inference.
- Ultralytics YOLO11 and YOLO-World (Jocher et al.), for detection and open-vocabulary auto-label.
- MobileSAM (Zhang et al., 2023) and Segment Anything (Kirillov et al., 2023), for click-to-polygon.
- COCO (Lin et al., 2014), the eighty-class vocabulary of the trained detector.
- ConvNeXt (Liu et al., 2022) and Oxford-IIIT Pet (Parkhi et al., 2012), for the Part B classifier.
- Claude (Anthropic), Claude Code, the AI assistant used to help with code, review and drafting, 2026.

Full citations are in the report.

## License

See [`LICENSE`](LICENSE).
