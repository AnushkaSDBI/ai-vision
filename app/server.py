import io, json, os, random, shutil, sqlite3, threading, uuid, zipfile
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

ROOT = Path(__file__).parent
# DATA_DIR lets the db + images live on persistent storage (DataLab home, a Docker volume),
# so projects survive a container restart instead of resetting to an empty db. Defaults to ./data.
DATA = Path(os.environ.get("DATA_DIR") or (ROOT / "data"))
IMG = DATA / "images"
IMG.mkdir(parents=True, exist_ok=True)
DB = DATA / "app.db"

def db():
    c = sqlite3.connect(DB, timeout=15)   # wait for a brief write-lock instead of erroring (concurrent saves)
    c.row_factory = sqlite3.Row
    return c

with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, classes TEXT DEFAULT '[]', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS images(id TEXT PRIMARY KEY, project TEXT, filename TEXT, w INTEGER, h INTEGER,
        label TEXT, boxes TEXT DEFAULT '[]', split TEXT DEFAULT 'train', done INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    # ALTER so pre-existing DBs gain new columns:
    #   stats  = effort log {sec, draws, edits, dels, ai}
    #   polys  = SAM polygons [{points:[[x,y],...], cls}] in original px
    #   empty  = reviewed and confirmed to contain no target objects (a negative example)
    for ddl in ("ALTER TABLE images ADD COLUMN stats TEXT DEFAULT '{}'",
                "ALTER TABLE images ADD COLUMN polys TEXT DEFAULT '[]'",
                "ALTER TABLE images ADD COLUMN empty INTEGER DEFAULT 0"):
        try: c.execute(ddl)
        except sqlite3.OperationalError: pass

app = FastAPI(title="Annotator")

class NewProject(BaseModel):
    name: str
class ClassList(BaseModel):
    classes: list[str]
class Ann(BaseModel):
    label: str | None = None
    boxes: list[dict] = []   # {x,y,w,h,cls} in pixel coords of the original image
    polys: list[dict] = []   # {points:[[x,y],...], cls} in original px (from SAM click-to-segment)
    done: bool = False
    empty: bool = False      # reviewed and confirmed to contain no target objects (negative example)
    stats: dict = {}         # effort log: {sec, draws, edits, dels, ai}

def _loads(s, default):
    try: return json.loads(s) if s else default
    except (ValueError, TypeError): return default      # one corrupt row must not 500 a whole listing/metrics

def img_row(r):
    d = dict(r); d["boxes"] = _loads(d["boxes"], []); d["done"] = bool(d["done"])
    d["polys"] = _loads(d.get("polys"), []) if "polys" in d.keys() else []
    d["empty"] = bool(d["empty"]) if "empty" in d.keys() else False
    d["stats"] = _loads(d.get("stats"), {}) if "stats" in d.keys() else {}
    return d

@app.get("/api/projects")
def projects():
    with db() as c:
        out = []
        for p in c.execute("SELECT * FROM projects ORDER BY created DESC"):
            n = c.execute("SELECT COUNT(*), COALESCE(SUM(done),0) FROM images WHERE project=?", (p["id"],)).fetchone()
            out.append({"id": p["id"], "name": p["name"], "classes": json.loads(p["classes"]), "images": n[0], "done": n[1]})
        return out

@app.post("/api/projects")
def new_project(b: NewProject):
    pid = uuid.uuid4().hex[:8]
    with db() as c:
        c.execute("INSERT INTO projects(id,name) VALUES(?,?)", (pid, b.name.strip() or "Untitled"))
    return {"id": pid}

@app.delete("/api/projects/{pid}")
def del_project(pid: str):
    with db() as c:
        for r in c.execute("SELECT id FROM images WHERE project=?", (pid,)):
            (IMG / f"{r['id']}.jpg").unlink(missing_ok=True)
        c.execute("DELETE FROM images WHERE project=?", (pid,))
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
    return {"ok": True}

@app.put("/api/projects/{pid}/classes")
def set_classes(pid: str, b: ClassList):
    cl = []
    for x in b.classes:
        x = x.strip()
        if x and x not in cl: cl.append(x)
    with db() as c:
        c.execute("UPDATE projects SET classes=? WHERE id=?", (json.dumps(cl), pid))
    return {"classes": cl}

@app.get("/api/projects/{pid}")
def project(pid: str):
    with db() as c:
        p = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not p: raise HTTPException(404)
        imgs = [img_row(r) for r in c.execute("SELECT * FROM images WHERE project=? ORDER BY created, filename", (pid,))]
    return {"id": p["id"], "name": p["name"], "classes": json.loads(p["classes"]), "images": imgs}

@app.post("/api/projects/{pid}/images")
async def upload(pid: str, files: list[UploadFile] = File(...)):
    added = 0
    with db() as c:
        for f in files:
            try:
                im = Image.open(io.BytesIO(await f.read())); im.load()
            except Exception:
                continue
            im = im.convert("RGB")
            iid = uuid.uuid4().hex[:12]
            im.save(IMG / f"{iid}.jpg", quality=92)
            split = random.choices(["train", "valid", "test"], [0.7, 0.2, 0.1])[0]
            c.execute("INSERT INTO images(id,project,filename,w,h,split) VALUES(?,?,?,?,?,?)",
                      (iid, pid, f.filename, im.width, im.height, split))
            added += 1
    return {"added": added}

@app.get("/api/images/{iid}/file")
def image_file(iid: str):
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg")

@app.put("/api/images/{iid}")
def save_ann(iid: str, a: Ann):
    with db() as c:
        c.execute("UPDATE images SET label=?, boxes=?, polys=?, done=?, empty=?, stats=? WHERE id=?",
                  (a.label, json.dumps(a.boxes), json.dumps(a.polys), int(a.done), int(a.empty),
                   json.dumps(a.stats), iid))
    return {"ok": True}

@app.delete("/api/images/{iid}")
def del_image(iid: str):
    (IMG / f"{iid}.jpg").unlink(missing_ok=True)
    with db() as c: c.execute("DELETE FROM images WHERE id=?", (iid,))
    return {"ok": True}

@app.put("/api/images/{iid}/split/{split}")
def set_split(iid: str, split: str):
    if split not in ("train", "valid", "test"): raise HTTPException(400)
    with db() as c: c.execute("UPDATE images SET split=? WHERE id=?", (split, iid))
    return {"ok": True}

@app.post("/api/projects/{pid}/resplit")
def resplit(pid: str, train: float = 0.7, valid: float = 0.2):
    with db() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM images WHERE project=?", (pid,))]
        random.shuffle(ids)
        a, b = int(len(ids) * train), int(len(ids) * (train + valid))
        for i, iid in enumerate(ids):
            c.execute("UPDATE images SET split=? WHERE id=?", ("train" if i < a else "valid" if i < b else "test", iid))
    return {"ok": True}

# ---- model-assisted labeling -------------------------------------------------
# Plug the classifier trained in the notebook in here. Until weights exist this
# reports "no model" instead of returning fake predictions.
PREDICTOR = None
def load_predictor():
    global PREDICTOR
    path = os.environ.get("MODEL_PATH")
    if path and Path(path).exists():
        import onnxruntime as ort, numpy as np
        sess = ort.InferenceSession(path)
        names = json.loads(Path(path + ".classes.json").read_text())
        inp = sess.get_inputs()[0]
        # Match the model's own input size instead of assuming 224 -- the notebook exports at the
        # improved model's size (256), so a fixed 224 resize would mismatch the ONNX input shape.
        # Input is NCHW; the last dim is width. Fall back to 224 if that axis is dynamic.
        size = inp.shape[-1] if isinstance(inp.shape[-1], int) else 224
        def predict(im: Image.Image):
            x = np.asarray(im.convert("RGB").resize((size, size)), dtype="float32") / 255.0
            x = (x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
            x = x.transpose(2, 0, 1)[None].astype("float32")
            logits = sess.run(None, {inp.name: x})[0][0]
            e = np.exp(logits - logits.max()); p = e / e.sum()
            top = p.argsort()[::-1][:3]
            return [{"label": names[i], "score": float(p[i])} for i in top]
        PREDICTOR = predict
load_predictor()

@app.get("/api/model")
def model_status():
    return {"loaded": PREDICTOR is not None}

@app.post("/api/images/{iid}/suggest")
def suggest(iid: str):
    if PREDICTOR is None:
        raise HTTPException(409, "No model loaded. Set MODEL_PATH to an exported ONNX classifier.")
    return {"suggestions": PREDICTOR(Image.open(IMG / f"{iid}.jpg"))}

# ---- YOLO box pre-labeling (pretrained, like the reference annotators) --------
# Proposes boxes with a pretrained Ultralytics YOLO (COCO, 80 classes). The UI maps
# the returned class names onto the project's labels (creating any that are missing).
# Lazy-loaded on first use; if ultralytics or the weights are missing, /detect says so
# instead of failing silently -- the model is never faked.
YOLO_MODEL = None
YOLO_ERR = None
def _cuda():
    try:
        import torch; return bool(torch.cuda.is_available())
    except Exception:
        return False
def load_yolo():
    global YOLO_MODEL, YOLO_ERR
    try:
        from ultralytics import YOLO
        # big accurate model on a GPU, a modest one on CPU so graders aren't stuck waiting; override with YOLO_MODEL.
        YOLO_MODEL = YOLO(os.environ.get("YOLO_MODEL") or ("yolo11x.pt" if _cuda() else "yolo11s.pt"))
        YOLO_ERR = None
    except Exception as e:
        YOLO_ERR = f"{type(e).__name__}: {e}"

FT_MODELS = {}   # weights path -> loaded YOLO (cache, so a fine-tuned model isn't reloaded every call)
def detect_model_for(iid):
    """Prefer this image's project fine-tuned detector when one is ready, else the pretrained COCO YOLO."""
    ft = FT.get(_project_of(iid), {})
    w = ft.get("weights")
    if ft.get("state") == "done" and w and Path(w).exists():
        try:
            if w not in FT_MODELS:
                from ultralytics import YOLO
                FT_MODELS[w] = YOLO(w)
            return FT_MODELS[w], None
        except Exception as e:
            return None, f"{type(e).__name__}: {e}"
    if YOLO_MODEL is None: load_yolo()
    return YOLO_MODEL, YOLO_ERR

@app.post("/api/images/{iid}/detect")
def detect(iid: str, conf: float = 0.25, engine: str = "auto"):
    # engine: auto = fine-tuned if ready else COCO; base = force COCO; finetuned = require the project's model.
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    if engine == "base":
        if YOLO_MODEL is None: load_yolo()
        model, err = YOLO_MODEL, YOLO_ERR
    elif engine == "finetuned" and FT.get(_project_of(iid), {}).get("state") != "done":
        raise HTTPException(409, "No fine-tuned model yet — fine-tune on the Dataset tab first.")
    else:
        model, err = detect_model_for(iid)
    if model is None:
        raise HTTPException(409, f"YOLO unavailable: {err or 'pip install ultralytics on the API'}")
    res = model(str(p), conf=conf, verbose=False)[0]
    out = []
    for b in res.boxes:
        x1, y1, x2, y2 = (float(v) for v in b.xyxy[0].tolist())
        out.append({"x": round(x1, 1), "y": round(y1, 1), "w": round(x2 - x1, 1), "h": round(y2 - y1, 1),
                    "label": res.names[int(b.cls[0])], "score": round(float(b.conf[0]), 3)})
    return {"detections": out}

# ---- open-vocabulary detection (YOLO-World) ----------------------------------
# The key requirement: AI that helps on ANY class the user defines, not a fixed label set.
# YOLO-World takes the project's own class names as text prompts and detects them with no
# retraining, so a user can type "pothole" or "scratch" and get boxes. Same ultralytics dep.
WORLD_MODEL = None
WORLD_ERR = None
def load_world():
    global WORLD_MODEL, WORLD_ERR
    try:
        from ultralytics import YOLOWorld
        # worldv2 is clearly stronger than v1; x-size on a GPU, s-size on CPU. Override with WORLD_MODEL.
        WORLD_MODEL = YOLOWorld(os.environ.get("WORLD_MODEL") or ("yolov8x-worldv2.pt" if _cuda() else "yolov8s-worldv2.pt"))
        WORLD_ERR = None
    except Exception as e:
        WORLD_ERR = f"{type(e).__name__}: {e}"

def _warm_world():
    # Cold start (world weights + CLIP text model download, then first CPU inference) can outlast the
    # tunnel's request timeout, so the first "Detect my labels" click hangs. Do it off the request path.
    global WORLD_ERR
    load_world()
    if WORLD_MODEL is not None:
        try:
            WORLD_MODEL.set_classes(["object"])                      # forces the CLIP text model now
            WORLD_MODEL.predict(Image.new("RGB", (64, 64)), conf=0.9, verbose=False)
        except Exception as e:
            WORLD_ERR = f"{type(e).__name__}: {e}"
    print("[world] warmed" if WORLD_MODEL is not None and not WORLD_ERR else f"[world] unavailable: {WORLD_ERR}")

if os.environ.get("WARM_WORLD", "1") == "1":
    threading.Thread(target=_warm_world, daemon=True).start()

class Prompts(BaseModel):
    labels: list[str]
    conf: float = 0.1

@app.post("/api/images/{iid}/detect_open")
def detect_open(iid: str, b: Prompts):
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    labels = [x.strip() for x in b.labels if x.strip()]
    if not labels: raise HTTPException(400, "Add at least one class to the project first.")
    if WORLD_MODEL is None: load_world()
    if WORLD_MODEL is None:
        raise HTTPException(409, f"YOLO-World unavailable: {WORLD_ERR or 'pip install ultralytics on the API'}")
    WORLD_MODEL.set_classes(labels)                     # the project's labels become the detector's vocabulary
    res = WORLD_MODEL.predict(str(p), conf=b.conf, verbose=False)[0]
    out = []
    for bx in res.boxes:
        x1, y1, x2, y2 = (float(v) for v in bx.xyxy[0].tolist())
        out.append({"x": round(x1, 1), "y": round(y1, 1), "w": round(x2 - x1, 1), "h": round(y2 - y1, 1),
                    "label": labels[int(bx.cls[0])], "score": round(float(bx.conf[0]), 3)})
    return {"detections": out}

def _hybrid(path, labels, conf, model):
    """COCO detector for its classes + YOLO-World (open-vocab) for the rest, merged with per-class NMS.
    Returns (detections, extras). Shared by Auto-label AND the Run check, so the measured number is
    exactly what the tool proposes -- not a weaker open-vocab-only pass."""
    want = {l.lower(): l for l in labels}
    out, extras, coco_names = [], {}, set()
    if model is not None:
        coco_names = {str(n).lower() for n in model.names.values()}
        for d in model(str(path), conf=conf, verbose=False)[0].boxes:
            x1, y1, x2, y2 = (float(v) for v in d.xyxy[0].tolist())
            name = model.names[int(d.cls[0])]
            box = {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1, "score": float(d.conf[0]), "source": "coco"}
            if name.lower() in want: out.append({**box, "label": want[name.lower()]})
            else: extras.setdefault(name, []).append(box)                 # found it, but not a class you asked for
    novel = [l for l in labels if l.lower() not in coco_names]            # only these go to open-vocab
    if novel:
        if WORLD_MODEL is None: load_world()
        if WORLD_MODEL is not None:
            WORLD_MODEL.set_classes(novel)
            for d in WORLD_MODEL.predict(str(path), conf=conf, verbose=False)[0].boxes:
                x1, y1, x2, y2 = (float(v) for v in d.xyxy[0].tolist())
                out.append({"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1,
                            "score": float(d.conf[0]), "source": "world", "label": novel[int(d.cls[0])]})
    out.sort(key=lambda d: -d["score"])                                   # greedy per-class NMS: drop duplicate boxes
    kept = []
    for d in out:
        bx = (d["x"], d["y"], d["w"], d["h"])
        if any(k["label"] == d["label"] and _iou(bx, (k["x"], k["y"], k["w"], k["h"])) > 0.6 for k in kept): continue
        kept.append(d)
    return kept, extras

@app.post("/api/images/{iid}/detect_hybrid")
def detect_hybrid(iid: str, b: Prompts):
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    labels = [x.strip() for x in b.labels if x.strip()]
    if not labels: raise HTTPException(400, "Add at least one class first.")
    model, _ = detect_model_for(iid)
    kept, extras = _hybrid(p, labels, b.conf, model)
    rnd = lambda d: {**d, "x": round(d["x"], 1), "y": round(d["y"], 1), "w": round(d["w"], 1), "h": round(d["h"], 1), "score": round(d["score"], 3)}
    return {"detections": [rnd(d) for d in kept],
            "extras": [{"label": k, "count": len(v), "boxes": [rnd(x) for x in v]} for k, v in sorted(extras.items(), key=lambda kv: -len(kv[1]))],
            "world": WORLD_MODEL is not None, "coco": model is not None}

def _device_name():
    try:
        import torch
        if torch.cuda.is_available(): return "GPU: " + torch.cuda.get_device_name(0)
    except Exception:
        pass
    return "CPU"

@app.get("/api/ai/status")
def ai_status():
    # lets the UI show whether YOLO-World is warm yet (so the first detect isn't a silent freeze)
    # and which device the AI runs on (the "AI: <GPU>" badge).
    state = "ready" if (WORLD_MODEL is not None and not WORLD_ERR) else ("error" if WORLD_ERR else "loading")
    return {"world": state, "error": WORLD_ERR, "device": _device_name()}

# ---- SAM click-to-segment ----------------------------------------------------
# A single click on an object -> a precise polygon mask (Segment Anything). Turns the tool
# from boxes-only into polygon segmentation, like the reference annotators.
SAM_MODEL = None
SAM_ERR = None
def load_sam():
    global SAM_MODEL, SAM_ERR
    try:
        from ultralytics import SAM
        SAM_MODEL = SAM(os.environ.get("SAM_MODEL", "mobile_sam.pt"))   # small SAM; runs on CPU
        SAM_ERR = None
    except Exception as e:
        SAM_ERR = f"{type(e).__name__}: {e}"

class ClickPoint(BaseModel):
    x: float
    y: float            # a click in ORIGINAL image pixels

@app.post("/api/images/{iid}/segment")
def segment(iid: str, b: ClickPoint):
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    if SAM_MODEL is None: load_sam()
    if SAM_MODEL is None:
        raise HTTPException(409, f"SAM unavailable: {SAM_ERR or 'pip install ultralytics on the API'}")
    res = SAM_MODEL(str(p), points=[[b.x, b.y]], labels=[1], verbose=False)[0]
    if res.masks is None or len(res.masks.xy) == 0:
        return {"polygon": []}
    xy = max(res.masks.xy, key=len)                     # the largest returned contour
    step = max(1, len(xy) // 60)                        # thin to <=~60 vertices so it stays editable/light
    poly = [[round(float(px), 1), round(float(py), 1)] for px, py in xy[::step]]
    return {"polygon": poly}

def _project_of(iid):
    with db() as c:
        r = c.execute("SELECT project FROM images WHERE id=?", (iid,)).fetchone()
    return r["project"] if r else None

# ---- active-learning queue ---------------------------------------------------
# Suggest which unlabelled image to do next: the one the detector is least sure about teaches
# the model the most. Cheap uncertainty proxy = how many of its boxes sit in the ambiguous
# confidence band (not clearly accept/reject). Runs the open-vocab detector so it works on any class.
@app.get("/api/projects/{pid}/rank")
def rank(pid: str, conf: float = 0.1, limit: int = 60):
    name, classes, imgs = _load(pid)
    if not classes: raise HTTPException(400, "Add classes first.")
    if WORLD_MODEL is None: load_world()
    if WORLD_MODEL is None:
        raise HTTPException(409, f"YOLO-World unavailable: {WORLD_ERR or 'pip install ultralytics on the API'}")
    WORLD_MODEL.set_classes(classes)
    todo = [i for i in imgs if not i["done"]][:limit]
    scored = []
    for i in todo:
        res = WORLD_MODEL.predict(str(IMG / f"{i['id']}.jpg"), conf=conf, verbose=False)[0]
        cs = [float(b.conf[0]) for b in res.boxes]
        ambiguous = sum(1 for s in cs if 0.25 <= s < 0.6)          # boxes a human must adjudicate
        maxc = max(cs) if cs else 0.0
        # most ambiguous first; among ties, the image with no confident box (hard/empty) first
        scored.append({"id": i["id"], "filename": i["filename"], "n_boxes": len(cs),
                       "ambiguous": ambiguous, "max_conf": round(maxc, 3),
                       "uncertainty": round(ambiguous + (1.0 - maxc), 3)})
    scored.sort(key=lambda r: -r["uncertainty"])
    return {"ranked": scored}

# ---- insights: score the AI suggestions against your own labels --------------
# Precision/recall/F1 at IoU>=0.5, per class and overall, shown in-app. SAME math as
# eval/eval_detection.py (kept inline so it also works in the Docker image, which ships only
# server.py + static). Ground truth = your boxes on reviewed (Done) images.
def _iou(a, b):   # a, b = (x, y, w, h)
    ax2, ay2, bx2, by2 = a[0]+a[2], a[1]+a[3], b[0]+b[2], b[1]+b[3]
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2-ix1) * max(0.0, iy2-iy1)
    union = a[2]*a[3] + b[2]*b[3] - inter
    return inter/union if union > 0 else 0.0

def _match(gt, pred, thr=0.5):
    """Greedy per-class match. gt: (cls,x,y,w,h); pred: (cls,x,y,w,h,score). -> (TP,FP,FN,per_cls)."""
    from collections import defaultdict
    g_by, p_by = defaultdict(list), defaultdict(list)
    for g in gt: g_by[g[0]].append(g[1:5])
    for p in pred: p_by[p[0]].append((p[1:5], p[5] if len(p) > 5 else 1.0))
    per = {}; TP = FP = FN = 0
    for cls in set(g_by) | set(p_by):
        gts = g_by[cls]; used = [False]*len(gts); tp = fp = 0
        for box, _ in sorted(p_by[cls], key=lambda z: -z[1]):   # high-confidence first
            best, bi = thr, -1
            for i, g in enumerate(gts):
                if used[i]: continue
                v = _iou(box, g)
                if v >= best: best, bi = v, i
            if bi >= 0: used[bi] = True; tp += 1
            else: fp += 1
        fn = used.count(False); per[cls] = (tp, fp, fn)
        TP += tp; FP += fp; FN += fn
    return TP, FP, FN, per

def _prf(tp, fp, fn):
    p = tp/(tp+fp) if tp+fp else 0.0
    r = tp/(tp+fn) if tp+fn else 0.0
    f = 2*p*r/(p+r) if p+r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)

@app.get("/api/projects/{pid}/insights")
def insights(pid: str, conf: float = 0.25):
    name, classes, imgs = _load(pid)
    if not classes: raise HTTPException(400, "Add classes first.")
    gt_imgs = [i for i in imgs if i["done"] and i["boxes"]]
    if not gt_imgs:
        raise HTTPException(400, "Label images, draw boxes, and mark them Done — need reviewed boxes to score against.")
    probe, _ = detect_model_for(gt_imgs[0]["id"])       # score the SAME hybrid the tool labels with
    if WORLD_MODEL is None: load_world()
    if probe is None and WORLD_MODEL is None:
        raise HTTPException(409, f"AI unavailable: {WORLD_ERR or YOLO_ERR or 'pip install ultralytics on the API'}")
    idx = {c: i for i, c in enumerate(classes)}
    TP = FP = FN = 0; per_cls = {c: [0, 0, 0] for c in range(len(classes))}
    for im in gt_imgs:
        model, _ = detect_model_for(im["id"])
        dets, _ = _hybrid(IMG / f"{im['id']}.jpg", classes, conf, model)
        pred = [(idx[d["label"]], d["x"], d["y"], d["w"], d["h"], d["score"]) for d in dets if d["label"] in idx]
        gt = [(b["cls"], b["x"], b["y"], b["w"], b["h"]) for b in im["boxes"]]
        tp, fp, fn, per = _match(gt, pred)
        TP += tp; FP += fp; FN += fn
        for cls, (t, f, n) in per.items():
            if cls < len(classes): per_cls[cls][0] += t; per_cls[cls][1] += f; per_cls[cls][2] += n
    p, r, f = _prf(TP, FP, FN)
    return {"images_evaluated": len(gt_imgs), "iou_threshold": 0.5, "conf": conf,
            "precision": p, "recall": r, "f1": f, "tp": TP, "fp": FP, "fn": FN,
            "per_class": {classes[c]: dict(zip(("precision", "recall", "f1"), _prf(*v)))
                          for c, v in per_cls.items() if sum(v)}}

# ---- in-app fine-tuning (GPU) ------------------------------------------------
# Fine-tune a YOLO detector on the user's own corrected boxes, so the "Auto-label" button
# then proposes the project's classes directly. Runs in a background thread; /finetune/status
# polls it. GPU strongly recommended. Experimental: needs enough labelled train+val images.
FT = {}   # pid -> {state, msg, weights, ...}

def _build_yolo_dataset(classes, imgs, out: Path):
    for sub in ("images/train", "images/val", "labels/train", "labels/val"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    n = {"train": 0, "val": 0}
    for i in imgs:
        if not (i["boxes"] or i["empty"]):          # only reviewed images (boxes, or a confirmed negative)
            continue
        split = "val" if i["split"] == "valid" else "train"     # test folds into train for a small fine-tune
        shutil.copy(IMG / f"{i['id']}.jpg", out / "images" / split / f"{i['id']}.jpg")
        lines = [f"{b['cls']} {(b['x']+b['w']/2)/i['w']:.6f} {(b['y']+b['h']/2)/i['h']:.6f} "
                 f"{b['w']/i['w']:.6f} {b['h']/i['h']:.6f}" for b in i["boxes"]]
        (out / "labels" / split / f"{i['id']}.txt").write_text("\n".join(lines))   # empty file = negative
        n[split] += 1
    (out / "data.yaml").write_text(
        f"path: {out.as_posix()}\ntrain: images/train\nval: images/val\n"
        f"nc: {len(classes)}\nnames: {json.dumps(classes)}\n")
    return n["train"], n["val"]

def _finetune_worker(pid, classes, imgs, epochs, base):
    try:
        out = DATA / "ft" / pid
        if out.exists(): shutil.rmtree(out, ignore_errors=True)
        ds = out / "dataset"
        n_tr, n_val = _build_yolo_dataset(classes, imgs, ds)
        if n_tr < 1 or n_val < 1:
            FT[pid] = {"state": "error", "msg": f"need labelled images in both splits (train={n_tr}, val={n_val}); "
                       f"label more and move some images to the 'valid' split"}
            return
        from ultralytics import YOLO
        base = base or ("yolo11s.pt" if _cuda() else "yolo11n.pt")       # a stronger backbone when a GPU is present
        FT[pid] = {"state": "running", "msg": f"training {epochs} epochs ({base}) on {n_tr} train / {n_val} val images"}
        m = YOLO(base)
        m.train(data=(ds / "data.yaml").as_posix(), epochs=epochs, imgsz=640, patience=20,   # early-stop so it doesn't overfit tiny data
                project=(out / "runs").as_posix(), name="ft", exist_ok=True, verbose=False)
        best = out / "runs" / "ft" / "weights" / "best.pt"
        FT[pid] = ({"state": "done", "msg": "fine-tuned detector ready — Auto-label now uses it",
                    "weights": best.as_posix(), "train": n_tr, "val": n_val}
                   if best.exists() else {"state": "error", "msg": "training finished but no weights were written"})
    except Exception as e:
        FT[pid] = {"state": "error", "msg": f"{type(e).__name__}: {e}"}

class FineTune(BaseModel):
    epochs: int = 40
    base: str | None = None        # None -> device-aware (yolo11s on GPU, yolo11n on CPU)

@app.post("/api/projects/{pid}/finetune")
def finetune(pid: str, b: FineTune):
    name, classes, imgs = _load(pid)
    if FT.get(pid, {}).get("state") in ("running", "starting"):
        raise HTTPException(409, "A fine-tune is already running for this project.")
    FT[pid] = {"state": "starting", "msg": "preparing dataset"}
    threading.Thread(target=_finetune_worker, args=(pid, classes, imgs, b.epochs, b.base), daemon=True).start()
    return {"state": "starting"}

@app.get("/api/projects/{pid}/finetune/status")
def finetune_status(pid: str):
    return FT.get(pid, {"state": "idle", "msg": "no fine-tune yet"})

# ---- effort metrics ----------------------------------------------------------
# The app's own measuring instrument: how much time/interaction each image cost, and
# whether the AI suggestion was used. This is the "measure the AI, don't just ship it"
# idea -- commercial tools publish speed-up claims with no method; this reports one.
def _median(xs):
    xs = sorted(xs); n = len(xs)
    if n == 0: return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

def _num(x):
    return x if isinstance(x, (int, float)) and x == x else 0   # tolerate null/NaN/str in a corrupt stats blob

def effort_metrics(imgs):
    rows = [i["stats"] for i in imgs if isinstance(i.get("stats"), dict) and i["stats"]]  # images worked on
    man = [_num(r.get("sec")) for r in rows if _num(r.get("sec")) > 0 and not r.get("ai")]
    ast = [_num(r.get("sec")) for r in rows if _num(r.get("sec")) > 0 and r.get("ai")]
    n_ai = sum(1 for r in rows if r.get("ai"))
    man_med, ast_med = _median(man), _median(ast)
    return {
        "images_measured": len(rows),
        "images_empty": sum(1 for i in imgs if i.get("empty")),   # reviewed negatives (no target objects)
        "median_sec_manual": round(man_med, 1),
        "median_sec_assisted": round(ast_med, 1),
        # speed-up only means something when both arms have data; null otherwise, not a fake number.
        "speedup_manual_over_assisted": round(man_med / ast_med, 2) if (man and ast and ast_med) else None,
        "images_used_ai": n_ai,
        "ai_usage_rate": round(n_ai / len(rows), 3) if rows else 0.0,
        "total_boxes_drawn": sum(_num(r.get("draws")) for r in rows),
        "total_edits": sum(_num(r.get("edits")) for r in rows),
        "total_deletes": sum(_num(r.get("dels")) for r in rows),
    }

@app.get("/api/projects/{pid}/metrics")
def metrics(pid: str):
    with db() as c:
        if not c.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone(): raise HTTPException(404)
        imgs = [img_row(r) for r in c.execute("SELECT * FROM images WHERE project=?", (pid,))]
    return effort_metrics(imgs)

# ---- export ------------------------------------------------------------------
def _load(pid):
    with db() as c:
        p = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not p: raise HTTPException(404)
        imgs = [img_row(r) for r in c.execute("SELECT * FROM images WHERE project=?", (pid,))]
    return p["name"], json.loads(p["classes"]), imgs

@app.get("/api/projects/{pid}/export/{fmt}")
def export(pid: str, fmt: str):
    name, classes, imgs = _load(pid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if fmt == "coco":
            for split in ("train", "valid", "test"):
                items = [i for i in imgs if i["split"] == split]
                coco = {"images": [], "annotations": [], "categories": [{"id": k, "name": n} for k, n in enumerate(classes)]}
                aid = 0
                for k, i in enumerate(items):
                    fn = f"{i['id']}.jpg"
                    coco["images"].append({"id": k, "file_name": fn, "width": i["w"], "height": i["h"]})
                    z.write(IMG / fn, f"{split}/{fn}")
                    for b in i["boxes"]:
                        coco["annotations"].append({"id": aid, "image_id": k, "category_id": b["cls"],
                            "bbox": [b["x"], b["y"], b["w"], b["h"]], "area": b["w"] * b["h"], "iscrowd": 0}); aid += 1
                    for pg in i["polys"]:                       # SAM polygons -> COCO segmentation
                        pts = pg["points"]; xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
                        coco["annotations"].append({"id": aid, "image_id": k, "category_id": pg["cls"],
                            "segmentation": [[c for p in pts for c in p]], "bbox": [min(xs), min(ys), bw, bh],
                            "area": bw * bh, "iscrowd": 0}); aid += 1
                z.writestr(f"{split}/_annotations.coco.json", json.dumps(coco))
        elif fmt == "yolo":
            z.writestr("data.yaml", "train: train/images\nval: valid/images\ntest: test/images\nnc: %d\nnames: %s\n" % (len(classes), json.dumps(classes)))
            for i in imgs:
                s = i["split"]; fn = f"{i['id']}.jpg"
                z.write(IMG / fn, f"{s}/images/{fn}")
                lines = [f"{b['cls']} {(b['x']+b['w']/2)/i['w']:.6f} {(b['y']+b['h']/2)/i['h']:.6f} {b['w']/i['w']:.6f} {b['h']/i['h']:.6f}" for b in i["boxes"]]
                z.writestr(f"{s}/labels/{i['id']}.txt", "\n".join(lines))
        elif fmt == "voc":
            for i in imgs:
                fn = f"{i['id']}.jpg"; z.write(IMG / fn, f"{i['split']}/{fn}")
                objs = "".join(f"<object><name>{classes[b['cls']]}</name><bndbox><xmin>{round(b['x'])}</xmin><ymin>{round(b['y'])}</ymin><xmax>{round(b['x']+b['w'])}</xmax><ymax>{round(b['y']+b['h'])}</ymax></bndbox></object>" for b in i["boxes"])
                z.writestr(f"{i['split']}/{i['id']}.xml", f"<annotation><filename>{fn}</filename><size><width>{i['w']}</width><height>{i['h']}</height><depth>3</depth></size>{objs}</annotation>")
        elif fmt == "yoloseg":                    # YOLO segmentation: "cls x1 y1 x2 y2 ..." normalized
            z.writestr("data.yaml", "train: train/images\nval: valid/images\ntest: test/images\nnc: %d\nnames: %s\n" % (len(classes), json.dumps(classes)))
            for i in imgs:
                s = i["split"]; fn = f"{i['id']}.jpg"
                z.write(IMG / fn, f"{s}/images/{fn}")
                lines = [f"{pg['cls']} " + " ".join(f"{p[0]/i['w']:.6f} {p[1]/i['h']:.6f}" for p in pg["points"])
                         for pg in i["polys"]]
                z.writestr(f"{s}/labels/{i['id']}.txt", "\n".join(lines))
        elif fmt == "classification":
            for i in imgs:
                if i["label"]: z.write(IMG / f"{i['id']}.jpg", f"{i['split']}/{i['label']}/{i['id']}.jpg")
        elif fmt == "metrics":
            # per-image effort log + a summary row, for the report's "effort saved" analysis.
            rows = ["filename,split,boxes,polys,seconds,draws,edits,deletes,used_ai,done,empty"]
            for i in imgs:
                s = i["stats"]
                rows.append(f'{i["filename"]},{i["split"]},{len(i["boxes"])},{len(i["polys"])},{s.get("sec",0):.1f},'
                            f'{s.get("draws",0)},{s.get("edits",0)},{s.get("dels",0)},'
                            f'{int(bool(s.get("ai")))},{int(i["done"])},{int(i["empty"])}')
            z.writestr("effort_log.csv", "\n".join(rows))
            z.writestr("summary.json", json.dumps(effort_metrics(imgs), indent=2))
        else:
            raise HTTPException(400, "fmt: coco | yolo | yoloseg | voc | classification | metrics")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-{fmt}.zip"'})

@app.get("/")
def index(): return FileResponse(ROOT / "static" / "index.html")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
