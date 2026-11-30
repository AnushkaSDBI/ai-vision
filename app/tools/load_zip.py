"""Upload images from a local zip (or folder) into the annotator via its API.

Run where you can reach the running API (e.g. the DataLab terminal, app started with `bash run.sh`):
    python tools/load_zip.py ../everyday_60.zip                 # -> project "everyday"
    python tools/load_zip.py ../everyday_60.zip --project demo  # custom project name

Env: ANNOTATOR_API (default http://localhost:8000). Only image files are uploaded; the project is
reused if it already exists, else created. No code from the zip is executed -- image bytes only.
"""
import io, os, sys, zipfile
import requests
from PIL import Image

API = os.environ.get("ANNOTATOR_API", "http://localhost:8000").rstrip("/")
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp")

args = sys.argv[1:]
project = "everyday"
if "--project" in args:
    i = args.index("--project"); project = args[i + 1]; del args[i:i + 2]
src = args[0] if args else "../everyday_60.zip"

# collect (name, bytes) image pairs from a folder or a zip
pairs = []
if os.path.isdir(src):
    for root, _, fs in os.walk(src):
        for f in fs:
            if f.lower().endswith(IMG_EXT):
                with open(os.path.join(root, f), "rb") as fh:
                    pairs.append((f, fh.read()))
else:
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            if n.lower().endswith(IMG_EXT) and not n.endswith("/"):
                pairs.append((os.path.basename(n), z.read(n)))

files = []
for name, b in pairs:
    try:
        Image.open(io.BytesIO(b)).verify()                 # it really is an image, not just a name
        files.append(("files", (name, b, "image/jpeg")))
    except Exception as e:
        print("skip", name, "->", e)
if not files:
    sys.exit(f"No valid images found in {src}")
print(f"{len(files)} images ready from {src}")

try:
    ps = requests.get(f"{API}/api/projects", timeout=30).json()
    pid = next((p["id"] for p in ps if p["name"] == project), None)
    if pid is None:
        pid = requests.post(f"{API}/api/projects", json={"name": project}, timeout=30).json()["id"]
    added = requests.post(f"{API}/api/projects/{pid}/images", files=files, timeout=600).json()["added"]
except requests.RequestException as e:
    sys.exit(f"API not reachable at {API} ({e}). Start the app first (bash run.sh).")
print(f"Uploaded {added} images into project '{project}' ({pid}). Open it in the UI.")
