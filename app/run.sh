#!/usr/bin/env bash
# Restart the whole annotator in one go: backend + Streamlit UI + public tunnel.
#   bash run.sh
# Ctrl+C stops all three. The public URL is printed at the bottom and is DIFFERENT every run
# (trycloudflare quick-tunnels are ephemeral).
set -e
cd "$(dirname "$0")"

# 1. stop anything left from the last run
pkill -f "uvicorn server:app" 2>/dev/null || true
pkill -f "streamlit run"      2>/dev/null || true
pkill -f "cloudflared tunnel" 2>/dev/null || true
sleep 1

# 2. serve the Suggest model if it exists (harmless if the file is missing -- Suggest just stays off).
#    Street/generic images -> ImageNet.  Pet images -> swap to models/pets_classifier.onnx.
export MODEL_PATH=models/imagenet_resnet50.onnx
# export MODEL_PATH=models/pets_classifier.onnx        # your trained pet-breed model

# 3. backend + UI in the background (logs to files so the terminal stays clean)
python -m uvicorn server:app --port 8000 > api.log 2>&1 &
API=$!
STREAMLIT_SERVER_ADDRESS=0.0.0.0 STREAMLIT_SERVER_PORT=8501 \
    streamlit run streamlit_app.py > ui.log 2>&1 &
UI=$!
trap 'kill $API $UI 2>/dev/null' EXIT          # Ctrl+C on the tunnel kills backend+UI too
echo "backend pid $API, ui pid $UI   (logs: api.log, ui.log)"
echo "waiting for the API to come up..."
sleep 3

# 4. public tunnel (foreground) -- grab the https URL it prints
CF=$(command -v cloudflared || echo ./cloudflared)
echo "opening tunnel with: $CF"
"$CF" tunnel --url http://localhost:8501
