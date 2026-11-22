# Self-check for the effort-metrics aggregation. Run: python -I app/test_metrics.py
from server import effort_metrics, _median

assert _median([]) == 0.0
assert _median([5]) == 5
assert _median([1, 3]) == 2
assert _median([3, 1, 2]) == 2

def img(**s): return {"stats": s, "boxes": [], "done": 1}

imgs = [
    img(sec=40, draws=3, edits=1, dels=0),          # manual
    img(sec=30, draws=2, edits=0, dels=1),          # manual
    img(sec=12, draws=1, edits=1, dels=0, ai=1),    # assisted
    img(sec=18, draws=1, edits=0, dels=0, ai=1),    # assisted
    {"boxes": [], "done": 0},                        # never worked on -> ignored (no stats)
]
m = effort_metrics(imgs)
assert m["images_measured"] == 4, m
assert m["median_sec_manual"] == 35.0, m          # median(40,30)
assert m["median_sec_assisted"] == 15.0, m        # median(12,18)
assert m["speedup_manual_over_assisted"] == round(35/15, 2), m
assert m["images_used_ai"] == 2 and m["ai_usage_rate"] == 0.5, m
assert m["total_edits"] == 2 and m["total_deletes"] == 1, m

# speed-up is None, not a fake number, when one arm has no data
assert effort_metrics([img(sec=40, draws=1)])["speedup_manual_over_assisted"] is None
print("ok")
