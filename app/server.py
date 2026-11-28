import io, json, os, random, sqlite3, uuid, zipfile
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

ROOT = Path(__file__).parent
DATA = ROOT / "data"
IMG = DATA / "images"
IMG.mkdir(parents=True, exist_ok=True)
DB = DATA / "app.db"

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, classes TEXT DEFAULT '[]', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS images(id TEXT PRIMARY KEY, project TEXT, filename TEXT, w INTEGER, h INTEGER,
        label TEXT, boxes TEXT DEFAULT '[]', split TEXT DEFAULT 'train', done INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    # stats: per-image effort log {sec, draws, edits, dels, ai}. ALTER so pre-existing DBs gain the column.
    try: c.execute("ALTER TABLE images ADD COLUMN stats TEXT DEFAULT '{}'")
    except sqlite3.OperationalError: pass

app = FastAPI(title="Annotator")

class NewProject(BaseModel):
    name: str
class ClassList(BaseModel):
    classes: list[str]
class Ann(BaseModel):
    label: str | None = None
    boxes: list[dict] = []   # {x,y,w,h,cls} in pixel coords of the original image
    done: bool = False
    stats: dict = {}         # effort log: {sec, draws, edits, dels, ai}

def img_row(r):
    d = dict(r); d["boxes"] = json.loads(d["boxes"]); d["done"] = bool(d["done"])
    d["stats"] = json.loads(d["stats"] or "{}") if "stats" in d.keys() else {}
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
        c.execute("UPDATE images SET label=?, boxes=?, done=?, stats=? WHERE id=?",
                  (a.label, json.dumps(a.boxes), int(a.done), json.dumps(a.stats), iid))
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
def load_yolo():
    global YOLO_MODEL, YOLO_ERR
    try:
        from ultralytics import YOLO
        YOLO_MODEL = YOLO(os.environ.get("YOLO_MODEL", "yolo11n.pt"))
        YOLO_ERR = None
    except Exception as e:
        YOLO_ERR = f"{type(e).__name__}: {e}"

@app.post("/api/images/{iid}/detect")
def detect(iid: str, conf: float = 0.25):
    p = IMG / f"{iid}.jpg"
    if not p.exists(): raise HTTPException(404)
    if YOLO_MODEL is None: load_yolo()
    if YOLO_MODEL is None:
        raise HTTPException(409, f"YOLO unavailable: {YOLO_ERR or 'pip install ultralytics on the API'}")
    res = YOLO_MODEL(str(p), conf=conf, verbose=False)[0]
    out = []
    for b in res.boxes:
        x1, y1, x2, y2 = (float(v) for v in b.xyxy[0].tolist())
        out.append({"x": round(x1, 1), "y": round(y1, 1), "w": round(x2 - x1, 1), "h": round(y2 - y1, 1),
                    "label": res.names[int(b.cls[0])], "score": round(float(b.conf[0]), 3)})
    return {"detections": out}

# ---- effort metrics ----------------------------------------------------------
# The app's own measuring instrument: how much time/interaction each image cost, and
# whether the AI suggestion was used. This is the "measure the AI, don't just ship it"
# idea -- commercial tools publish speed-up claims with no method; this reports one.
def _median(xs):
    xs = sorted(xs); n = len(xs)
    if n == 0: return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

def effort_metrics(imgs):
    rows = [i["stats"] for i in imgs if i.get("stats")]        # only images that were actually worked on
    man = [r["sec"] for r in rows if r.get("sec", 0) > 0 and not r.get("ai")]
    ast = [r["sec"] for r in rows if r.get("sec", 0) > 0 and r.get("ai")]
    n_ai = sum(1 for r in rows if r.get("ai"))
    man_med, ast_med = _median(man), _median(ast)
    return {
        "images_measured": len(rows),
        "median_sec_manual": round(man_med, 1),
        "median_sec_assisted": round(ast_med, 1),
        # speed-up only means something when both arms have data; null otherwise, not a fake number.
        "speedup_manual_over_assisted": round(man_med / ast_med, 2) if (man and ast and ast_med) else None,
        "images_used_ai": n_ai,
        "ai_usage_rate": round(n_ai / len(rows), 3) if rows else 0.0,
        "total_boxes_drawn": sum(r.get("draws", 0) for r in rows),
        "total_edits": sum(r.get("edits", 0) for r in rows),
        "total_deletes": sum(r.get("dels", 0) for r in rows),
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
        elif fmt == "classification":
            for i in imgs:
                if i["label"]: z.write(IMG / f"{i['id']}.jpg", f"{i['split']}/{i['label']}/{i['id']}.jpg")
        elif fmt == "metrics":
            # per-image effort log + a summary row, for the report's "effort saved" analysis.
            rows = ["filename,split,boxes,seconds,draws,edits,deletes,used_ai,done"]
            for i in imgs:
                s = i["stats"]
                rows.append(f'{i["filename"]},{i["split"]},{len(i["boxes"])},{s.get("sec",0):.1f},'
                            f'{s.get("draws",0)},{s.get("edits",0)},{s.get("dels",0)},{int(bool(s.get("ai")))},{int(i["done"])}')
            z.writestr("effort_log.csv", "\n".join(rows))
            z.writestr("summary.json", json.dumps(effort_metrics(imgs), indent=2))
        else:
            raise HTTPException(400, "fmt: coco | yolo | voc | classification | metrics")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-{fmt}.zip"'})

@app.get("/")
def index(): return FileResponse(ROOT / "static" / "index.html")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
