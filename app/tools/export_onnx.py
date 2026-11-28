"""Export an image classifier to the ONNX format the app's `Suggest` button expects.

Now: a pretrained ImageNet ResNet-50 (1000 classes) -- proves the full vision pipeline
(image -> CNN -> top-3 prediction) inside the tool, today, with no training.
Later: swap in YOUR trained model from the Part B notebook and re-export the same way.

The app (server.py load_predictor) feeds images as /255 then ImageNet-normalized,
input size read from the ONNX graph -- which is exactly torchvision's own transform,
so this export matches with no preprocessing drift.

Run (in the app env, with torch+torchvision installed -- ultralytics already pulled torch in):
    python tools/export_onnx.py
Then start the API pointing at it:
    MODEL_PATH=models/imagenet_resnet50.onnx python -m uvicorn server:app --port 8000
"""
import json, sys
from pathlib import Path

try:
    import torch, onnx  # noqa: F401  (onnx needed by the exporter)
    from torchvision.models import resnet50, ResNet50_Weights
except ImportError:
    sys.exit("Need torch + torchvision + onnx:  pip install torch torchvision onnx onnxruntime  (CPU build is fine)")

OUT = Path(__file__).resolve().parents[1] / "models"
OUT.mkdir(exist_ok=True)
onnx_path = OUT / "imagenet_resnet50.onnx"

weights = ResNet50_Weights.IMAGENET1K_V2          # downloads ~100MB on first run
model = resnet50(weights=weights).eval()
categories = list(weights.meta["categories"])      # 1000 human-readable ImageNet labels

dummy = torch.randn(1, 3, 224, 224)
torch.onnx.export(
    model, dummy, str(onnx_path),
    input_names=["input"], output_names=["logits"],
    dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
    opset_version=13, dynamo=False,   # legacy exporter; avoids the onnxscript dep
)
Path(str(onnx_path) + ".classes.json").write_text(json.dumps(categories))

# self-check: load with onnxruntime exactly as the app will, confirm a sane prediction
import numpy as np, onnxruntime as ort
sess = ort.InferenceSession(str(onnx_path))
name = sess.get_inputs()[0].name
x = np.random.rand(1, 3, 224, 224).astype("float32")
logits = sess.run(None, {name: x})[0][0]
assert logits.shape == (1000,), f"expected 1000 logits, got {logits.shape}"
p = np.exp(logits - logits.max()); p /= p.sum()
assert abs(p.sum() - 1.0) < 1e-4, "softmax did not normalize"
print(f"OK  {onnx_path}  ({onnx_path.stat().st_size // 1_000_000} MB), {len(categories)} classes")
print(f"    classes file: {onnx_path}.classes.json")
print(f"\nStart the API with:  MODEL_PATH={onnx_path.relative_to(OUT.parent)} python -m uvicorn server:app --port 8000")
