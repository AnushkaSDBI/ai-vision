# Ledger — image annotation

    pip install -r requirements.txt
    python -m uvicorn server:app --port 8765     # open http://localhost:8765

Run from inside the `app/` folder so `server.py` and `static/` resolve.

Features: projects, class list, image upload, bounding boxes (draw / move / resize / nudge),
zoom (wheel) / pan (alt- or middle-drag) / fit (F), undo (Ctrl+Z),
per-image label, done flags, train/valid/test split, class-balance stats,
export to COCO, YOLO, Pascal VOC and folder-per-class.

Model-assisted labeling: export your trained classifier to ONNX, save the class names as
`<model>.onnx.classes.json`, then run with `MODEL_PATH=path\model.onnx`. Without it the
"Suggest from model" button reports that no model is loaded (it never fakes predictions).
It suggests image-level labels only, not boxes.
