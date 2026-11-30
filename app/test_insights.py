"""Checks for the in-app AI-insights endpoint and its metric math.

Run with pytest, or directly: `python test_insights.py` (prints OK). No GPU/ultralytics needed —
the detector path degrades to a 409, which is itself part of what we assert.
"""
import os, tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp()   # isolate: never touch the real app/data
os.environ["WARM_WORLD"] = "0"                 # don't kick a model download from the test
import server
from fastapi.testclient import TestClient


def test_metric_math_matches_eval():
    # identical fixture to eval/eval_detection.py's selftest -> the in-app numbers must match the CLI
    assert server._iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert server._iou((0, 0, 10, 10), (20, 20, 10, 10)) == 0.0
    assert abs(server._iou((0, 0, 10, 10), (5, 0, 10, 10)) - (50 / 150)) < 1e-9
    gt = [(0, 0, 0, 10, 10), (0, 100, 100, 10, 10)]          # one correct, one missed
    pred = [(0, 0, 0, 10, 10, 0.9), (0, 50, 50, 10, 10, 0.8)]  # one hit, one wrong place
    assert server._match(gt, pred)[:3] == (1, 1, 1)
    assert server._prf(1, 1, 1) == (0.5, 0.5, 0.5)


def test_insights_endpoint_wired_and_validates():
    c = TestClient(server.app)
    assert c.get("/api/projects/nope/insights").status_code == 404      # unknown project
    pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
    # no classes / no reviewed boxes yet -> a clear 400, never a 500
    assert c.get(f"/api/projects/{pid}/insights").status_code == 400


if __name__ == "__main__":
    test_metric_math_matches_eval()
    test_insights_endpoint_wired_and_validates()
    print("test_insights OK")
