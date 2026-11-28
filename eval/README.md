# Evaluation

Measures the annotation tool's AI assist, for the report. Two things, both from a project you
have labelled in the app (so the human boxes are the ground truth):

1. **Detection quality** — runs the detector on each reviewed image and scores its boxes against
   your human-verified boxes: precision / recall / F1 at IoU ≥ 0.5, per class and overall.
2. **Effort** — manual-vs-AI median seconds per image and the speed-up, from the app's effort log.

## Run

Start the API (with the detector weights available), label and mark a handful of images **Done**
in the app, then:

```bash
python eval/eval_detection.py --project <project-name>          # open-vocab detector (default)
python eval/eval_detection.py --project <project-name> --detector coco
python eval/eval_detection.py --selftest                        # offline check of the IoU/matching math
```

It prints a Markdown table (paste into the report) and writes `eval/results/<project>_detection.json`.

Notes:
- "Ground truth" = your reviewed boxes. This measures *how close the raw AI suggestion is to what a
  human accepts* — the quantity that justifies an "AI saves time" claim — not a public benchmark.
- For a fair detection score, review enough images that each class has a few boxes.
- `--detector coco` only scores classes whose names match COCO's; `--detector open` scores all your
  classes via YOLO-World. Use `open` unless your labels are COCO names.
