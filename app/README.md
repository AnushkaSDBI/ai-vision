# Ledger — image annotation

    pip install -r requirements.txt
    python -m uvicorn server:app --port 8765     # open http://localhost:8765

Run from inside the `app/` folder so `server.py` and `static/` resolve.

Features: projects, class list, image upload, bounding boxes (draw / move / resize / nudge),
zoom (wheel) / pan (alt- or middle-drag) / fit (F), undo (Ctrl+Z),
per-image label, done flags, train/valid/test split, class-balance stats,
export to COCO, YOLO, Pascal VOC and folder-per-class.

Model-assisted labeling, two kinds:
- **Auto-label (YOLO boxes):** `pip install ultralytics`, then the "Auto-label with YOLO" button proposes
  bounding boxes from a pretrained COCO model (set `YOLO_MODEL` to change weights; default `yolo11n.pt`).
  Missing COCO class names are added to the project. You keep/delete the boxes, then Save.
- **Suggest (image-level label):** export your trained classifier to ONNX, save the class names as
  `<model>.onnx.classes.json`, then run with `MODEL_PATH=path\model.onnx`.

Neither is faked: without the dependency/weights, each button reports that it is unavailable.
