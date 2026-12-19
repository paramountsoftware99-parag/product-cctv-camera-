FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# WITH_YOLO=1 adds the YOLO provider (CPU PyTorch, ~1 GB larger image). The OpenCV provider needs nothing extra
# (opencv-python-headless bundles FFmpeg for RTSP).
ARG WITH_YOLO=1
RUN if [ "$WITH_YOLO" = "1" ]; then apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
        && rm -rf /var/lib/apt/lists/*; fi
RUN pip install --no-cache-dir -r requirements.txt && if [ "$WITH_YOLO" = "1" ]; then pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir ultralytics; fi
COPY . .
RUN useradd -m app && mkdir -p /data/uploads /data/models && chown -R app /data
USER app
ENV STORAGE_DIR=/data/uploads MODEL_CACHE_DIR=/data/models
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --workers 2"]
