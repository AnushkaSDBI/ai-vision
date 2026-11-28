# AI Vision — annotation platform.
# One process: FastAPI serves BOTH the plain-JS UI (static/) and the API on :8000.
# No Node build step — the UI is plain JS/HTML/CSS served as-is.
#
#   CPU:  docker compose up --build            # then open http://localhost:8000
#   GPU:  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
FROM python:3.12-slim

# CPU torch wheel by default (~1 GB smaller than the CUDA build). The GPU override swaps the index.
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    YOLO_CONFIG_DIR=/data/.ultralytics

# libgl1 + libglib2.0-0: OpenCV runtime (pulled by ultralytics). curl: the healthcheck.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# torch as its own layer so a code change doesn't reinstall it.
RUN pip install torch torchvision --index-url ${TORCH_INDEX_URL}
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY server.py .
COPY static static

# Run unprivileged. /data is a named volume; create it owned by the app user first so the
# named volume inherits that ownership on first run and the process can write there.
RUN useradd -m app && mkdir -p /data && chown -R app /app /data
USER app
# ultralytics downloads weights to the working dir on first use; make it /data so they
# persist on the volume instead of re-downloading every restart. Code stays in /app (--app-dir).
WORKDIR /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fs http://localhost:8000/api/projects || exit 1

CMD ["uvicorn", "server:app", "--app-dir", "/app", "--host", "0.0.0.0", "--port", "8000"]
