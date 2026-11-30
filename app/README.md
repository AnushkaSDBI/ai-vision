# Ledger — image annotation

Docker (no Python/Node setup needed):

    docker compose up --build                    # then open http://localhost:8000
    # GPU: docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build

Or run it directly:

    pip install -r requirements.txt
    bash run.sh                                  # UI + API on :8000 (+ a public tunnel)
    # or just the server: python -m uvicorn server:app --port 8000   # open http://localhost:8000

Run from inside the `app/` folder so `server.py` and `static/` resolve.

The container runs one process (FastAPI serves UI + API), as a non-root user, with a health check.
Projects, images and downloaded model weights persist in the `annotator-data` volume, so a
restart keeps your data instead of resetting. AI weights download on first use (internet once);
without them the app runs and the AI buttons report "unavailable".

Features: projects, user-defined class list (not hard-coded), image upload of any domain,
bounding boxes (draw / move / resize), SAM click-to-polygon, per-image label, done flag,
"no objects" negative flag, train/valid/test split, class-balance + effort stats,
export to COCO (boxes + polygons), YOLO, YOLO-seg, Pascal VOC and folder-per-class.

Persistence: the db + images live in `./data` by default; set `DATA_DIR` to a persistent path
(DataLab home, a Docker volume) so projects survive a container restart.

Model-assisted labeling — all need `pip install ultralytics` (or `onnxruntime` for Suggest), and each
button reports "unavailable" instead of faking a result when its model/weights are missing:
- **Auto-label (YOLO boxes):** pretrained COCO detector; fast path for the 80 COCO classes
  (set `YOLO_MODEL`, default `yolo11n.pt`). Missing names are added to the project.
- **Detect my labels (open-vocab):** YOLO-World takes the project's OWN class names as text prompts, so
  the AI helps on any domain and any user-defined class — not just COCO (set `WORLD_MODEL`, default
  `yolov8s-world.pt`).
- **Point → SAM mask:** one click traces the object as a polygon (set `SAM_MODEL`, default `mobile_sam.pt`).
- **Suggest (image-level label):** your own classifier exported to ONNX + a `<model>.onnx.classes.json`,
  served with `MODEL_PATH=path/model.onnx`.

Active learning: the "Label next (AI)" button jumps to the undone image the open-vocab detector is
least sure about, so the most informative images get labelled first.

Fine-tuning (GPU): the Dataset tab can fine-tune a YOLO detector on your own corrected boxes
(`POST /api/projects/{id}/finetune`, background job). Once done, Auto-label uses your model instead
of the COCO one — start with open-vocab, correct a few images, then fine-tune on your domain.

Evaluation: `python eval/eval_detection.py --project <name>` scores the detector against your
human-verified boxes (precision / recall / F1 at IoU≥0.5) and reports the manual-vs-AI speed-up.
The same precision/recall/F1 is available in-app under **Dataset → Run check** (identical math).
