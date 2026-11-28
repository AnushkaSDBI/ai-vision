#!/usr/bin/env bash
# Start the whole annotator in one process: FastAPI serves BOTH the web UI (static/) and the API
# on :8000, then a public tunnel. No Streamlit -> no second process, no version pinning, no 502s.
#   bash run.sh
# Ctrl+C stops the API and the tunnel. The public URL is printed at the bottom and is DIFFERENT
# every run (trycloudflare quick-tunnels are ephemeral).
set -e
cd "$(dirname "$0")"

# 1. stop anything left from the last run
pkill -f "uvicorn server:app" 2>/dev/null || true
pkill -f "cloudflared tunnel" 2>/dev/null || true
pkill -f "streamlit run"      2>/dev/null || true
sleep 1

# 2. serve the Suggest model if it exists (harmless if the file is missing -- Suggest just stays off).
export MODEL_PATH=models/imagenet_resnet50.onnx
# export MODEL_PATH=models/pets_classifier.onnx        # your trained pet-breed model

# Persistence: point at storage that survives a container restart, so projects + models don't reset.
# export DATA_DIR=$HOME/annotator-data
# Open-vocab, SAM and fine-tune auto-download their weights on first use (needs internet once):
#   WORLD_MODEL=yolov8s-world.pt  SAM_MODEL=mobile_sam.pt  YOLO_MODEL=yolo11n.pt

# 3. the app (UI + API) in the background
python -m uvicorn server:app --host 0.0.0.0 --port 8000 > api.log 2>&1 &
API=$!
trap 'kill $API 2>/dev/null' EXIT
echo "app pid $API  (UI + API on :8000, log: api.log)"
echo "local:  http://localhost:8000"
echo "waiting for the server to come up..."
sleep 3

# 4. public tunnel (foreground) -- grab the https URL it prints
CF=$(command -v cloudflared || echo ./cloudflared)
echo "opening tunnel with: $CF"
"$CF" tunnel --url http://localhost:8000
