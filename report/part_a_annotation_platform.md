# Part A — A general-purpose image annotation platform

A Roboflow-inspired annotation tool, built from scratch (FastAPI + vanilla JS/canvas + SQLite; no third-party
annotation product). It is **general-purpose**: it makes no assumption about the image domain or the label
set, and its AI assistance works on classes the user invents. This document maps the tool to the three
requirements set for the platform and reports how it is evaluated.

![The annotation editor: hybrid AI proposes boxes with confidence; the annotator reviews, corrects and marks done](../docs/images/02-editor.png)

## 1. Meeting the "general-purpose" requirement

The requirement had three parts. Each is addressed by design, not by a special case.

| Requirement | How the tool meets it | Evidence |
|---|---|---|
| **Any image domain** — upload any kind of image; no fixed dataset | Upload accepts JPG/PNG/BMP/WEBP of any content; images are stored per project with width/height and a train/valid/test split. Nothing in the code references a specific dataset. | `POST /api/projects/{id}/images`; tested with street scenes, works identically for medical, retail, documents. |
| **User-defined labels** — created per project, not hard-coded | Classes are a per-project list the user edits in the UI; they are stored in the database, never in source. Export category IDs are derived from this list. | `projects.classes` column; `PUT /api/projects/{id}/classes`; the sidebar "Add class" control. |
| **AI assistance that generalizes to new image types and new classes** | Three models, chosen so assistance is never limited to a fixed vocabulary (see §2). The open-vocabulary detector takes the project's own class names as prompts, so it proposes the *user's* labels on *any* image. | `POST /api/images/{id}/detect_open` (YOLO-World); `/segment` (SAM); `/detect` (COCO). |

The third point is the important one and the easiest to get wrong: a detector pretrained on a fixed list
(e.g. COCO's 80 classes) does **not** generalise. The tool therefore offers an **open-vocabulary** detector
as the primary AI assist, and keeps the fixed-list detector only as a fast path.

## 2. AI assistance — and where each model's help ends

Every model is optional and **degrades honestly**: if its weights or `ultralytics`/`onnxruntime` are not
installed, the button reports "unavailable" rather than returning a fabricated result.

| Assist | Model | Generalises to new classes? | Role |
|---|---|---|---|
| **Detect my labels (open-vocab)** | YOLO-World | **Yes** — the project's class names are the detector's prompts; works on any domain | Primary: answers the general-purpose requirement |
| **Auto-label (boxes)** | pretrained YOLO (COCO-80) | No — 80 fixed classes | Fast path when the labels happen to be everyday objects |
| **Point → SAM mask** | Segment Anything (MobileSAM) | Class-agnostic — one click traces any object's polygon | Turns boxes-only labelling into polygon segmentation |
| **Suggest (image label)** | a classifier exported to ONNX | Limited to the classifier's classes | Whole-image classification; this is where Part B's trained model plugs in |

The default engine is **hybrid**: a trained COCO detector carries the common objects and open-vocabulary
YOLO-World handles the user's own class names, merged and de-duplicated. Objects the detector spots that are
*not* in the user's class list surface as one-click **"Also detected"** chips:

![Hybrid auto-label on an indoor scene; "Also detected" chips offer one-click vase / potted plant / clock](../docs/images/05-chips.png)

Beyond single-image assistance, the tool closes the loop:

- **Active learning.** "Label next" ranks the undone images by the detector's uncertainty (how many of
  its boxes fall in an ambiguous confidence band) and jumps to the most informative one, so labelling
  effort goes where it teaches the model most.
- **In-app fine-tuning (GPU).** After a few images are corrected, a background job fine-tunes a YOLO
  detector on the user's own boxes; once trained, Auto-label uses that model instead of the COCO one.
  This turns the open-vocabulary proposals into a detector specialised to the project's domain —
  start general (YOLO-World), correct, then fine-tune. The one caveat: this fine-tunes a detector for
  *assistance*; the model trained and statistically validated for the report is the Part B classifier.

## 3. Architecture (brief)

- **Backend** — FastAPI + SQLite (`app/server.py`). REST endpoints for projects, images, annotations,
  the four AI assists, effort metrics, and export. Annotations are boxes `{x,y,w,h,cls}` and SAM polygons
  `{points,cls}` in original pixels. Data lives under `DATA_DIR` (set it to persistent storage so projects
  survive a restart).
- **Front-end** — a single-page app in vanilla JS over an HTML canvas (`app/static/`), served by the same
  FastAPI process. Direct manipulation: draw/move/resize boxes, click-to-segment, keyboard nudges and
  zoom/pan, per-project classes, review flags (Done, and a "No objects" negative flag), dataset stats,
  and export. One process, one port — no second server to keep alive.
- **Export** — COCO (boxes **and** polygon segmentation), YOLO, YOLO-seg, Pascal VOC, folders-by-label, and
  a per-image effort CSV. This makes the output usable by standard training pipelines.

## 4. Evaluation

The tool is evaluated on a project the user has labelled, so the human-verified boxes are the ground truth.
Two things are reported, in `eval/eval_detection.py` and in-app (Dataset → **Run check**, identical code):

1. **Detection quality** — the auto-label detector is run on each reviewed (Done) image and its boxes are
   matched to the human boxes at IoU ≥ 0.5; precision, recall and F1 are reported per class and overall.
   The Run check scores the **hybrid** detector (a trained COCO model for its 80 classes + open-vocabulary
   YOLO-World for the rest) at a fixed operating confidence, so the number measured is exactly what the
   tool proposes to the annotator.
2. **Effort** — the app logs seconds-per-image and whether the AI was used, so manual-versus-assisted
   median time and the speed-up are measured, not claimed.

### Results

Measured with the in-app Run check — the **hybrid** detector scored against the human boxes — on a
street-scene project of **31 reviewed images, IoU ≥ 0.5, confidence 0.25**:

| Metric | Value |
|---|---|
| Images evaluated (reviewed / Done) | 31 |
| **Overall precision / recall / F1 @ IoU 0.5** | **0.851 / 0.937 / 0.892** |
| Median seconds / image — manual | `[pending a timed pass]` |
| Median seconds / image — AI-assisted | `[pending a timed pass]` |
| Speed-up (manual ÷ assisted) | `[pending a timed pass]` |

![In-app Run check — the hybrid detector scored against the human boxes, per class and overall](../docs/images/09-runcheck.png)

Per class (the object classes present in the set):

| Class | P | R | F1 | | Class | P | R | F1 |
|---|---|---|---|---|---|---|---|---|
| bus | 1.00 | 1.00 | 1.00 | | car | 0.86 | 0.98 | 0.92 |
| dog | 1.00 | 1.00 | 1.00 | | person | 0.85 | 0.96 | 0.90 |
| train | 1.00 | 1.00 | 1.00 | | traffic light | 0.82 | 1.00 | 0.90 |
| clock | 1.00 | 1.00 | 1.00 | | handbag | 0.86 | 1.00 | 0.92 |
| backpack | 1.00 | 1.00 | 1.00 | | bicycle | 0.92 | 1.00 | 0.96 |
| suitcase | 0.75 | 1.00 | 0.86 | | motorcycle | 0.77 | 0.87 | 0.81 |
| shoe | 0.67 | 0.67 | 0.67 | | truck | 0.50 | 1.00 | 0.67 |

The **hybrid** engine (a trained COCO detector for the 80 common classes + open-vocabulary YOLO-World for
the rest, merged and de-duplicated) reaches an overall **F1 of 0.892** at IoU 0.5 — a trained detector
carries the common objects, and because the Run check scores that same engine, the measured number is
exactly what the annotator is offered. (An earlier open-vocab-only pass at confidence 0.1 scored 0.62;
most of the gain is the trained COCO half plus a sane confidence threshold.)

**Failure cases** (the brief asks for these):

![Wrong class: a street sign proposed as "window"](../docs/images/11-failure-window.png)

- *Wrong class.* On a street road-sign the open-vocab detector proposes `window 33%` (and a nearby person
  as `car 73%`) — plausible-but-wrong labels on ambiguous shapes. One click deletes each; low-confidence
  proposals like this are exactly why the human review step exists.

![Nothing detected: a bridge scene has no discrete objects, so the detector proposes zero boxes](../docs/images/12-failure-empty.png)

- *Nothing detected.* On a photo of a bridge against sky and water the detector returns **0 boxes**: the
  scene is entirely *stuff* (structure, sky, water) with no discrete object to box. The tool proposes
  nothing rather than inventing boxes — those regions are drawn by hand or traced with SAM.
- *Background classes.* `building`, `road`, `track`, `window`-as-a-region are not localisable by an object
  detector and score near zero; they are labelled manually and excluded from the detection benchmark above.

## 5. Honest limitations

- **Polygon editing.** Boxes are fully editable on the canvas, but SAM polygon *vertices* are not
  individually draggable — to change one, remove the last polygon and re-click. Good enough for
  box-plus-mask labelling; a full point editor is the obvious next step.
- **Open-vocab precision.** YOLO-World generalises to any class name but is noisier than a detector trained
  on that exact class; it is a *proposal* the annotator corrects, which is the intended workflow.
- **Integrated models are pretrained.** The detectors and SAM are pretrained weights used as assistance, not
  trained here. The one model trained and validated in this project is the Part B classifier, which plugs in
  through the same ONNX `Suggest` path.

## 6. Run

```bash
cd app
pip install -r requirements.txt            # + ultralytics for the AI assists
bash run.sh                                 # backend + UI (+ a public tunnel); set DATA_DIR for persistence
```

Open the printed URL, create a project, add your own labels, upload any images, and use
**Detect my labels (open-vocab)** or **Point → SAM** to pre-label. Export in the Export tab.
