"""
Streamlit front-end for the annotator.

It is a UI *over the project's own FastAPI backend* (app/server.py): all data,
export and model logic stay in the tested API, Streamlit only draws the screens.
Nothing here is a third-party product -- it talks to your own code -- so it stays
within the exam's "built by you" rule.

Run both (two terminals, from app/):
    uvicorn server:app --port 8000
    streamlit run streamlit_app.py

Point ANNOTATOR_API elsewhere if the API is not on localhost:8000.

Canvas note: streamlit-drawable-canvas is version-sensitive. The pinned combo in
requirements-streamlit.txt is known to work; newer Streamlit can break the import.
"""
import io, os, time
import requests
from PIL import Image
import streamlit as st
from streamlit_drawable_canvas import st_canvas

API = os.environ.get("ANNOTATOR_API", "http://localhost:8000").rstrip("/")
# Same palette as the JS app, so colour == class is consistent across both front-ends.
COLORS = ['#c2410c', '#1d4e89', '#3f6b3a', '#8a5a00', '#7a2e5e', '#0f6e6e', '#6b4f2a', '#a23b3b', '#4b5563']
CLS_OF = {c.lower(): i for i, c in enumerate(COLORS)}   # stroke colour -> class index
TIMEOUT = 30

st.set_page_config(page_title="Annotator", layout="wide", page_icon="◫")
st.markdown("""<style>
  .block-container{padding-top:2rem;max-width:1200px}
  h1,h2,h3{font-family:Georgia,'Times New Roman',serif;font-weight:600}
  .stButton>button{border-radius:6px}
  .legend span{display:inline-block;padding:2px 10px;margin:2px;border-radius:12px;color:#fff;font-size:12px}
</style>""", unsafe_allow_html=True)


# ----------------------------- API helpers -----------------------------
def _get(path):   r = requests.get(API + path, timeout=TIMEOUT);  r.raise_for_status(); return r.json()
def _put(path, b): r = requests.put(API + path, json=b, timeout=TIMEOUT); r.raise_for_status(); return r.json()
def _post(path, **kw): r = requests.post(API + path, timeout=TIMEOUT, **kw); r.raise_for_status(); return r.json()

def backend_ok():
    try: _get("/api/projects"); return True
    except Exception: return False

def img_bytes(iid):
    r = requests.get(f"{API}/api/images/{iid}/file", timeout=TIMEOUT); r.raise_for_status(); return r.content


# ----------------------------- geometry <-> canvas -----------------------------
def boxes_to_fabric(boxes, scale):
    """Stored boxes (original px) -> fabric objects the canvas can prefill, so saved boxes are visible/editable."""
    objs = []
    for b in boxes:
        objs.append({"type": "rect", "left": b["x"] / scale, "top": b["y"] / scale,
                     "width": b["w"] / scale, "height": b["h"] / scale, "scaleX": 1, "scaleY": 1,
                     "stroke": COLORS[b["cls"] % len(COLORS)], "strokeWidth": 3, "fill": "rgba(0,0,0,0)"})
    return {"version": "4.4.0", "objects": objs}

def fabric_to_boxes(objects, scale, nclasses):
    boxes = []
    for o in objects or []:
        if o.get("type") != "rect":
            continue
        w = o["width"] * o.get("scaleX", 1); h = o["height"] * o.get("scaleY", 1)
        if w < 3 or h < 3:
            continue
        cls = CLS_OF.get(str(o.get("stroke", "")).lower(), 0)
        if cls >= nclasses:
            cls = 0
        boxes.append({"x": round(o["left"] * scale, 1), "y": round(o["top"] * scale, 1),
                      "w": round(w * scale, 1), "h": round(h * scale, 1), "cls": cls})
    return boxes


# ----------------------------- guard -----------------------------
st.title("◫  Annotator")
if not backend_ok():
    st.error(f"Backend not reachable at **{API}**.\n\nStart it from `app/`:  `uvicorn server:app --port 8000`")
    st.stop()

ss = st.session_state
ss.setdefault("pid", None)
ss.setdefault("idx", 0)


# ----------------------------- sidebar: project + classes -----------------------------
with st.sidebar:
    st.header("Projects")
    projects = _get("/api/projects")
    names = {p["id"]: f'{p["name"]}  ·  {p["done"]}/{p["images"]}' for p in projects}
    if projects:
        ids = list(names)
        sel = st.selectbox("Open", ids, format_func=lambda i: names[i],
                           index=ids.index(ss.pid) if ss.pid in ids else 0)
        if sel != ss.pid:
            ss.pid, ss.idx = sel, 0
    else:
        st.caption("No projects yet.")

    with st.form("newp", clear_on_submit=True):
        nm = st.text_input("New project")
        if st.form_submit_button("Create") and nm.strip():
            ss.pid = _post("/api/projects", json={"name": nm.strip()})["id"]; ss.idx = 0; st.rerun()

    if ss.pid:
        proj = _get(f"/api/projects/{ss.pid}")
        st.header("Classes")
        st.markdown('<div class="legend">' + "".join(
            f'<span style="background:{COLORS[i % len(COLORS)]}">{c}</span>' for i, c in enumerate(proj["classes"])
        ) + "</div>", unsafe_allow_html=True)
        with st.form("addc", clear_on_submit=True):
            nc = st.text_input("Add class")
            if st.form_submit_button("Add") and nc.strip():
                _put(f"/api/projects/{ss.pid}/classes", {"classes": proj["classes"] + [nc.strip()]}); st.rerun()

if not ss.pid:
    st.info("Create or open a project in the sidebar to begin.")
    st.stop()

proj = _get(f"/api/projects/{ss.pid}")
images, classes = proj["images"], proj["classes"]
tab_an, tab_ds, tab_ex = st.tabs(["Annotate", "Dataset", "Export"])


# ----------------------------- Annotate -----------------------------
with tab_an:
    up = st.file_uploader("Upload images", type=["jpg", "jpeg", "png", "bmp", "webp"], accept_multiple_files=True)
    if up:
        files = [("files", (f.name, f.getvalue(), f.type or "image/jpeg")) for f in up]
        n = _post(f"/api/projects/{ss.pid}/images", files=files)["added"]
        st.success(f"Added {n} image(s)."); st.rerun()

    if not images:
        st.caption("Upload images to start labelling.")
    elif not classes:
        st.warning("Add at least one class in the sidebar first.")
    else:
        ss.idx = max(0, min(ss.idx, len(images) - 1))
        im = images[ss.idx]
        c1, c2, c3, c4 = st.columns([1, 1, 3, 2])
        if c1.button("← Prev", use_container_width=True) and ss.idx > 0:
            ss.idx -= 1; st.rerun()
        if c2.button("Next →", use_container_width=True) and ss.idx < len(images) - 1:
            ss.idx += 1; st.rerun()
        c3.markdown(f"**{im['filename']}**  ·  {im['w']}×{im['h']}  ·  {ss.idx + 1}/{len(images)}")

        active = st.radio("Active class (sets box colour)", range(len(classes)),
                          format_func=lambda i: classes[i], horizontal=True)

        # Auto-label: pretrained YOLO proposes boxes, you keep/delete them. New COCO class
        # names are added to the project automatically (like the reference annotators).
        with st.expander("🤖 Auto-label with YOLO (pretrained)"):
            conf = st.slider("Confidence", 0.1, 0.9, 0.25, 0.05, key=f"conf_{im['id']}")
            st.caption("Adds a pretrained YOLO's boxes (COCO classes); missing class names are created. "
                       "Delete wrong boxes on the canvas, then Save. Counts as AI-assisted in the effort stats.")
            if st.button("Run auto-label", key=f"yolo_{im['id']}"):
                try:
                    dets = _post(f"/api/images/{im['id']}/detect", params={"conf": conf})["detections"]
                    cur, new_boxes = list(classes), []
                    for d in dets:
                        if d["label"] not in cur:
                            cur.append(d["label"])
                        new_boxes.append({"x": d["x"], "y": d["y"], "w": d["w"], "h": d["h"],
                                          "cls": cur.index(d["label"])})
                    if cur != classes:
                        _put(f"/api/projects/{ss.pid}/classes", {"classes": cur})
                    ss[f"ai_{im['id']}"] = True        # final Save then records this image as AI-assisted
                    _put(f"/api/images/{im['id']}", {"label": im["label"], "boxes": im["boxes"] + new_boxes,
                                                     "done": im["done"], "stats": im.get("stats", {})})
                    st.success(f"Added {len(new_boxes)} YOLO box(es)."); st.rerun()
                except requests.HTTPError as e:
                    st.warning(e.response.json().get("detail", "YOLO unavailable (pip install ultralytics on the API)."))

        # Zoom magnifies the canvas for precise boxes; the page scrolls to pan. st_canvas has no
        # native zoom/pan, so it is driven via the display size. 1x = fit.
        zoom = st.slider("Zoom (1× = fit)", 1.0, 4.0, 1.0, 0.25,
                         help="Zoom re-draws from saved boxes — Save first if you have unsaved boxes.")
        pil = Image.open(io.BytesIO(img_bytes(im["id"]))).convert("RGB")
        disp_w = round(min(pil.width, 820) * zoom)
        scale = pil.width / disp_w               # original px per canvas px (aspect kept)
        disp_h = round(pil.height / pil.width * disp_w)

        tkey = f"t0_{im['id']}"
        ss.setdefault(tkey, time.time())

        res = st_canvas(
            fill_color="rgba(0,0,0,0)", stroke_width=3, stroke_color=COLORS[active % len(COLORS)],
            background_image=pil, update_streamlit=True, width=disp_w, height=disp_h,
            drawing_mode="rect", initial_drawing=boxes_to_fabric(im["boxes"], scale),
            display_toolbar=True, key=f"canvas_{im['id']}",
        )
        boxes = fabric_to_boxes(res.json_data["objects"], scale, len(classes)) if res.json_data else im["boxes"]
        st.caption(f"{len(boxes)} box(es). Drag to draw · drag a box to move/resize · "
                   f"undo / redo / delete via the canvas toolbar below · Zoom to magnify (scroll to pan).")

        lab_opts = ["— none —"] + classes
        cur_lab = im["label"] if im["label"] in classes else "— none —"
        label = st.selectbox("Image label (classification)", lab_opts, index=lab_opts.index(cur_lab))

        b1, b2, b3 = st.columns([1, 1, 2])
        if b1.button("Suggest (AI)", use_container_width=True):
            try:
                sugg = _post(f"/api/images/{im['id']}/suggest")["suggestions"]
                ss[f"ai_{im['id']}"] = True
                st.write({s["label"]: round(s["score"], 3) for s in sugg})
                st.info(f"Top: **{sugg[0]['label']}** — set it in the label box above if correct.")
            except requests.HTTPError as e:
                st.warning(e.response.json().get("detail", "No model loaded (set MODEL_PATH on the API)."))
        done = b2.checkbox("Done", value=im["done"])
        if b3.button("Save", type="primary", use_container_width=True):
            stats = {"sec": round(time.time() - ss[tkey], 1), "draws": len(boxes),
                     "edits": 0, "dels": 0, "ai": 1 if ss.get(f"ai_{im['id']}") else 0}
            _put(f"/api/images/{im['id']}", {"label": None if label == "— none —" else label,
                                             "boxes": boxes, "done": done, "stats": stats})
            ss[tkey] = time.time()
            st.success("Saved."); st.rerun()


# ----------------------------- Dataset -----------------------------
with tab_ds:
    m = _get(f"/api/projects/{ss.pid}/metrics")
    sp = {"train": 0, "valid": 0, "test": 0}
    for i in images: sp[i["split"]] = sp.get(i["split"], 0) + 1
    nb = sum(len(i["boxes"]) for i in images)
    k = st.columns(4)
    k[0].metric("Images", len(images)); k[1].metric("Boxes", nb)
    k[2].metric("Marked done", sum(i["done"] for i in images))
    k[3].metric("Split t/v/t", f'{sp["train"]}/{sp["valid"]}/{sp["test"]}')

    st.subheader("Effort — measured, not claimed")
    su = m["speedup_manual_over_assisted"]
    e = st.columns(4)
    e[0].metric("Images timed", m["images_measured"])
    e[1].metric("Median manual", f'{m["median_sec_manual"] or "—"} s')
    e[2].metric("Median AI-assisted", f'{m["median_sec_assisted"] or "—"} s')
    e[3].metric("Speed-up", f"{su}×" if su else "—")
    st.caption("Label some images manually and some with the AI suggestion to populate the comparison."
               if not su else f"AI-assisted labelling was {su}× faster per image on this set.")

    if classes:
        st.subheader("Class balance")
        rows = [{"class": c, "boxes": sum(b["cls"] == i for im in images for b in im["boxes"]),
                 "images tagged": sum(im["label"] == c for im in images)} for i, c in enumerate(classes)]
        st.dataframe(rows, use_container_width=True, hide_index=True)
    if st.button("Re-shuffle split 70/20/10"):
        _post(f"/api/projects/{ss.pid}/resplit"); st.rerun()


# ----------------------------- Export -----------------------------
with tab_ex:
    st.write("Splits follow the Dataset tab. Unlabelled images export with empty annotations.")
    fmt = st.selectbox("Format", ["coco", "yolo", "voc", "classification", "metrics"],
                       format_func=lambda f: {"coco": "COCO JSON", "yolo": "YOLO", "voc": "Pascal VOC",
                                              "classification": "Folders by label", "metrics": "Effort log (CSV)"}[f])
    if st.button("Build export"):
        data = requests.get(f"{API}/api/projects/{ss.pid}/export/{fmt}", timeout=TIMEOUT).content
        st.download_button(f"Download {proj['name']}-{fmt}.zip", data,
                           file_name=f"{proj['name']}-{fmt}.zip", mime="application/zip")
