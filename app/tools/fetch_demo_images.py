"""Download CC photos across several domains and load them into the annotator via its API.

Run in the SAME container as the running API (uvicorn on :8000):
    python tools/fetch_demo_images.py

Env: ANNOTATOR_API (default http://localhost:8000), DEMO_PROJECT (default "mixed-demo").
Images come from Wikimedia Commons (Creative Commons), spanning street, indoor, kitchen, retail,
animals, office and sport -- so the demo shows the tool is domain-agnostic, not street-only.
Backgrounds (road / sky / walls) are not detectable objects and are drawn by hand.
"""
import io, json, os, sys, time, urllib.error, urllib.parse, urllib.request

try:
    import requests  # ships with the app's requirements
except ImportError:
    sys.exit("pip install requests")

API = os.environ.get("ANNOTATOR_API", "http://localhost:8000").rstrip("/")
PROJECT = os.environ.get("DEMO_PROJECT", "mixed-demo")
UA = "ai-vision-demo-fetch/1.0 (educational coursework; contact: none)"

def _open(url):
    """GET with polite exponential backoff on 429/503 — Wikimedia rate-limits bursts."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            return urllib.request.urlopen(req, timeout=30).read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 4:
                time.sleep(2 ** attempt + 1)      # 2, 3, 5, 9 s
                continue
            raise
SEARCHES = ["street traffic cars", "pedestrian crossing city", "city bus street",       # street
            "living room interior sofa", "office desk laptop computer",                  # indoor
            "kitchen table food plates", "restaurant dishes meal",                       # food
            "supermarket shelf products bottles", "bookshop books",                      # retail
            "zoo elephant giraffe", "dogs and cats pets",                                # animals
            "tennis match players", "airport terminal luggage"]                          # sport / travel
PER = int(os.environ.get("DEMO_PER", "6"))   # ~PER x len(SEARCHES) images; raise DEMO_PER for more
CLASSES = ["person", "car", "chair", "couch", "tv", "laptop", "bottle", "cup",
           "bowl", "dog", "cat", "suitcase", "book"]   # spans the domains above; add your own in-app

def commons_urls(search, limit):
    q = urllib.parse.urlencode({
        "action": "query", "generator": "search",
        "gsrsearch": f"filetype:bitmap {search}", "gsrlimit": str(limit),
        "gsrnamespace": "6", "prop": "imageinfo",
        "iiprop": "url|mime", "iiurlwidth": "900", "format": "json",
    })
    data = json.loads(_open(f"https://commons.wikimedia.org/w/api.php?{q}"))
    urls = []
    for pg in data.get("query", {}).get("pages", {}).values():
        ii = (pg.get("imageinfo") or [{}])[0]
        if ii.get("mime", "").startswith("image/") and ii.get("thumburl"):
            urls.append(ii["thumburl"])
    return urls

def download(url):
    return _open(url)

urls = []
for s in SEARCHES:
    try:
        urls += commons_urls(s, PER)
    except Exception as e:
        print("search failed:", s, "->", e)
    time.sleep(0.6)                 # space out the search API calls (this is where 429s hit)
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
    time.sleep(0.7)  # stay under Wikimedia's rate limit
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
