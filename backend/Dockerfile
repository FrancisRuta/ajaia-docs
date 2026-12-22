# Optional container image for the Ajaia Docs backend.
# The primary deployment path is Render (see render.yaml at the repo root);
# this Dockerfile is an alternative for any container host.
#
#   docker build -t ajaia-docs-api backend
#   docker run --rm -p 8000:8000 -e ALLOWED_ORIGINS=http://localhost:5173 ajaia-docs-api
#
# SQLite defaults to ./ajaia.db inside the image's WORKDIR (/app). To keep data
# outside the container, mount a volume at /data and set
# DATABASE_URL=sqlite:////data/ajaia.db.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# Install runtime (and test) dependencies first so this layer is cached until
# requirements.txt changes. Tests are not copied into the image.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8000

# Honour the host-provided PORT; fall back to 8000 for local runs.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
