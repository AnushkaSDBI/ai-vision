"""Download CC street photos and load them straight into the annotator via its API.

Run in the SAME container as the running API (uvicorn on :8000):
    python tools/fetch_demo_images.py

Env: ANNOTATOR_API (default http://localhost:8000), DEMO_PROJECT (default "street-demo").
Images come from Wikimedia Commons (Creative Commons), themed so the pretrained YOLO
(COCO-80) finds plenty to auto-label: people, cars, buses, bikes, traffic lights, dogs.
Roads / sky / buildings are NOT COCO classes and won't auto-box -- draw those by hand.
"""
import io, json, os, sys, time, urllib.parse, urllib.request

try:
    import requests  # ships with the app's requirements
except ImportError:
    sys.exit("pip install requests")

API = os.environ.get("ANNOTATOR_API", "http://localhost:8000").rstrip("/")
PROJECT = os.environ.get("DEMO_PROJECT", "street-demo")
UA = "ai-vision-demo-fetch/1.0 (educational coursework)"
SEARCHES = ["street traffic cars", "pedestrian crossing city", "cyclist road",
            "city bus street", "dog walking street", "crowd people walking city",
            "parked cars road", "bicycle lane commuters", "market street people",
            "motorcycle traffic", "train station platform people", "cafe street chairs"]
PER = int(os.environ.get("DEMO_PER", "8"))   # ~PER x len(SEARCHES) images; raise DEMO_PER for more
CLASSES = ["person", "car", "bus", "truck", "bicycle",
           "motorcycle", "traffic light", "dog", "cat"]

def commons_urls(search, limit):
    q = urllib.parse.urlencode({
        "action": "query", "generator": "search",
        "gsrsearch": f"filetype:bitmap {search}", "gsrlimit": str(limit),
        "gsrnamespace": "6", "prop": "imageinfo",
        "iiprop": "url|mime", "iiurlwidth": "900", "format": "json",
    })
    req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{q}",
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    urls = []
    for pg in data.get("query", {}).get("pages", {}).values():
        ii = (pg.get("imageinfo") or [{}])[0]
        if ii.get("mime", "").startswith("image/") and ii.get("thumburl"):
            urls.append(ii["thumburl"])
    return urls

def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

urls = []
for s in SEARCHES:
    try:
        urls += commons_urls(s, PER)
    except Exception as e:
        print("search failed:", s, "->", e)
urls = list(dict.fromkeys(urls))  # dedup, keep order
if not urls:
    sys.exit("No image URLs from Commons - check the container's outbound network.")

files = []
for i, u in enumerate(urls):
    try:
        b = download(u)
        from PIL import Image
        Image.open(io.BytesIO(b)).verify()
        files.append(("files", (f"demo_{i:02d}.jpg", b, "image/jpeg")))
    except Exception as e:
        print("skip", u, "->", e)
    time.sleep(0.4)  # stay under Wikimedia's rate limit
print(f"{len(files)} images fetched")
if not files:
    sys.exit("No valid images downloaded.")

try:
    pid = requests.post(f"{API}/api/projects", json={"name": PROJECT}, timeout=30).json()["id"]
    requests.put(f"{API}/api/projects/{pid}/classes", json={"classes": CLASSES}, timeout=30).raise_for_status()
    added = requests.post(f"{API}/api/projects/{pid}/images", files=files, timeout=180).json()["added"]
except requests.RequestException as e:
    sys.exit(f"API not reachable at {API} ({e}). Start uvicorn first, or set ANNOTATOR_API.")

print(f"\nProject '{PROJECT}' ({pid}) created with {added} images. Pick it in the UI.")
assert added > 0, "upload reported 0 images added"
