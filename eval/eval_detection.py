"""Evaluate the annotation tool's AI assist on a project you've labelled.

Two numbers the report needs:
  1. Detection quality: run the open-vocab detector (or COCO YOLO) on each labelled image and
     score its boxes against YOUR human-verified boxes -- precision / recall / F1 at IoU>=0.5,
     per class and overall. This is "how good is the AI suggestion", measured, not claimed.
  2. Effort: the manual-vs-AI median seconds/image and speed-up, read from /metrics.

It is a thin client over the running API, so the models live on the API side. If the detector
isn't available there, it says so instead of inventing numbers.

Usage (API running, a project labelled):
    python eval/eval_detection.py --project street-demo            # match by project name
    python eval/eval_detection.py --pid 1a2b3c4d --detector coco   # or by id, COCO detector
    python eval/eval_detection.py --selftest                       # offline check of the IoU/matching math
Writes eval/results/<project>_detection.json and prints a Markdown table for the report.
"""
import argparse, json, sys
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

OUT = Path(__file__).resolve().parent / "results"


def iou(a, b):
    # a, b = (x, y, w, h) in pixels
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def match(gt, pred, thr=0.5):
    """Greedy per-class match of predictions to ground truth. gt/pred: list of (cls, x,y,w,h[, score]).
    Returns (tp, fp, fn) overall and a per-class dict."""
    from collections import defaultdict
    by_cls_gt, by_cls_pr = defaultdict(list), defaultdict(list)
    for g in gt:
        by_cls_gt[g[0]].append(g[1:5])
    for p in pred:
        by_cls_pr[p[0]].append((p[1:5], p[5] if len(p) > 5 else 1.0))
    per = {}
    TP = FP = FN = 0
    for cls in set(by_cls_gt) | set(by_cls_pr):
        gts = by_cls_gt[cls]; used = [False] * len(gts)
        prs = sorted(by_cls_pr[cls], key=lambda z: -z[1])     # high-confidence first
        tp = fp = 0
        for box, _ in prs:
            best, bi = thr, -1
            for i, g in enumerate(gts):
                if used[i]:
                    continue
                v = iou(box, g)
                if v >= best:
                    best, bi = v, i
            if bi >= 0:
                used[bi] = True; tp += 1
            else:
                fp += 1
        fn = used.count(False)
        per[cls] = (tp, fp, fn)
        TP += tp; FP += fp; FN += fn
    return TP, FP, FN, per


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)


def _api(base, path, payload=None):
    url = base.rstrip("/") + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"} if data else {},
                  method="POST" if data is not None else "GET")
    with urlopen(req, timeout=120) as r:
        return json.load(r)


def selftest():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (20, 20, 10, 10)) == 0.0
    assert abs(iou((0, 0, 10, 10), (5, 0, 10, 10)) - (50 / 150)) < 1e-9
    # one correct, one wrong-place pred, one missed gt
    gt = [(0, 0, 0, 10, 10), (0, 100, 100, 10, 10)]
    pred = [(0, 0, 0, 10, 10, 0.9), (0, 50, 50, 10, 10, 0.8)]
    tp, fp, fn, _ = match(gt, pred)
    assert (tp, fp, fn) == (1, 1, 1), (tp, fp, fn)
    assert prf(1, 1, 1) == (0.5, 0.5, 0.5)
    print("selftest OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--project"); ap.add_argument("--pid")
    ap.add_argument("--detector", choices=["open", "coco"], default="open")
    ap.add_argument("--conf", type=float, default=0.1)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()

    pid = a.pid
    if not pid:
        projs = _api(a.api, "/api/projects")
        if a.project:
            hit = [p for p in projs if p["name"] == a.project]
            if not hit:
                sys.exit(f"No project named {a.project!r}. Have: {[p['name'] for p in projs]}")
            pid = hit[0]["id"]
        elif len(projs) == 1:
            pid = projs[0]["id"]
        else:
            sys.exit("Pass --project NAME or --pid ID. Projects: " + ", ".join(p["name"] for p in projs))

    proj = _api(a.api, f"/api/projects/{pid}")
    classes = proj["classes"]
    # ground truth = human boxes on images that were marked done (reviewed)
    gt_imgs = [i for i in proj["images"] if i["done"] and (i["boxes"] or i["empty"])]
    if not gt_imgs:
        sys.exit("No reviewed images with boxes. Label and mark some images 'Done' first.")

    TP = FP = FN = 0
    per_cls = {c: [0, 0, 0] for c in range(len(classes))}
    try:
        for im in gt_imgs:
            if a.detector == "open":
                dets = _api(a.api, f"/api/images/{im['id']}/detect_open",
                            {"labels": classes, "conf": a.conf})["detections"]
                pred = [(classes.index(d["label"]), d["x"], d["y"], d["w"], d["h"], d["score"]) for d in dets]
            else:
                dets = _api(a.api, f"/api/images/{im['id']}/detect?conf={a.conf}")["detections"]
                pred = [(classes.index(d["label"]), d["x"], d["y"], d["w"], d["h"], d["score"])
                        for d in dets if d["label"] in classes]     # COCO names must match project classes
            gt = [(b["cls"], b["x"], b["y"], b["w"], b["h"]) for b in im["boxes"]]
            tp, fp, fn, per = match(gt, pred)
            TP += tp; FP += fp; FN += fn
            for cls, (t, f, n) in per.items():
                if cls < len(classes):
                    per_cls[cls][0] += t; per_cls[cls][1] += f; per_cls[cls][2] += n
    except HTTPError as e:
        detail = json.loads(e.read() or b"{}").get("detail", str(e))
        sys.exit(f"Detector unavailable on the API: {detail}")

    metrics = _api(a.api, f"/api/projects/{pid}/metrics")
    p, r, f = prf(TP, FP, FN)
    result = {"project": proj["name"], "detector": a.detector, "conf": a.conf,
              "images_evaluated": len(gt_imgs), "iou_threshold": 0.5,
              "precision": p, "recall": r, "f1": f, "tp": TP, "fp": FP, "fn": FN,
              "per_class": {classes[c]: dict(zip(("precision", "recall", "f1"), prf(*v)))
                            for c, v in per_cls.items() if sum(v)},
              "effort": {k: metrics[k] for k in ("median_sec_manual", "median_sec_assisted",
                                                 "speedup_manual_over_assisted", "images_measured")}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{proj['name']}_detection.json").write_text(json.dumps(result, indent=2))

    print(f"\n### Detection eval — {proj['name']} ({a.detector}, IoU>=0.5, {len(gt_imgs)} images)\n")
    print("| class | precision | recall | F1 |")
    print("|---|---|---|---|")
    for c, v in result["per_class"].items():
        print(f"| {c} | {v['precision']} | {v['recall']} | {v['f1']} |")
    print(f"| **overall** | **{p}** | **{r}** | **{f}** |")
    su = result["effort"]["speedup_manual_over_assisted"]
    print(f"\nEffort: manual {result['effort']['median_sec_manual']}s vs AI {result['effort']['median_sec_assisted']}s "
          f"per image → **{su}× speed-up**" if su else "\nEffort: label some images manually and some AI-assisted to get a speed-up.")
    print(f"\nSaved {OUT / (proj['name'] + '_detection.json')}")


if __name__ == "__main__":
    main()
